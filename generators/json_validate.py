"""Tolerant JSON parsing + validation for short-form draft replies.

Step 1 (editorial revision, spec §2.3): `generate_post` returns a JSON
object `{"event", "fact", "interpretation", "angle", "post"}`; this
module parses the raw LLM reply and validates the parsed object
(steps 2-5: fields, angle echo, cashtag-first, number check,
forbidden phrases). Parse failure is signalled by `parse_json_reply`
returning None; the caller maps that to "json_invalid".

Number matching is imported from `processors.draft_scoring` (not
copied); the forbidden-phrase check from `generators.quality_gate`.
No imports from `llm` or the orchestrator: this module is imported by
`generators.post_generator`, so it must stay cycle-free.
"""
import json
import re

from generators.quality_gate import (
    LONGFORM_MAX_HEADLINE_CHARS,
    LONGFORM_MIN_CONCLUSION_WORDS,
    LONGFORM_MIN_SECTION_WORDS,
    find_em_dash_issue,
    has_editorial_violation,
    is_mechanical_opening,
)
from processors.draft_scoring import (
    _MULTIPLIERS,
    _DOLLAR_RE,
    _PCT_RE,
    _VOL_RE,
    _X_RE,
    _close_pct,
    _close_rel,
    _match_cited,
    _num,
    _token_numbers,
    find_unmatched_numbers,
)
from prompts.styles import VERB_SCALE, derive_stance, verb_for_change

# Re-exported for callers that build the snapshot numbers dict the
# same way the scorer does (also marks the imports as used for ruff).
__all__ = [
    "_match_cited",
    "_token_numbers",
    "collect_article_failures",
    "find_unmatched_numbers",
    "parse_json_reply",
    "validate_article_json",
    "validate_draft_json",
]

REQUIRED_FIELDS = ("event", "fact", "interpretation", "angle", "post")

# Article JSON contract (Chronicles, spec §4.2, 5-part refactor):
# the 10 content keys (title, stance + 5 parts + invalidation)
# plus headline + deck. `deck` may be an empty string; every other
# field must be a non-empty string. `invalidation` is validated
# present (gate 6b) but is NEVER assembled into the published body
# (Chronicles v2).
ARTICLE_FIELDS = (
    "title", "stance", "opening", "development", "hidden_context",
    "conflict", "unwritten", "invalidation", "headline", "deck",
)
ARTICLE_SECTION_KEYS = (
    "opening", "development", "hidden_context", "conflict", "unwritten",
)
# JSON key -> LONGFORM_SECTIONS label (for the shared word minimums).
ARTICLE_SECTION_LABELS = {
    "opening": "THE OPENING",
    "development": "THE DEVELOPMENT",
    "hidden_context": "THE HIDDEN CONTEXT",
    "conflict": "THE UNWRITTEN CONFLICT",
    "unwritten": "THE UNWRITTEN",
}
DECK_MAX_CHARS = 140


def _strip_fences(text: str) -> str:
    """Remove a surrounding markdown fence (```json ... ``` or
    ``` ... ```, also a lone leading/trailing fence)."""
    s = text.strip()
    if s.startswith("```"):
        s = s[3:].lstrip()
        if s.lower().startswith("json") and (
                len(s) == 4 or s[4] in " \t\r\n{"):
            s = s[4:].lstrip()
    if s.endswith("```"):
        s = s[:-3].rstrip()
    return s


def _first_json_object(text: str):
    """First balanced {...} block in `text`, parsed as a dict.

    Brace scan that respects string literals and backslash escapes.
    A block that does not parse is skipped and scanning continues
    after it; returns None when no block parses as a dict.
    """
    i = text.find("{")
    while i != -1:
        depth = 0
        in_string = False
        escaped = False
        j = i
        while j < len(text):
            ch = text[j]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
            elif ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[i:j + 1])
                    except ValueError:
                        obj = None
                    if isinstance(obj, dict):
                        return obj
                    break
            j += 1
        i = text.find("{", i + 1)
    return None


def parse_json_reply(text: str) -> dict | None:
    """Tolerant JSON extraction from an LLM reply.

    Strip markdown fences, try `json.loads` on the result; if that
    fails, extract the first balanced {...} block (prose around it is
    ignored). Returns the parsed object only when it is a dict, else
    None (unparseable text, or JSON that is not an object).
    """
    if not text or not isinstance(text, str):
        return None
    stripped = _strip_fences(text)
    try:
        obj = json.loads(stripped)
    except ValueError:
        return _first_json_object(stripped)
    return obj if isinstance(obj, dict) else None


def validate_draft_json(d, drawn_angle, numbers, symbol=None):
    """Validation steps 2-5 (spec §2.3), first failure wins.

    (a) dict with all five keys, all strings, post non-empty ->
        "json_missing_field"
    (b) angle == drawn_angle -> "angle_mismatch"
    (c) when `symbol` is given, post starts with f"${symbol}"
        (case-insensitive) -> "cashtag_not_first"
    (d) every unit-carrying number in post matches `numbers` ->
        "number_not_in_snapshot"
    (e) no editorial forbidden phrase -> "forbidden_phrase"
    Returns (True, None) when the draft passes all steps.
    """
    if not isinstance(d, dict):
        return (False, "json_missing_field")
    for key in REQUIRED_FIELDS:
        if key not in d or not isinstance(d[key], str):
            return (False, "json_missing_field")
    if not d["post"].strip():
        return (False, "json_missing_field")
    if d["angle"] != drawn_angle:
        return (False, "angle_mismatch")
    if symbol:
        if not d["post"].lstrip().lower().startswith(f"${symbol}".lower()):
            return (False, "cashtag_not_first")
    if find_unmatched_numbers(d["post"], numbers or {}):
        return (False, "number_not_in_snapshot")
    if has_editorial_violation(d["post"]) is not None:
        return (False, "forbidden_phrase")
    return (True, None)


# ---------------------------------------------------------------- article
# Article JSON validation (spec §6). Each gate is its own function so
# tests can pin the before-state per gate; validate_article_json runs
# them in order and reports the first failure as (False, reason, gate).
# Gate order: 6b (structure — nothing else can run without the keys),
# literary (mechanical opening, gate "1"), weighing (gate "1"),
# 5 (headline/deck/stance), 2 (numbers + causal claims), 1
# (repetition + number progression), 3 (named missing data),
# 4 (differentiation).

_ARTICLE_STOPWORDS = frozenset("""
a an the is are was were be been being of to in on for with by at from as
and or but it its this that these those than then so such no not nor if
when while which who whom what how all any each every both few more most
other some own same too very can could may might must shall should will
would do does did done have has had having i we you he she they them his
her their our your my me him us him it there here now today yesterday
token tokens price prices market crypto session day days move moves moved
""".split())

_WORD_RE = re.compile(r"[a-z][a-z\-']*")
_NEG_RE = re.compile(r"\b(?:no|none|cannot|without|never)\b")
_LIMIT_TOPIC_RE = re.compile(
    r"\b(?:timeframes?|periods?|baselines?|histor(?:y|ies)|"
    r"catalysts?|forecasts?|prov\w*)\b")
_CAUSAL_RE = re.compile(
    r"caused by|driven by|triggered by|sparked by|on news of|"
    r"fueled by|fuelled by|due to|thanks to|on the back of|"
    r"didorong oleh|disebabkan|gara-gara|soalnya|berkat|"
    r"amid\b.*\b(?:announcement|launch|hack|exploit)\b",
    re.IGNORECASE)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _content_words(text: str) -> set:
    """Lowercased content-word set of a section (stopwords removed).

    Crash-safety: a non-string section (missing/null/wrong type)
    contributes no words instead of raising — _gate_completeness
    already reports such an article, so the other gates must not
    crash on it."""
    if not isinstance(text, str):
        return set()
    return {w for w in _WORD_RE.findall(text.lower())
            if w not in _ARTICLE_STOPWORDS}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _limitation_sentences(text: str) -> list:
    """Sentences carrying a limitation: a negation word AND a
    limitation topic word in the same sentence (spec §6.1).
    Non-string input carries no sentences (crash-safety)."""
    if not isinstance(text, str):
        return []
    out = []
    for sent in _SENTENCE_RE.split(text):
        lowered = sent.lower()
        if _NEG_RE.search(lowered) and _LIMIT_TOPIC_RE.search(lowered):
            out.append(sent.strip())
    return out


def _article_numbers(snapshot_dict: dict) -> dict:
    """Matchable numbers for an article, keyed by class like
    _token_numbers — but built from a snapshot dict (change_24h,
    volume_24h, ...) instead of a token dict, and extended with the
    code-derived path facts (price_24h_ago, session low/high) and
    range_width_pct so the article may cite them."""
    numbers = {}

    def _put(key, value):
        try:
            numbers[key] = float(value)
        except (TypeError, ValueError):
            pass

    # Crash-safety: a non-dict snapshot carries no numbers instead
    # of raising on .get — the gates then judge the article against
    # an empty number set, as they already do for None.
    d = snapshot_dict if isinstance(snapshot_dict, dict) else {}
    _put("change", d.get("change_24h"))
    _put("btc_change", d.get("btc_change"))
    _put("btc_relative", d.get("btc_relative"))
    _put("range_width_pct", d.get("range_width_pct"))
    _put("price", d.get("price"))
    _put("high", d.get("high"))
    _put("low", d.get("low"))
    _put("volume", d.get("volume_24h"))
    _put("volume_7d_avg", d.get("volume_7d_avg"))
    _put("price_24h_ago", d.get("price_24h_ago"))
    _put("session_low", d.get("session_low"))
    _put("session_high", d.get("session_high"))
    _put("volume_ratio", d.get("volume_ratio"))
    # Derived percents the article may cite (VPS 28-29 Nov: gate 2
    # rejected "81.8% up the range" / "44.1% up from the low" — the
    # range position as a percent — and "16.0% premium to the
    # seven-day average" — (volume_ratio - 1) as a percent. Both are
    # computed from snapshot numbers the prompt invites the model to
    # state, so they are matchable citations, like price_24h_ago.
    # FLAT v1: "30%" — the volume ratio itself as a percent
    # (volume_ratio 0.30) — is likewise invited, so volume_ratio_pct
    # (ratio * 100) is matchable too.)
    try:
        rp = float(d.get("range_position"))
    except (TypeError, ValueError):
        rp = None
    if rp is not None:
        _put("range_position_pct", rp * 100 if rp <= 1 else rp)
    try:
        vr = float(d.get("volume_ratio"))
    except (TypeError, ValueError):
        vr = None
    if vr is not None:
        _put("volume_premium_pct", (vr - 1) * 100)
        _put("volume_ratio_pct", vr * 100)
    return numbers


# Derived-arithmetic acceptance (iter1, zyel decision (b), 8 Dec 2026):
# a cited figure the model COMPUTED from pack numbers is accepted
# when — and only when — it recomputes from the snapshot within
# tolerance. Allowed operations, narrowly:
#   - difference: a - b for two distinct dollar keys (a recovery,
#     a gap to a reference price), cited as a dollar figure;
#   - ratio as a percent: (a / b) * 100 for two distinct dollar
#     keys (a share of an average), cited as a percent.
# A pack figure restated with a spelled-out unit ("$16.76 million"
# for a 16,762,895.57 volume) is a reformat, not a derivation, and
# is matched by the direct dollar rule once the unit word is read.
# EXCLUDED — a derivation that cannot be verified deterministically
# from the cited value alone is not accepted: compound derivations
# (a difference then a ratio, e.g. (high - low) / price as a
# percent), ratios of percents, products, and any operation on a
# number that is not in the snapshot. A number that merely looks
# derived but matches no recomputation still fails.
# Tolerances: derived dollars 1% relative (tighter than the 2%
# direct-match tolerance — two operands rounded to cents move a
# difference by far less); derived percents max(0.5pp, 1% relative)
# — 0.5pp covers whole-percent rounding (13% for a 13.43% ratio),
# 1% relative covers fine rounding at large percents. The security
# is in the recomputation, not the tolerance width: the cited value
# must land on a pair the pack actually contains.
_DERIVED_DOLLAR_REL_TOL = 0.01
_DERIVED_PCT_ABS_TOL = 0.5
_DERIVED_PCT_REL_TOL = 0.01
_DERIVED_DOLLAR_KEYS = ("price", "high", "low", "volume",
                        "volume_7d_avg", "price_24h_ago",
                        "session_low", "session_high")
_SPELLED_OUT_UNIT_RE = re.compile(r"(billion|million|thousand)s?\b")
_SPELLED_OUT_MULTIPLIERS = {"billion": 1e9, "million": 1e6,
                            "thousand": 1e3}


def _spelled_out_multiplier(content: str, end: int) -> float:
    """Multiplier for a spelled-out unit word directly after a
    dollar match ("$16.76 million" -> 1e6). Only the word
    immediately after the match, after whitespace, counts; a KMB
    suffix on the match itself takes precedence (callers only ask
    when there is none)."""
    match = _SPELLED_OUT_UNIT_RE.match(content[end:].lstrip())
    if not match:
        return 1.0
    return _SPELLED_OUT_MULTIPLIERS[match.group(1)]


def _derived_match(value: float, kind: str, numbers: dict) -> set:
    """Operand keys whose recomputation matches `value`, or empty.

    kind "dollar": value is a - b for distinct dollar keys, both
    present, a > b (the cited magnitude; the reverse order covers
    the other direction). kind "pct": value is (a / b) * 100 for
    distinct dollar keys, b != 0, sign-insensitive like the direct
    percent rule. Returns the operand keys (both), so callers can
    record the citation against the numbers it was computed from.
    Any other kind returns empty — no derivation is accepted by
    default."""
    if value is None or not numbers:
        return set()
    keys = [k for k in _DERIVED_DOLLAR_KEYS if k in numbers]
    if kind == "dollar":
        for a in keys:
            for b in keys:
                if a == b:
                    continue
                try:
                    cand = numbers[a] - numbers[b]
                except (TypeError, ValueError):
                    continue
                if cand <= 0:
                    continue
                if abs(value - cand) <= _DERIVED_DOLLAR_REL_TOL * cand:
                    return {a, b}
        return set()
    if kind == "pct":
        for a in keys:
            for b in keys:
                if a == b:
                    continue
                try:
                    denom = numbers[b]
                    if denom == 0:
                        continue
                    cand = numbers[a] / denom * 100
                except (TypeError, ValueError):
                    continue
                tol = max(_DERIVED_PCT_ABS_TOL,
                          _DERIVED_PCT_REL_TOL * abs(cand))
                if (abs(value - cand) <= tol
                        or abs(value + cand) <= tol):
                    return {a, b}
        return set()
    return set()


def _find_unmatched_article_numbers(content: str, numbers: dict) -> list:
    """Unit-carrying numbers in `content` matching NO snapshot value.

    Same regexes/tolerances as find_unmatched_numbers (0.15 pct /
    2% rel), except percent matching is sign-insensitive: an article
    writes "fell 48.8%" for a -48.8% move, so a cited percent matches
    when it is within tolerance of the value OR its negation.
    Returns the cited strings as they appear.
    """
    if not content or not isinstance(content, str):
        return []
    numbers = numbers or {}
    unmatched = []
    seen = set()
    pct_keys = ("change", "btc_change", "btc_relative", "range_width_pct",
                "range_position_pct", "volume_premium_pct",
                "volume_ratio_pct")
    dollar_keys = ("price", "high", "low", "volume", "volume_7d_avg",
                   "price_24h_ago", "session_low", "session_high")

    def _record(match, value, keys, closer, sign_insensitive=False,
                derived=None):
        if value is None:
            return
        for key in keys:
            if key in numbers:
                try:
                    if closer(value, numbers[key]):
                        return
                    if sign_insensitive and closer(value, -numbers[key]):
                        return
                except (TypeError, ValueError):
                    continue
        # Derived arithmetic (iter1): a cited figure that recomputes
        # from two pack numbers is a citation of those numbers, not
        # an invention — accept it here, before recording unmatched.
        if derived and _derived_match(value, derived, numbers):
            return
        display = content[match.start():match.end()].strip()
        if display and display not in seen:
            seen.add(display)
            unmatched.append(display)

    for m in _PCT_RE.finditer(content):
        _record(m, _num(m.group(1)), pct_keys, _close_pct,
                sign_insensitive=True, derived="pct")
    for m in _X_RE.finditer(content):
        _record(m, _num(m.group(1)), ("volume_ratio",), _close_pct)
    for m in _DOLLAR_RE.finditer(content):
        value = _num(m.group(1))
        if value is None:
            continue
        suffix = (m.group(2) or "").upper()
        if suffix:
            value *= _MULTIPLIERS.get(suffix, 1.0)
        else:
            # Spelled-out unit ("$16.76 million"): the same pack
            # figure in a different format, not a new number.
            value *= _spelled_out_multiplier(content, m.end())
        for key in dollar_keys:
            if key in numbers:
                try:
                    if _close_rel(value, numbers[key]):
                        break
                except (TypeError, ValueError):
                    continue
        else:
            if _derived_match(value, "dollar", numbers):
                continue
            display = content[m.start():m.end()].strip()
            if display and display not in seen:
                seen.add(display)
                unmatched.append(display)
    for m in _VOL_RE.finditer(content):
        _record(m, _num(m.group(1)), ("volume_ratio",), _close_pct)
    return unmatched


def _pack_catalyst(research_pack: dict):
    """The catalyst text from a research pack, or None. The pack
    stores it as a dict {"text": ...} or a bare string (both read).
    Non-dict packs and non-string catalyst values yield None
    (crash-safety: callers call .lower() on the result)."""
    pack = research_pack if isinstance(research_pack, dict) else {}
    catalyst = pack.get("catalyst")
    if isinstance(catalyst, dict):
        text = catalyst.get("text")
        return text if isinstance(text, str) else None
    return catalyst if isinstance(catalyst, str) else None


def _pack_missing(research_pack: dict) -> list:
    """The flat missing list from a research pack (both groups).
    Non-dict packs and non-list groups yield [] (crash-safety)."""
    pack = research_pack if isinstance(research_pack, dict) else {}
    missing = pack.get("missing") or {}
    if isinstance(missing, dict):
        items = []
        for group in (missing.get("fillable"), missing.get("unavailable")):
            if isinstance(group, (list, tuple)):
                items.extend(group)
    elif isinstance(missing, list):
        items = list(missing)
    else:
        items = []
    return [str(i) for i in items if str(i).strip()]


def _gate_completeness(article) -> "str | None":
    """Gate 6b: all keys present; deck may be empty, the rest
    non-empty strings; THE UNWRITTEN >= 25 words, ending with a
    period and containing no "?" anywhere (round 2, point 3: the
    close is a restrained observation/impression, never a
    question)."""
    if not isinstance(article, dict):
        return "article_not_a_dict"
    for key in ARTICLE_FIELDS:
        if key not in article or not isinstance(article[key], str):
            return f"article_missing_field:{key}"
    for key in ARTICLE_FIELDS:
        if key != "deck" and not article[key].strip():
            return f"article_empty_field:{key}"
    unwritten = article["unwritten"].strip()
    if len(unwritten.split()) < LONGFORM_MIN_CONCLUSION_WORDS:
        return "unwritten_too_short"
    if "?" in unwritten:
        return "unwritten_has_question"
    if not unwritten.endswith("."):
        return "unwritten_incomplete"
    return None


def _gate_em_dash(article) -> "str | None":
    """Em-dash gate (1 Jan 2027): no article field may carry
    the em dash or its sentence-dash substitutes. Returns
    "em_dash:<field>" for the first offending field.
    Non-dict / non-string fields pass here (completeness
    already reports them)."""
    fields = _em_dash_fields(article)
    return f"em_dash:{fields[0]}" if fields else None


def _em_dash_fields(article) -> list:
    """Every article field carrying a banned dash, in field
    order, so one repair round fixes them all instead of
    discovering the next field a round later."""
    if not isinstance(article, dict):
        return []
    return [key for key in ARTICLE_FIELDS
            if isinstance(article.get(key), str)
            and find_em_dash_issue(article[key])]


def _gate_literary(article, snapshot_dict) -> "str | None":
    """Literary gate (Chronicles): the opening must not be the
    killed skeleton — $SYMBOL + a move + a price/volume summary, or
    a first sentence that is a price/percentage/volume summary.
    Crash-safety: a non-dict article or a non-string opening cannot
    be judged here (completeness already reports it) — pass."""
    if not isinstance(article, dict):
        return None
    opening = article.get("opening")
    if not isinstance(opening, str):
        return None
    snap = snapshot_dict if isinstance(snapshot_dict, dict) else {}
    symbol = snap.get("symbol")
    if not isinstance(symbol, str):
        symbol = None
    if is_mechanical_opening(opening, symbol):
        return "mechanical_opening"
    return None


# Chronicles r2 (Worker A): weighing language. The v2 articles
# weighed the two readings against each other ("The cautious
# reading is stronger", "On balance, ... favor the bullish stance")
# instead of showing the two forces in prose and letting them
# stand. These constructions fail validation; the bare word
# "reading" is NOT banned ("overturn the unexplained part of this
# reading" still passes) — only the weighing constructions below.
# Case-insensitive substring match, like EDITORIAL_FORBIDDEN.
# 5-part refactor: the owner's examples from the published ENA
# article (2 Dec) join the list — "Taken at face value", "A
# restrained positive interpretation is therefore possible", "The
# evidence supports a neutral reading" — plus the "on one hand /
# on the other hand" balance framing. The two variable-middled
# constructions live in _WEIGHING_PATTERNS below.
_WEIGHING_PHRASES = (
    "reading is stronger",
    "the most supportive reading",
    "the cautious reading",
    "on balance",
    "the stronger interpretation",
    "the weaker reading",
    "the positive reading",
    "the strongest positive",
    "the strongest favorable",
    "the more proportionate reading",
    "the more defensible reading",
    # Iter1: the COMP after-leg Conflict ranked with "the
    # better-supported account" — a ranking the gate must catch,
    # hyphenated or not (hyphens are normalized before matching,
    # so the spaced form covers both).
    "better supported",
    "best supported",
    "favor the bullish",
    "favor the bearish",
    # "stronger evidence" only in its weighing uses: the PYR v2
    # close ("Which would count as stronger evidence of a changed
    # record") matches both. A bare "stronger evidence" is left
    # alone so invalidation phrasing never false-positives here.
    "would count as stronger evidence",
    "stronger evidence of",
    # Owner's examples (published ENA article, 2 Dec): hedging
    # openers and balance framing that weigh without arguing.
    "taken at face value",
    "the available data suggests",
    "this does not necessarily indicate",
    "on one hand",
    "on the other hand",
)

# Variable-middled weighing constructions (owner's examples):
# "a restrained <adj> interpretation is <adv> possible" and
# "the evidence supports a <adj> reading". Matched as regexes so
# the reason names the wording actually used.
_WEIGHING_PATTERNS = (
    re.compile(r"a restrained [a-z ]+? interpretation is [a-z ]+? possible"),
    re.compile(r"the evidence supports a [a-z ]+? reading"),
)

# D4 (article repetition): the hinge — a sentence saying the same
# evidence supports two readings, without ranking them — is NOT
# weighing. Three narrow verb frames only; everything else in the
# ban stays. _find_weighing_phrase strips only the matched hinge
# clause (not the whole sentence), so a ranking smuggled into the
# same sentence is still caught.
_HINGE_ALLOW = re.compile(
    r"both readings (stop at|turn on|rest on) the same\b"
    r"|the same [a-z ]+? supports two readings\b"
    r"|the same [a-z ]+? leaves (both|the two) readings open\b",
    re.IGNORECASE,
)


def _match_text(text: str) -> str:
    """Lowercased text with hyphens normalized to spaces, for
    marker matching (iter1: 'better-supported' is the same
    construction as 'better supported'). Normalization — rather
    than a hyphenated duplicate of every marker — covers all
    current and future multi-word markers (phrases and regexes)
    in one place. The only new exposure is a hyphenated compound
    that de-hyphenates into a marker, which the space matcher
    would already flag in its unhyphenated form ('on balance
    sheet' is flagged today), so no new false-positive class is
    introduced."""
    return text.lower().replace("-", " ")


def _find_weighing_phrase(article) -> "str | None":
    """First weighing construction in the article body, or None.

    Scans the five body sections only (title, headline, deck and
    the JSON-only invalidation are not prose). Substring phrases
    return the phrase; regex patterns return the matched text.
    Crash-safety: a non-dict article carries no weighing phrase."""
    if not isinstance(article, dict):
        return None
    text = "\n".join(str(article.get(k) or "")
                     for k in ARTICLE_SECTION_KEYS)
    # D4: strip hinge clauses first — the same evidence supporting
    # two readings is the Conflict's argument, not a ranking. The
    # strip runs on the raw text; hyphen normalization happens
    # after it, so a hyphenated ranking inside a hinge sentence is
    # still caught.
    text = _HINGE_ALLOW.sub("", text)
    lowered = _match_text(text)
    for phrase in _WEIGHING_PHRASES:
        if phrase in lowered:
            return phrase
    for pattern in _WEIGHING_PATTERNS:
        match = pattern.search(lowered)
        if match:
            return match.group(0)
    return None


def _gate_weighing(article) -> "str | None":
    """Literary gate (Chronicles r2): no weighing language — the
    conflict shows two forces in prose, it does not label or rank
    readings."""
    phrase = _find_weighing_phrase(article)
    if phrase:
        return f"weighing_language:{phrase}"
    return None


# Minor words that may stay lowercase inside a Title Case headline
# (never as the first word). Everything else must start uppercase;
# ALL CAPS headlines (the existing fixture style) pass trivially.
_HEADLINE_MINOR_WORDS = frozenset("""
a an the at in on of to for and or but with by from as vs per via
""".split())
_HEADLINE_WORD_RE = re.compile(r"[A-Za-z]+")


def _is_title_case_headline(headline: str) -> bool:
    """True when a headline is Title Case (or ALL CAPS).

    First word must start uppercase; every non-minor word must start
    uppercase; minor words may be either case. Numbers, symbols and
    the possessive "'s" carry no case. A headline with no letters
    (e.g. the "x" * 91 length probe) has no case to judge and passes
    here — the length gate reports it. The v1 SSV banner headline
    "surges at the range edge" fails: its first word is lowercase.
    NOTE (Chronicles r2): an ALL CAPS headline still passes THIS
    check — the shouting itself is rejected by the separate
    all-caps check in _gate_banner_text (headline_all_caps)."""

    text = (headline or "").replace("\u2019", "'")
    text = re.sub(r"'s\b", "", text)
    words = _HEADLINE_WORD_RE.findall(text)
    if not words:
        return True
    if not words[0][0].isupper():
        return False
    for word in words[1:]:
        if word.lower() in _HEADLINE_MINOR_WORDS:
            continue
        if not word[0].isupper():
            return False
    return True


# Chronicles r2 (Worker A): no shouting in the headline. Any
# all-caps word of 2+ letters fails gate 5 ("headline_all_caps").
# Numbers, percentages and single letters are fine ("5.1%", "A");
# a spelled-out word is fine ("Bitcoin"). Tickers are all-caps
# words too, so a headline must spell them out ("Bitcoin", not
# "BTC") or say "the token".
_ALL_CAPS_WORD_RE = re.compile(r"\b[A-Z]{2,}\b")


def _has_all_caps_word(headline: str) -> bool:
    """True when the headline contains an all-caps word of 2+
    letters."""
    return bool(_ALL_CAPS_WORD_RE.search(headline or ""))


def _gate_banner_text(article, snapshot_dict, research_pack) -> "str | None":
    """Gate 5 (JSON-level): headline <= 90 chars; headline Title
    Case (never lowercase); headline carries no all-caps word of
    2+ letters (Chronicles r2: "COLLAPSES"/"GAINS"/"SLIDES" fail);
    headline/deck numbers match the snapshot; stance echo equals
    the code-derived stance; headline verb (if any) matches the
    magnitude band; deck <= 140 chars; deck names a catalyst only
    when one exists (in words, without figures — prompt-only
    guidance; the verbatim check was deliberately removed
    8 Dec 2026, see the comment at the causal check below).
    Crash-safety: a non-dict article or a non-string
    headline/deck/stance cannot be judged here (completeness
    already reports it) — pass."""
    if not isinstance(article, dict):
        return None
    headline = article.get("headline")
    deck = article.get("deck")
    stance = article.get("stance")
    if (not isinstance(headline, str) or not isinstance(deck, str)
            or not isinstance(stance, str)):
        return None
    if len(headline) > LONGFORM_MAX_HEADLINE_CHARS:
        return "headline_too_long"
    if not _is_title_case_headline(headline):
        return "headline_not_title_case"
    if _has_all_caps_word(headline):
        return "headline_all_caps"
    numbers = _article_numbers(snapshot_dict)
    unmatched = (_find_unmatched_article_numbers(headline, numbers)
                 + _find_unmatched_article_numbers(deck, numbers))
    if unmatched:
        return f"headline_deck_number_not_in_snapshot:{unmatched[0]}"
    pack = research_pack if isinstance(research_pack, dict) else {}
    expected_stance = pack.get("stance")
    if not expected_stance:
        snap = snapshot_dict if isinstance(snapshot_dict, dict) else {}
        chg = snap.get("change_24h", 0)
        expected_stance = derive_stance(chg, pack.get("category"))
    if stance.strip().upper() != expected_stance:
        return "stance_mismatch"
    snap = snapshot_dict if isinstance(snapshot_dict, dict) else {}
    chg = snap.get("change_24h", 0)
    expected_verb = verb_for_change(chg)
    lowered = headline.lower()
    for _floor, bearish, bullish in VERB_SCALE:
        for verb in (bearish, bullish):
            if verb.lower() in lowered and verb != expected_verb:
                return "headline_verb_mismatch"
    if len(deck) > DECK_MAX_CHARS:
        return "deck_too_long"
    catalyst = _pack_catalyst(research_pack)
    if _CAUSAL_RE.search(deck):
        if not catalyst:
            return "deck_names_catalyst_without_one"
        # DELIBERATE GATE WEAKENING (8 Dec 2026, zyel's catalyst
        # reword): the old verbatim-substring check
        # (deck_catalyst_not_verbatim) is removed on purpose. The
        # deck rule is now prompt-only guidance — name the
        # catalyst's claim in words, without any figure from it —
        # and a deck that paraphrases the claim must pass here.
        # Gate 1 above still blocks any catalyst figure in
        # headline/deck (headline_deck_number_not_in_snapshot), so
        # a deck quoting figures fails there.
    return None


def _gate_unsupported(article, snapshot_dict, research_pack) -> "str | None":
    """Gate 2: every unit-carrying number in every field matches the
    snapshot; no causal claim without a named catalyst.
    Crash-safety: a non-dict article cannot be judged here
    (completeness already reports it) — pass; non-string fields
    are read as their str() form, as before for well-formed input
    they are strings and the text is identical."""
    if not isinstance(article, dict):
        return None
    numbers = _article_numbers(snapshot_dict)
    text = "\n".join(str(article.get(k) or "") for k in ARTICLE_FIELDS)
    unmatched = _find_unmatched_article_numbers(text, numbers)
    if unmatched:
        return f"number_not_in_snapshot:{unmatched[0]}"
    if _CAUSAL_RE.search(text) and not _pack_catalyst(research_pack):
        return "causal_claim_without_catalyst"
    return None


def _cited_number_keys(content: str, numbers: dict) -> set:
    """Snapshot number keys cited in `content`.

    Same regexes and tolerances as the gate-2 matcher
    (_find_unmatched_article_numbers), but instead of reporting
    unmatched citations it records WHICH snapshot keys each cited
    value matches. A cited value records every key it matches
    ($0.019 is both `low` and `session_low`; "fell 48.8%" matches
    `change` -48.8 by the sign-insensitive percent rule). Used by
    the progression gate to tell restatement from new material:
    the same number re-cited is not a new fact, however it is
    reworded.
    """
    if not content or not isinstance(content, str):
        return set()
    numbers = numbers or {}
    cited = set()
    pct_keys = ("change", "btc_change", "btc_relative", "range_width_pct",
                "range_position_pct", "volume_premium_pct",
                "volume_ratio_pct")

    def _pct(value):
        if value is None:
            return
        matched = False
        for key in pct_keys:
            if key in numbers:
                try:
                    if (_close_pct(value, numbers[key])
                            or _close_pct(value, -numbers[key])):
                        cited.add(key)
                        matched = True
                except (TypeError, ValueError):
                    continue
        # Derived arithmetic (iter1): a recomputable ratio cites
        # the two pack numbers it was computed from — but only when
        # it matches NO direct key. A value that already matches
        # directly (e.g. a rounded volume) must not ALSO collect
        # operand keys from a coincidental recomputation (a
        # difference that is ~one operand, the other negligible),
        # or the restatement check would see phantom citations.
        if not matched:
            cited.update(_derived_match(value, "pct", numbers))

    for m in _PCT_RE.finditer(content):
        _pct(_num(m.group(1)))
    for m in _X_RE.finditer(content):
        value = _num(m.group(1))
        if value is not None and "volume_ratio" in numbers:
            try:
                if _close_pct(value, numbers["volume_ratio"]):
                    cited.add("volume_ratio")
            except (TypeError, ValueError):
                pass
    dollar_keys = ("price", "high", "low", "volume", "volume_7d_avg",
                   "price_24h_ago", "session_low", "session_high")
    for m in _DOLLAR_RE.finditer(content):
        value = _num(m.group(1))
        if value is None:
            continue
        suffix = (m.group(2) or "").upper()
        if suffix:
            value *= _MULTIPLIERS.get(suffix, 1.0)
        else:
            value *= _spelled_out_multiplier(content, m.end())
        matched = False
        for key in dollar_keys:
            if key in numbers:
                try:
                    if _close_rel(value, numbers[key]):
                        cited.add(key)
                        matched = True
                except (TypeError, ValueError):
                    continue
        # Derived arithmetic (iter1): a recomputable difference
        # cites the two pack numbers it was computed from — only
        # when no direct key matched (see _pct above: a rounded
        # figure must not also collect coincidental operand keys).
        if not matched:
            cited.update(_derived_match(value, "dollar", numbers))
    for m in _VOL_RE.finditer(content):
        value = _num(m.group(1))
        if value is not None and "volume_ratio" in numbers:
            try:
                if _close_pct(value, numbers["volume_ratio"]):
                    cited.add("volume_ratio")
            except (TypeError, ValueError):
                pass
    return cited


# The progression gate (gate 1 family): how many distinct snapshot
# numbers the article cites, and whether the hidden context advances
# them. Five distinct numbers is the floor a real article clears
# easily (24h-ago price, low, high, range position, volume,
# BTC-relative are six before the conflict even starts); three is
# the shape of a restatement article that rides one move, one price
# and one volume figure through all five parts. Both floors scale
# down when the snapshot itself carries fewer numbers, so a thin
# pack can never make the gate unpassable.
_MIN_DISTINCT_CITED_NUMBERS = 5
_MIN_NEW_HIDDEN_CONTEXT_NUMBERS = 2


def _gate_progression(article, snapshot_dict) -> "str | None":
    """Gate 1 (progression): the numbers must move forward, not
    circle. Fails when (a) the article cites fewer than 5 distinct
    snapshot numbers overall, or (b) the hidden context introduces
    fewer than 2 numbers neither the opening nor the development
    already cited. Synonym swaps cannot pass it: a reworded
    restatement still cites the same snapshot key, so it adds no new
    number. The "new numbers" requirement lives in Hidden Context
    (the numbers' home) under the 5-part contract — Development is
    judged on chronological narrative, not number count.

    Deliberately NOT a per-number spread cap: a session low or high
    legitimately anchors all five parts of a rich article (the
    pyr_chronicle_good fixture cites its low in every part while
    citing 13 distinct numbers overall), so a number recurring
    across parts is restatement only when the article is thin —
    which rule (a) already catches."""
    if not isinstance(article, dict):
        return None
    numbers = _article_numbers(snapshot_dict)
    cited = {k: _cited_number_keys(article.get(k), numbers)
             for k in ARTICLE_SECTION_KEYS}
    available = set(numbers)
    distinct = set().union(*cited.values())
    required_distinct = min(_MIN_DISTINCT_CITED_NUMBERS, len(available))
    if len(distinct) < required_distinct:
        return f"too_few_distinct_numbers:{len(distinct)}"
    earlier = cited["opening"] | cited["development"]
    new_possible = len(available - earlier)
    required_new = min(_MIN_NEW_HIDDEN_CONTEXT_NUMBERS, new_possible)
    if len(cited["hidden_context"] - earlier) < required_new:
        return "hidden_context_adds_no_new_numbers"
    return None


def _split_paragraphs(text: str) -> list:
    """The blank-line-separated paragraphs of one article part.
    Non-string input has no paragraphs (crash-safety)."""
    if not isinstance(text, str):
        return []
    return [p.strip() for p in re.split(r"\n\s*\n", text)
            if p.strip()]


# One job per paragraph (Chronicles round 2, point 2; re-keyed
# 5-part refactor): a paragraph in the opening, development or
# conflict must not mix missing-data material with a verdict, and
# a verdict lives only in THE UNWRITTEN. Limitation markers are
# confined to Hidden Context — the single home for any discrepancy
# or limitation — so the GALA v2 shape (a second conflict
# paragraph naming what the record cannot establish) no longer
# passes. The markers are structural phrasings, not the exact
# sentences Worker A bans from the model's output — "conclusion
# rests", "supports a bearish/bullish", "is the more" survive those
# bans, so the gate still fires on whatever verdict wording
# remains. No per-paragraph word cap: measured on the five v2 test
# articles, good chronicles run 145-170 words while the packed
# conflicts run 173-186, so any cap between them would overfit
# five samples by a few words.
_PARAGRAPH_LIMITATION_MARKERS = (
    "unavailable",
    "not identified",
    "does not identify",
    "no catalyst",
    "no news catalyst",
    "would help distinguish",
    "remains unknown",
    "not established",
    "without those records",
    "absent from the data",
    "unresolved evidence",
)

_PARAGRAPH_CONCLUSION_MARKERS = (
    "conclusion rests",
    "supports a bearish",
    "supports a bullish",
    "supports a neutral",
    "support a bearish",
    "support a bullish",
    "support a neutral",
    "favor the",
    "favours the",
    "favors the",
    "is the more",
    "on balance",
    "the stance stays",
    "better supported",
)


def _paragraph_markers(paragraph: str):
    """(limitation markers, conclusion markers) found in one
    paragraph, matched case-insensitively as substrings, hyphens
    normalized (iter1: 'better-supported' matches 'better
    supported' — same _match_text rule as the weighing gate)."""
    lowered = _match_text(paragraph)
    limitations = [m for m in _PARAGRAPH_LIMITATION_MARKERS
                   if m in lowered]
    conclusions = [m for m in _PARAGRAPH_CONCLUSION_MARKERS
                   if m in lowered]
    return limitations, conclusions


def _gate_paragraph_jobs(article) -> "str | None":
    """Gate 1 (one job per paragraph, 5-part contract): in the
    opening, development, hidden context and conflict, no paragraph
    may contain BOTH a limitation marker and a conclusion marker
    (the PYR v2 conflict packed interpretation + missing data +
    "the bearish conclusion rests on..." into one ~184-word
    paragraph); no paragraph in any of those parts may carry a
    conclusion marker at all (a verdict marker closes the argument;
    the Conflict shows the two readings and lets them stand, and
    The Unwritten states what would change the read); limitation
    markers are confined to Hidden Context, so a limitations
    paragraph in the opening, development or conflict fails; and
    the conflict must run at least two paragraphs, so the bullish
    and bearish cases cannot share one paragraph. Uses .get() —
    tests call this gate with partial articles (one part + one
    conflict). Crash-safety: a non-dict article cannot be judged
    here — pass."""
    if not isinstance(article, dict):
        return None
    for key in ("opening", "development", "hidden_context", "conflict"):
        for paragraph in _split_paragraphs(article.get(key) or ""):
            limitations, conclusions = _paragraph_markers(paragraph)
            if limitations and conclusions:
                return f"paragraph_mixed_jobs:{key}"
            if conclusions:
                return f"conclusion_in_body:{key}"
            if key != "hidden_context" and limitations:
                return f"limitation_outside_hidden_context:{key}"
    if len(_split_paragraphs(article.get("conflict") or "")) < 2:
        return "conflict_single_paragraph"
    return None


# The one-disclosure rule (5-part refactor): a discrepancy or
# limitation is disclosed in exactly one section — Hidden Context —
# once, proportionally. The detector is the established limitation
# detector (a negation word AND a limitation topic word in one
# sentence) PLUS discrepancy phrasings the old detector was blind
# to: the published ENA article restated its discrepancy as "the
# path markers and range do not reconcile cleanly" and "the listed
# prices themselves imply a different direction", neither of which
# carries a negation + topic pair.
_DISCREPANCY_RE = re.compile(
    r"\b(?:reconcil\w*|contradict\w*|discrep\w*|mismatch\w*|"
    r"incoheren\w*|inconsistent)\b|"
    r"impl\w+ a different|points? the other",
    re.IGNORECASE)


def _disclosure_sentences(text: str) -> list:
    """Sentences carrying a disclosure: a limitation sentence
    (negation + topic word, spec §6.1) or a discrepancy phrasing
    ("do not reconcile", "imply a different direction").
    Non-string input carries no disclosures (crash-safety)."""
    if not isinstance(text, str):
        return []
    out = []
    for sent in _SENTENCE_RE.split(text):
        stripped = sent.strip()
        if not stripped:
            continue
        lowered = stripped.lower()
        if _DISCREPANCY_RE.search(lowered):
            out.append(stripped)
        elif _NEG_RE.search(lowered) and _LIMIT_TOPIC_RE.search(lowered):
            out.append(stripped)
    return out


def _gate_repetition(article, snapshot_dict=None) -> "str | None":
    """Gate 1: no part pair with content-word Jaccard > 0.45; the
    disclosure budget — discrepancy/limitation sentences live in
    exactly one section (Hidden Context), at most 2 there; and a
    cross-section restatement check — a negated sentence in another
    section re-citing >= 2 of the snapshot keys the Hidden Context
    disclosure cites fails even when reworded past the sentence
    detector (a reworded restatement still cites the same keys).
    The cross-section check needs the snapshot, so it runs only
    when `snapshot_dict` is given (validate_article_json passes
    it); direct calls without one still enforce the Jaccard and
    budget rules. Crash-safety: a non-dict article or non-string
    sections cannot be judged here — pass (completeness already
    reports the structural defect)."""
    if not isinstance(article, dict):
        return None
    sections = {k: article.get(k, "") for k in ARTICLE_SECTION_KEYS}
    words = {k: _content_words(v) for k, v in sections.items()}
    keys = list(ARTICLE_SECTION_KEYS)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if _jaccard(words[keys[i]], words[keys[j]]) > 0.45:
                return (f"section_repetition:{keys[i]}:{keys[j]}")
    disclosure = {k: _disclosure_sentences(sections[k]) for k in keys}
    if snapshot_dict is not None:
        numbers = _article_numbers(snapshot_dict)
        home_keys = set()
        for sent in disclosure["hidden_context"]:
            home_keys |= _cited_number_keys(sent, numbers)
        if home_keys:
            # A negated sentence re-citing the disclosure's keys is
            # a restatement even when reworded past the detector
            # ("did not match the $0.1034 level" names no topic).
            for key in keys:
                if key == "hidden_context":
                    continue
                restated = set()
                section_text = sections[key]
                if not isinstance(section_text, str):
                    section_text = ""
                for sent in _SENTENCE_RE.split(section_text):
                    lowered = sent.lower()
                    if (_NEG_RE.search(lowered)
                            or " not " in f" {lowered} "
                            or "n't" in lowered):
                        restated |= _cited_number_keys(sent, numbers)
                if len(restated & home_keys) >= 2:
                    return f"cross_section_restatement:{key}"
    for key in keys:
        if key == "hidden_context":
            continue
        if disclosure[key]:
            return f"limitation_restatement:{key}"
    if len(disclosure["hidden_context"]) > 2:
        return "limitation_restatement:hidden_context"
    return None


def _gate_missing(article, research_pack) -> "str | None":
    """Gate 3: HIDDEN CONTEXT names >= 1 item from the pack's
    missing list (named specifically, as before — only its HOME
    moved, from conflict/last-word to Hidden Context). If the
    pack's missing list is empty, the gate passes vacuously
    (nothing to name) — NOTE: the old gate FAILED an empty list
    (missing_data_not_named, the loop never matched); the vacuous
    pass is the fix, recorded here. D5: at most 2 UNAVAILABLE
    items may be named — more is a catalogue, not a limitation
    ("missing_list_catalogue:hidden_context"); FILLABLE items are
    exempt from the count. Crash-safety: a non-dict article cannot
    be judged here — pass."""
    if not isinstance(article, dict):
        return None
    items = _pack_missing(research_pack)
    if not items:
        return None
    text = (article.get("hidden_context") or "").lower()
    for item in items:
        if item.lower() in text:
            break
    else:
        return "missing_data_not_named"
    pack = research_pack if isinstance(research_pack, dict) else {}
    missing = pack.get("missing") or {}
    unavailable = []
    if isinstance(missing, dict):
        group = missing.get("unavailable")
        if isinstance(group, (list, tuple)):
            unavailable = [str(i) for i in group if str(i).strip()]
    named = sum(1 for item in unavailable if item.lower() in text)
    if named > 2:
        return "missing_list_catalogue:hidden_context"
    return None


def _gate_differentiation(article) -> "str | None":
    """Gate 4: all 5 parts present/non-empty with word minimums
    (UNWRITTEN >= 25, the others >= 30); pairwise Jaccard <= 0.45;
    each part adds >= 5 new content words vs all earlier parts
    (OPENING exempt). Crash-safety: a non-dict article cannot be
    judged here — pass (completeness already reports it)."""
    if not isinstance(article, dict):
        return None
    for key in ARTICLE_SECTION_KEYS:
        text = article.get(key, "")
        if not isinstance(text, str) or not text.strip():
            return f"missing_section:{key}"
        words = len(text.split())
        if key == "unwritten":
            if words < LONGFORM_MIN_CONCLUSION_WORDS:
                return "unwritten_too_short"
        elif words < LONGFORM_MIN_SECTION_WORDS:
            return f"section_too_short:{key}"
    words = {k: _content_words(article[k]) for k in ARTICLE_SECTION_KEYS}
    keys = list(ARTICLE_SECTION_KEYS)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if _jaccard(words[keys[i]], words[keys[j]]) > 0.45:
                return (f"section_repetition:{keys[i]}:{keys[j]}")
    seen: set = set()
    for idx, key in enumerate(keys):
        if idx == 0:
            seen |= words[key]
            continue
        if len(words[key] - seen) < 5:
            return f"section_adds_no_new_info:{key}"
        seen |= words[key]
    return None


# Failure = (reason, gate, field)
#   reason: the exact reason string today's gates already return
#           (e.g. "mechanical_opening", "weighing_language:the
#           cautious reading", "headline_all_caps") — unchanged, so
#           existing log greps and the _FIELD_REPAIR_* maps keep
#           matching.
#   gate:   today's gate label ("6b", "1", "2", "3", "4", "5").
#   field:  the JSON field the failure belongs to, or None when the
#           failure is structural or unattributable (e.g.
#           "article_not_a_dict", "stance_mismatch" — a deterministic
#           code fix, not a field repair).
# A list, not a dict: reasons are not unique keys in general (two
# gates can return the same reason string; a field can carry two
# failures), and a list preserves order and multiplicity.
#
# Attribution is computed here, by the collector — not by the gates,
# which stay pure (str | None). Reasons carrying an embedded payload
# (weighing_language:<phrase>, section_too_short:<key>, ...) carry
# the attribution in the reason itself; the locatable ones
# (headline_deck_number_not_in_snapshot:<n>,
# number_not_in_snapshot:<n>) are found by searching the article.
_PAYLOAD_KEY_PREFIXES = (
    "section_too_short:",
    "missing_section:",
    "article_missing_field:",
    "article_empty_field:",
    "limitation_restatement:",
    "section_adds_no_new_info:",
    "cross_section_restatement:",
    "paragraph_mixed_jobs:",
    "conclusion_in_body:",
    "limitation_outside_hidden_context:",
)


def _field_for_reason(reason, article) -> "str | None":
    """The JSON field a failure reason belongs to, or None.

    `article` is searched (never assumed well-formed) only for the
    locatable number reasons; every other rule parses the reason
    string itself. A non-dict article yields None for the search
    rules and falls through to the parse rules."""
    if not isinstance(reason, str):
        return None
    if reason.startswith("em_dash:"):
        field = reason.split(":", 1)[1]
        return field if field in ARTICLE_FIELDS else None
    if reason.startswith("weighing_language:"):
        return "conflict"
    if reason == "mechanical_opening":
        return "opening"
    if reason == "conflict_single_paragraph":
        return "conflict"
    if reason == "missing_data_not_named":
        return "hidden_context"
    if reason.startswith("missing_list_catalogue:"):
        return "hidden_context"
    if reason == "stance_mismatch":
        # Deterministic code fix (overwrite article["stance"] with
        # the pack stance), not a field repair.
        return None
    if reason.startswith("headline_deck_number_not_in_snapshot:"):
        number = reason.split(":", 1)[1]
        if isinstance(article, dict):
            for key in ("headline", "deck"):
                value = article.get(key)
                if isinstance(value, str) and number in value:
                    return key
        return None
    if reason.startswith("number_not_in_snapshot:"):
        number = reason.split(":", 1)[1]
        if isinstance(article, dict):
            for key in ARTICLE_SECTION_KEYS:
                value = article.get(key)
                if isinstance(value, str) and number in value:
                    return key
        return None
    if reason.startswith("section_repetition:"):
        parts = reason.split(":")
        if len(parts) >= 3 and parts[2] in ARTICLE_FIELDS:
            return parts[2]
        return None
    if reason.startswith("headline_"):
        return "headline"
    if reason.startswith("deck_"):
        return "deck"
    if reason.startswith("unwritten_"):
        return "unwritten"
    if reason.startswith("hidden_context_adds_no_new_numbers"):
        return "hidden_context"
    for prefix in _PAYLOAD_KEY_PREFIXES:
        if reason.startswith(prefix):
            key = reason[len(prefix):]
            return key if key in ARTICLE_FIELDS else None
    # Structural / unattributable: "json_invalid",
    # "article_not_a_dict", "too_few_distinct_numbers:<n>",
    # "causal_claim_without_catalyst", and anything else carrying
    # no field and no locatable payload.
    return None


def collect_article_failures(article, snapshot_dict, research_pack):
    """Validate a parsed article JSON dict against spec §6 — all
    gates, always, in production gate order.

    Returns a list of (reason, gate, field) tuples; [] means pass.
    Every gate runs even after an earlier one fails (first-failure-
    wins hid latent failures: PYR attempt 1 carried three, CREAM
    attempt 1 four). Each gate call is guarded so a gate that cannot
    judge malformed input cannot take the collector down with it —
    the gates are hardened individually (non-dict / non-string input
    passes there, since _gate_completeness already reports the
    structural defect); the guard is defence in depth only."""
    failures = []
    # Em-dash gate reports every offending field at once (one
    # repair round fixes all), unlike the one-reason gates.
    try:
        for field in _em_dash_fields(article):
            failures.append((f"em_dash:{field}", "1", field))
    except Exception:
        failures.append(("gate_exception:1", "1", None))
    for gate, fn in (
        ("6b", lambda: _gate_completeness(article)),
        ("1", lambda: _gate_literary(article, snapshot_dict)),
        ("1", lambda: _gate_weighing(article)),
        ("5", lambda: _gate_banner_text(article, snapshot_dict,
                                        research_pack)),
        ("2", lambda: _gate_unsupported(article, snapshot_dict,
                                        research_pack)),
        ("1", lambda: _gate_repetition(article, snapshot_dict)),
        ("1", lambda: _gate_progression(article, snapshot_dict)),
        ("1", lambda: _gate_paragraph_jobs(article)),
        ("3", lambda: _gate_missing(article, research_pack)),
        ("4", lambda: _gate_differentiation(article)),
    ):
        try:
            reason = fn()
        except Exception:
            failures.append((f"gate_exception:{gate}", gate, None))
            continue
        if reason:
            failures.append(
                (reason, gate, _field_for_reason(reason, article)))
    return failures


def validate_article_json(article, snapshot_dict, research_pack):
    """Validate a parsed article JSON dict against spec §6.

    Backward-compatible wrapper around collect_article_failures:
    first failure wins, as before. Returns (True, None, None) on
    pass, else (False, reason, failed_gate) with failed_gate one of
    "1", "2", "3", "4", "5", "6b" (first failure in gate order 6b,
    literary, weighing, 5, 2, 1, 3, 4). `snapshot_dict` is the
    research pack's facts (snapshot numbers + path facts);
    `research_pack` carries stance/catalyst/missing.
    """
    failures = collect_article_failures(
        article, snapshot_dict, research_pack)
    if not failures:
        return (True, None, None)
    reason, gate, _field = failures[0]
    return (False, reason, gate)
