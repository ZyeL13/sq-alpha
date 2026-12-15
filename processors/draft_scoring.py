# processors/draft_scoring.py — mechanical draft pool scoring (JIT path).
#
# No LLM judge: the pool winner is picked by three auditable
# components (spec 5.2), each logged per draft:
#   signal strength  (45): the token's existing total score x 45.
#   data specificity (30): +7.5 per DISTINCT token number cited WITH
#     a market unit (%, x, $, vol) and matched against the token's
#     own numbers, capped at 4 numbers. Bare numbers ("3 days",
#     "top 10") never count — no stray-number credit.
#   opener freshness (25): 25 when the opener's first 8 words differ
#     from all of the last 5 scheduled posts' openers, else 0.
# Hard reject (None): empty content, or the existing validate_post
# fails. Drafts reaching here already passed validation inside
# generate_post; the re-check keeps this module self-contained and
# makes the hard-reject rule testable in isolation.
#
# Editorial scoring (rebuild spec §6, REBUILD_SCORING): the legacy
# 45/30/25 above stays byte-identical with the flag off. With it
# on, score_draft_editorial replaces it: signal 25, specificity
# 25 (first matched number 15, second 10, third+ 0), novelty 25
# (continuous, vs published texts), angle fit 15, structure
# variety 10, minus anchor-phrase and worn-title penalties, plus
# the §7 hard rejections. The abstain threshold stays the
# ABSTAIN_THRESHOLD env value — calibration is the fixture leg's
# job, nothing is hardcoded here.
import re
from collections import Counter
from dataclasses import dataclass, field

from config import REBUILD_SIMILARITY
from generators.quality_gate import validate_post
from processors.textshape import (
    SIMILARITY_THRESHOLD,
    anchor_classes,
    classify_image_family,
    has_relation_marker,
    max_similarity,
    opening_class,
    sentence_count,
)

SIGNAL_WEIGHT = 45.0
SPECIFICITY_WEIGHT = 30.0
SPECIFICITY_PER_NUMBER = 7.5
SPECIFICITY_CAP = 4
FRESHNESS_WEIGHT = 25.0
OPENER_WORDS = 8

# Rounding slop for cited-vs-actual matching. Posts round to 1
# decimal ("+4.2%") or 2 decimals ("$1.35"); 0.15 absolute covers
# percent/ratio rounding, 2% relative covers prices and volumes at
# every magnitude (a $0.0001234 price must not match any tiny number).
_PCT_TOL = 0.15
_REL_TOL = 0.02

_MULTIPLIERS = {"K": 1e3, "M": 1e6, "B": 1e9}

# Cited numbers WITH a market unit. The vol pattern is deliberately
# narrow: "vol"/"volume" directly attached to a number ("vol 2.1x"
# is already caught by the x pattern; this covers "volume 2.1").
_PCT_RE = re.compile(r"([+-]?\d[\d,]*\.?\d*)\s*%")
_X_RE = re.compile(r"([+-]?\d[\d,]*\.?\d*)\s*x\b", re.IGNORECASE)
_DOLLAR_RE = re.compile(r"\$\s*([\d,]+\.?\d*)\s*([KMB])?(?![A-Za-z])",
                        re.IGNORECASE)
_VOL_RE = re.compile(r"\bvol(?:ume)?\b\s*:?\s*([+-]?\d[\d,]*\.?\d*)",
                     re.IGNORECASE)


@dataclass(frozen=True)
class DraftScore:
    total: float
    signal: float
    specificity: float
    freshness: float
    matched: tuple = field(default_factory=tuple)
    # Editorial components (rebuild spec §6); zero/empty on the
    # legacy path, which keeps its exact log format.
    novelty: float = 0.0
    angle_fit: float = 0.0
    structure: float = 0.0
    anchor_penalty: float = 0.0
    title_penalty: float = 0.0
    max_similarity: float = 0.0
    anchor_classes: tuple = field(default_factory=tuple)
    hard_reject: "str | None" = None
    editorial: bool = False

    def components_str(self) -> str:
        if self.editorial:
            return (f"signal={self.signal:.1f}|"
                    f"spec={self.specificity:.1f}|"
                    f"novelty={self.novelty:.1f}|"
                    f"angle_fit={self.angle_fit:.1f}|"
                    f"structure={self.structure:.1f}|"
                    f"anchor={self.anchor_penalty:.1f}|"
                    f"title_pen={self.title_penalty:.1f}|"
                    f"sim={self.max_similarity:.3f}")
        return (f"signal={self.signal:.1f}|spec={self.specificity:.1f}|"
                f"fresh={self.freshness:.1f}")


def _num(text: str) -> "float | None":
    try:
        return float(text.replace(",", ""))
    except (TypeError, ValueError):
        return None


def _close_pct(cited: float, actual: float) -> bool:
    return abs(cited - actual) <= _PCT_TOL


def _close_rel(cited: float, actual: float) -> bool:
    if actual == 0:
        return cited == 0
    return abs(cited - actual) <= _REL_TOL * abs(actual)


def _token_numbers(token: dict, snapshot=None) -> dict:
    """The token's own matchable numbers, keyed by what they are.

    Percent-class: 24h change, BTC change, BTC-relative points.
    Dollar-class: price, 24h high/low, 24h volume, news-time
    price/volume. Ratio-class: 24h volume vs the 7d average (from
    the snapshot when present, else the enriched token field).
    Range position is deliberately absent: bare (unit-less), it can
    never earn specificity credit.
    """
    numbers = {}

    def _put(key, value):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return
        numbers[key] = value

    _put("change", token.get("price_change_percent"))
    _put("price", token.get("price"))
    _put("high", token.get("high_24h"))
    _put("low", token.get("low_24h"))
    _put("volume", token.get("volume_24h"))
    _put("price_at_news", token.get("price_at_news"))
    _put("volume_at_news", token.get("volume_at_news"))
    _put("btc_change", token.get("btc_change_24h"))
    if "change" in numbers and "btc_change" in numbers:
        numbers["btc_relative"] = numbers["change"] - numbers["btc_change"]
    ratio = None
    if snapshot is not None:
        try:
            ratio = snapshot.volume_ratio
        except Exception:
            ratio = None
    if ratio is None:
        ratio = token.get("volume_ratio_7d")
    _put("volume_ratio", ratio)
    return numbers


def _match_cited(content: str, numbers: dict) -> set:
    """Token-number keys cited in the content with a market unit.

    One cited number earns at most one key (the first matching
    field in class order): a price sitting inside a tight high/low
    range must not triple-count, and a percent equal to both the
    change and the BTC change must not double-count. The cap is on
    distinct cited numbers, not on fields that happen to coincide.
    """
    matched = set()
    pct_keys = ("change", "btc_change", "btc_relative")
    dollar_keys = ("price", "high", "low", "volume", "price_at_news",
                   "volume_at_news")
    for m in _PCT_RE.finditer(content):
        value = _num(m.group(1))
        if value is None:
            continue
        for key in pct_keys:
            if key in numbers and _close_pct(value, numbers[key]):
                matched.add(key)
                break
    for m in _X_RE.finditer(content):
        value = _num(m.group(1))
        if value is not None and "volume_ratio" in numbers \
                and _close_pct(value, numbers["volume_ratio"]):
            matched.add("volume_ratio")
    for m in _DOLLAR_RE.finditer(content):
        value = _num(m.group(1))
        if value is None:
            continue
        suffix = (m.group(2) or "").upper()
        value *= _MULTIPLIERS.get(suffix, 1.0)
        for key in dollar_keys:
            if key in numbers and _close_rel(value, numbers[key]):
                matched.add(key)
                break
    for m in _VOL_RE.finditer(content):
        value = _num(m.group(1))
        if value is not None and "volume_ratio" in numbers \
                and _close_pct(value, numbers["volume_ratio"]):
            matched.add("volume_ratio")
    return matched


def extract_opener(content: str) -> str:
    """The opener: first 8 words, lowercased, whitespace collapsed."""
    words = (content or "").split()
    return " ".join(words[:OPENER_WORDS]).lower()


def score_draft(content: str, token: dict, total_score: float,
                recent_openers: "list[str] | None" = None,
                snapshot=None) -> "DraftScore | None":
    """Score one draft, or None for a hard reject."""
    if not content or not isinstance(content, str):
        return None
    valid, _ = validate_post(content)
    if not valid:
        return None
    try:
        total_score = float(total_score)
    except (TypeError, ValueError):
        total_score = 0.0
    signal = max(0.0, min(SIGNAL_WEIGHT, total_score * SIGNAL_WEIGHT))

    matched = _match_cited(content, _token_numbers(token, snapshot))
    specificity = min(len(matched), SPECIFICITY_CAP) * SPECIFICITY_PER_NUMBER

    opener = extract_opener(content)
    recent = [extract_opener(o) for o in (recent_openers or [])]
    freshness = 0.0 if opener and opener in recent else FRESHNESS_WEIGHT

    total = signal + specificity + freshness
    return DraftScore(total=total, signal=signal, specificity=specificity,
                      freshness=freshness, matched=tuple(sorted(matched)))


def pick_winner(scores: list) -> int:
    """Index of the winning draft: highest total, ties go to the
    earliest candidate. Raises ValueError on an empty list."""
    if not scores:
        raise ValueError("pick_winner needs at least one scored draft")
    best = 0
    for i in range(1, len(scores)):
        if scores[i].total > scores[best].total:
            best = i
    return best


# ---------------------------------------------------------------
# Editorial scoring (rebuild spec §6) + hard rejections (§7).
# ---------------------------------------------------------------

EDITORIAL_SIGNAL_WEIGHT = 25.0
EDITORIAL_SPEC_FIRST = 15.0
EDITORIAL_SPEC_SECOND = 10.0
EDITORIAL_NOVELTY_WEIGHT = 25.0
EDITORIAL_ANGLE_FIT_WEIGHT = 15.0
EDITORIAL_STRUCTURE_WEIGHT = 10.0
ANCHOR_PENALTY_PER_CLASS = 8.0
ANCHOR_PENALTY_CAP = 24.0
WORN_TITLE_PENALTY = 15.0
OBSERVER_ANGLE_FIT = 8.0

# Near-miss worn-title shapes (spec §6): the exact ban list lives
# in generators/post_generator.py and routes to repair; these
# broader shapes are what a spelling variant that slipped the ban
# still pays for in score. Articles only.
_TITLE_PENALTY_RE = re.compile(
    r"\b(?:holds?\s+flat|unexplained|mixed\s+signals|amid|"
    r"without\s+a\s+named|no\s+clear\s+(?:reason|explanation|"
    r"catalyst))\b", re.IGNORECASE)

_DIRECTION_RE = re.compile(
    r"\b(?:rose|rise|rising|fell|fall|falling|climbed|slipped|"
    r"jumped|dropped|gained|lost|surged|held|flat|higher|lower|"
    r"up|down|gain|decline|advance|slide)\b", re.IGNORECASE)
_CONTEXT_RE = re.compile(
    r"\b(?:volume|turnover|bitcoin|btc|catalyst|news|headline|"
    r"range|tape)\b", re.IGNORECASE)
_ABSENCE_STRONG_RE = re.compile(
    r"\b(?:no sign of|nothing yet shows|nothing shows|"
    r"no evidence|not yet|unproven|without confirmation|"
    r"no confirmation)\b", re.IGNORECASE)
_ABSENCE_WEAK_RE = re.compile(r"\b(?:no|not|nothing|without)\b",
                              re.IGNORECASE)
_SHAPE_RE = re.compile(
    r"\b(?:range|high|low|edge|width|narrow|wide|ceiling|floor|"
    r"band|turnover)\b", re.IGNORECASE)
_VOLUME_WORD_RE = re.compile(r"\bvolume\b", re.IGNORECASE)


def anchor_penalty(classes) -> float:
    """-8 per anchor-phrase class, capped at -24 (spec §6). Two
    or more classes hard-reject before scoring, so a scored draft
    pays at most -8 in practice; the cap is the spec's bound."""
    return -min(ANCHOR_PENALTY_CAP,
                ANCHOR_PENALTY_PER_CLASS * len(classes or ()))


def worn_title_penalty(title) -> float:
    """-15 for a near-miss worn title shape (spec §6), else 0."""
    if title and _TITLE_PENALTY_RE.search(title):
        return -WORN_TITLE_PENALTY
    return 0.0


def editorial_specificity(matched_count: int) -> float:
    """First matched number 15, second 10, third+ 0 (spec §6):
    reward citing the key figure, not collecting figures."""
    if matched_count <= 0:
        return 0.0
    if matched_count == 1:
        return EDITORIAL_SPEC_FIRST
    return EDITORIAL_SPEC_FIRST + EDITORIAL_SPEC_SECOND


def angle_fit_score(content: str, angle, fmt: str,
                    matched_count: int) -> float:
    """Deterministic per-angle fit, 0..15 (spec §5.2/§6).
    Observer (and no angle) scores the 8/15 default so it is not
    a free floor. Partial credit 7 where the contract is half
    met; the checks are proxies and say so."""
    if angle == "contrarian":
        # Both sides of the contrast named, joined by a relation
        # marker.
        sides = (bool(_DIRECTION_RE.search(content))
                 + bool(_CONTEXT_RE.search(content)))
        marker = has_relation_marker(content)
        if sides == 2 and marker:
            return EDITORIAL_ANGLE_FIT_WEIGHT
        if sides == 2 or (sides == 1 and marker):
            return 7.0
        return 0.0
    if angle == "skeptic":
        if _ABSENCE_STRONG_RE.search(content):
            return EDITORIAL_ANGLE_FIT_WEIGHT
        if _ABSENCE_WEAK_RE.search(content):
            return 7.0
        return 0.0
    if angle == "minimalist":
        if fmt == "longform":
            # Article Minimalist = the short Development band
            # (second paragraph), not a sentence count.
            paragraphs = [p for p in content.split("\n\n")
                          if p.strip()]
            development = (paragraphs[1]
                           if len(paragraphs) > 1 else content)
            words = len(development.split())
            if words <= 80:
                return EDITORIAL_ANGLE_FIT_WEIGHT
            if words <= 120:
                return 7.0
            return 0.0
        few_numbers = matched_count <= 1
        few_sentences = sentence_count(content) <= 2
        if few_numbers and few_sentences:
            return EDITORIAL_ANGLE_FIT_WEIGHT
        if few_numbers or few_sentences:
            return 7.0
        return 0.0
    if angle == "structuralist":
        if _SHAPE_RE.search(content):
            return EDITORIAL_ANGLE_FIT_WEIGHT
        if _VOLUME_WORD_RE.search(content):
            return 7.0
        return 0.0
    return OBSERVER_ANGLE_FIT


def _same_format_entries(ledger, fmt) -> list:
    group = "longform" if fmt == "longform" else "short"
    out = []
    for entry in ledger or []:
        if not isinstance(entry, dict):
            continue
        entry_group = ("longform" if entry.get("fmt") == "longform"
                       else "short")
        # Legacy entries carry no fmt: they are short posts.
        if entry_group == group:
            out.append(entry)
    return out


def structure_variety(content: str, fmt: str, ledger) -> float:
    """Structure variety, 0..10 (spec §6/§8.1/§8.2): 5 when the
    sentence count differs from the mode of the last 5 published
    of the same format, 5 when the opening class differs from
    their majority class. No history earns both halves."""
    recent = _same_format_entries(ledger, fmt)[-5:]
    points = 0.0
    counts = [e["sentence_count"] for e in recent
              if isinstance(e.get("sentence_count"), int)]
    if not counts:
        points += 5.0
    else:
        frequency = Counter(counts)
        modal = {value for value, n in frequency.items()
                 if n == max(frequency.values())}
        if sentence_count(content) not in modal:
            points += 5.0
    classes = [e["opening_class"] for e in recent
               if e.get("opening_class")]
    if not classes:
        points += 5.0
    else:
        frequency = Counter(classes)
        majority_class, majority_count = frequency.most_common(1)[0]
        threshold = 3 if len(classes) >= 5 else len(classes) // 2 + 1
        has_majority = (majority_count >= threshold
                        and majority_count > len(classes) / 2)
        if not has_majority or opening_class(content) != majority_class:
            points += 5.0
    return points


def is_restatement(content: str, matched_count: int, angle) -> bool:
    """Restatement proxy (spec §7.1), exactly as defined: >=2
    matched numbers AND zero relation markers AND zero
    image-family words AND angle is not Observer. It catches the
    bare number-list draft; a fluent-but-empty draft that uses
    'yet' passes — that limit is the spec's, stated plainly."""
    return (matched_count >= 2
            and angle != "observer"
            and not has_relation_marker(content)
            and classify_image_family(content) == "none")


def _anchor_banned_class(classes, ledger):
    """The draft's anchor class banned by the last-10 window
    (spec §7.2), or None."""
    counts = Counter()
    for entry in (ledger or [])[-10:]:
        if isinstance(entry, dict):
            for cls in entry.get("anchor_classes") or []:
                counts[cls] += 1
    for cls in classes:
        if counts.get(cls, 0) >= 3:
            return cls
    return None


def score_draft_editorial(content: str, token: dict,
                          total_score: float, snapshot=None,
                          angle=None, fmt: str = "short",
                          title=None, published_texts=None,
                          ledger=None,
                          similarity_text=None) -> "DraftScore | None":
    """Editorial score (spec §6) or None for the legacy hard
    rejects (empty / validate_post failure). §7 hard rejections
    return a score with `hard_reject` set — the pool excludes it
    and logs the reason; no regeneration is triggered.

    published_texts: last-20 published texts of the same format
    (novelty + similarity). ledger: published-ledger entries, all
    formats, most recent last (structure + anchor ban).
    similarity_text defaults to content (articles pass
    title + body, matching how they were recorded)."""
    if not content or not isinstance(content, str):
        return None
    valid, _ = validate_post(content)
    if not valid:
        return None
    try:
        total_score = float(total_score)
    except (TypeError, ValueError):
        total_score = 0.0
    signal = max(0.0, min(EDITORIAL_SIGNAL_WEIGHT,
                          total_score * EDITORIAL_SIGNAL_WEIGHT))
    matched = _match_cited(content, _token_numbers(token, snapshot))
    specificity = editorial_specificity(len(matched))
    sim = max_similarity(similarity_text or content,
                         published_texts or [])
    novelty = EDITORIAL_NOVELTY_WEIGHT * (1.0 - sim)
    fit = angle_fit_score(content, angle, fmt, len(matched))
    structure = structure_variety(content, fmt, ledger)
    classes = anchor_classes(
        f"{title}\n{content}" if title else content)
    a_penalty = anchor_penalty(classes)
    t_penalty = worn_title_penalty(title) if fmt == "longform" else 0.0

    hard_reject = None
    if len(classes) >= 2:
        hard_reject = "anchor_classes:" + "+".join(classes)
    elif is_restatement(content, len(matched), angle):
        hard_reject = "restatement"
    else:
        banned = _anchor_banned_class(classes, ledger)
        if banned:
            hard_reject = f"anchor_banned:{banned}"
        elif REBUILD_SIMILARITY and sim > SIMILARITY_THRESHOLD:
            hard_reject = f"similarity:{sim:.3f}"

    total = (signal + specificity + novelty + fit + structure
             + a_penalty + t_penalty)
    total = max(0.0, min(100.0, total))
    return DraftScore(
        total=total, signal=signal, specificity=specificity,
        freshness=0.0, matched=tuple(sorted(matched)),
        novelty=novelty, angle_fit=fit, structure=structure,
        anchor_penalty=a_penalty, title_penalty=t_penalty,
        max_similarity=sim, anchor_classes=classes,
        hard_reject=hard_reject, editorial=True)


# Class order for cited-number matching (same as _match_cited).
_PCT_KEYS = ("change", "btc_change", "btc_relative")
_DOLLAR_KEYS = ("price", "high", "low", "volume", "price_at_news",
                "volume_at_news")
_RATIO_KEYS = ("volume_ratio",)

# Unicode minus/dash signs that read as "-" in a cited number.
# 1:1 replacement, so offsets into the original content stay valid.
_UNICODE_MINUS = str.maketrans({"−": "-", "–": "-", "—": "-"})


def find_unmatched_numbers(content: str, numbers: dict) -> list:
    """Unit-carrying numbers cited in `content` matching NO key in
    `numbers` (the JSON validator's number check, spec §1.3/§2.3).

    Reuses the module regexes, tolerances and class order of
    `_match_cited`: percent-class keys for % matches, "volume_ratio"
    for x- and vol-matches, dollar-class keys for $ matches (K/M/B
    multiplier applied first). One cited number checks every key in
    its class; it is unmatched only if it matches none of them.
    Returns the cited strings as they appear (e.g. "+9.9%", "$5.55",
    "7.7x"). Bare digits with no unit are ignored entirely.
    """
    if not content or not isinstance(content, str):
        return []
    numbers = numbers or {}
    # Normalised copy for matching only; displays come from `content`.
    normalized = content.translate(_UNICODE_MINUS)
    unmatched = []
    seen = set()

    def _safe_close(closer, value, actual):
        try:
            return closer(value, actual)
        except (TypeError, ValueError):
            return False

    def _record(match, value, keys, closer):
        if value is None:
            return
        for key in keys:
            if key in numbers and _safe_close(closer, value, numbers[key]):
                return
        display = content[match.start():match.end()].strip()
        if display and display not in seen:
            seen.add(display)
            unmatched.append(display)

    for m in _PCT_RE.finditer(normalized):
        _record(m, _num(m.group(1)), _PCT_KEYS, _close_pct)
    x_spans = []
    for m in _X_RE.finditer(normalized):
        x_spans.append((m.start(1), m.end(1)))
        _record(m, _num(m.group(1)), _RATIO_KEYS, _close_pct)
    for m in _DOLLAR_RE.finditer(normalized):
        value = _num(m.group(1))
        if value is None:
            continue
        suffix = (m.group(2) or "").upper()
        value *= _MULTIPLIERS.get(suffix, 1.0)
        _record(m, value, _DOLLAR_KEYS, _close_rel)
    for m in _VOL_RE.finditer(normalized):
        # "volume 3.2x" is already cited by the x pattern; do not
        # report it a second time as a vol citation.
        if any(s <= m.start(1) < e for s, e in x_spans):
            continue
        _record(m, _num(m.group(1)), _RATIO_KEYS, _close_pct)
    return unmatched
