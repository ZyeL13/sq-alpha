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
    "find_unmatched_numbers",
    "parse_json_reply",
    "validate_article_json",
    "validate_draft_json",
]

REQUIRED_FIELDS = ("event", "fact", "interpretation", "angle", "post")

# Article JSON contract (Chronicles, spec §4.2): the 9 content keys
# (title, stance + 4 parts + invalidation) plus headline + deck.
# `deck` may be an empty string; every other field must be a
# non-empty string. `invalidation` is validated present (gate 6b)
# but is NEVER assembled into the published body (Chronicles v2).
ARTICLE_FIELDS = (
    "title", "stance", "opening", "chronicle", "conflict",
    "last_word", "invalidation", "headline", "deck",
)
ARTICLE_SECTION_KEYS = (
    "opening", "chronicle", "conflict", "last_word",
)
# JSON key -> LONGFORM_SECTIONS label (for the shared word minimums).
ARTICLE_SECTION_LABELS = {
    "opening": "THE OPENING",
    "chronicle": "THE CHRONICLE",
    "conflict": "THE UNWRITTEN CONFLICT",
    "last_word": "THE LAST WORD",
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
    r"amid\b.*\b(?:announcement|launch|hack|exploit)\b",
    re.IGNORECASE)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _content_words(text: str) -> set:
    """Lowercased content-word set of a section (stopwords removed)."""
    return {w for w in _WORD_RE.findall((text or "").lower())
            if w not in _ARTICLE_STOPWORDS}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _limitation_sentences(text: str) -> list:
    """Sentences carrying a limitation: a negation word AND a
    limitation topic word in the same sentence (spec §6.1)."""
    out = []
    for sent in _SENTENCE_RE.split(text or ""):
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

    d = snapshot_dict or {}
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

    def _record(match, value, keys, closer, sign_insensitive=False):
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
        display = content[match.start():match.end()].strip()
        if display and display not in seen:
            seen.add(display)
            unmatched.append(display)

    for m in _PCT_RE.finditer(content):
        _record(m, _num(m.group(1)), pct_keys, _close_pct,
                sign_insensitive=True)
    for m in _X_RE.finditer(content):
        _record(m, _num(m.group(1)), ("volume_ratio",), _close_pct)
    for m in _DOLLAR_RE.finditer(content):
        value = _num(m.group(1))
        if value is None:
            continue
        suffix = (m.group(2) or "").upper()
        value *= _MULTIPLIERS.get(suffix, 1.0)
        for key in dollar_keys:
            if key in numbers:
                try:
                    if _close_rel(value, numbers[key]):
                        break
                except (TypeError, ValueError):
                    continue
        else:
            display = content[m.start():m.end()].strip()
            if display and display not in seen:
                seen.add(display)
                unmatched.append(display)
    for m in _VOL_RE.finditer(content):
        _record(m, _num(m.group(1)), ("volume_ratio",), _close_pct)
    return unmatched


def _pack_catalyst(research_pack: dict):
    """The catalyst text from a research pack, or None. The pack
    stores it as a dict {"text": ...} or a bare string (both read)."""
    pack = research_pack or {}
    catalyst = pack.get("catalyst")
    if isinstance(catalyst, dict):
        return catalyst.get("text")
    return catalyst


def _pack_missing(research_pack: dict) -> list:
    """The flat missing list from a research pack (both groups)."""
    pack = research_pack or {}
    missing = pack.get("missing") or {}
    if isinstance(missing, dict):
        items = list(missing.get("fillable") or []) + list(
            missing.get("unavailable") or [])
    elif isinstance(missing, list):
        items = list(missing)
    else:
        items = []
    return [str(i) for i in items if str(i).strip()]


def _gate_completeness(article) -> "str | None":
    """Gate 6b: all keys present; deck may be empty, the rest
    non-empty strings; THE LAST WORD >= 25 words, ending with a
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
    last_word = article["last_word"].strip()
    if len(last_word.split()) < LONGFORM_MIN_CONCLUSION_WORDS:
        return "last_word_too_short"
    if "?" in last_word:
        return "last_word_has_question"
    if not last_word.endswith("."):
        return "last_word_incomplete"
    return None


def _gate_literary(article, snapshot_dict) -> "str | None":
    """Literary gate (Chronicles): the opening must not be the
    killed skeleton — $SYMBOL + a move + a price/volume summary, or
    a first sentence that is a price/percentage/volume summary."""
    symbol = (snapshot_dict or {}).get("symbol")
    if is_mechanical_opening(article["opening"], symbol):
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
    "favor the bullish",
    "favor the bearish",
    # "stronger evidence" only in its weighing uses: the PYR v2
    # close ("Which would count as stronger evidence of a changed
    # record") matches both. A bare "stronger evidence" is left
    # alone so invalidation phrasing never false-positives here.
    "would count as stronger evidence",
    "stronger evidence of",
)


def _find_weighing_phrase(article) -> "str | None":
    """First weighing construction in the article body, or None.

    Scans the four body sections only (title, headline, deck and
    the JSON-only invalidation are not prose)."""
    text = "\n".join(str(article.get(k) or "")
                     for k in ARTICLE_SECTION_KEYS)
    lowered = text.lower()
    for phrase in _WEIGHING_PHRASES:
        if phrase in lowered:
            return phrase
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
    when one exists (and then verbatim)."""
    headline = article["headline"]
    deck = article["deck"]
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
    pack = research_pack or {}
    expected_stance = pack.get("stance")
    if not expected_stance:
        chg = (snapshot_dict or {}).get("change_24h", 0)
        expected_stance = derive_stance(chg, pack.get("category"))
    if article["stance"].strip().upper() != expected_stance:
        return "stance_mismatch"
    chg = (snapshot_dict or {}).get("change_24h", 0)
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
        if catalyst.lower() not in deck.lower():
            return "deck_catalyst_not_verbatim"
    return None


def _gate_unsupported(article, snapshot_dict, research_pack) -> "str | None":
    """Gate 2: every unit-carrying number in every field matches the
    snapshot; no causal claim without a named catalyst."""
    numbers = _article_numbers(snapshot_dict)
    text = "\n".join(str(article[k]) for k in ARTICLE_FIELDS)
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
        for key in pct_keys:
            if key in numbers:
                try:
                    if (_close_pct(value, numbers[key])
                            or _close_pct(value, -numbers[key])):
                        cited.add(key)
                except (TypeError, ValueError):
                    continue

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
        value *= _MULTIPLIERS.get(suffix, 1.0)
        for key in dollar_keys:
            if key in numbers:
                try:
                    if _close_rel(value, numbers[key]):
                        cited.add(key)
                except (TypeError, ValueError):
                    continue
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
# numbers the article cites, and whether the chronicle advances
# them. Five distinct numbers is the floor a real chronicle clears
# easily (24h-ago price, low, high, range position, volume,
# BTC-relative are six before the conflict even starts); three is
# the shape of a restatement article that rides one move, one price
# and one volume figure through all four parts. Both floors scale
# down when the snapshot itself carries fewer numbers, so a thin
# pack can never make the gate unpassable.
_MIN_DISTINCT_CITED_NUMBERS = 5
_MIN_NEW_CHRONICLE_NUMBERS = 2


def _gate_progression(article, snapshot_dict) -> "str | None":
    """Gate 1 (progression): the numbers must move forward, not
    circle. Fails when (a) the article cites fewer than 5 distinct
    snapshot numbers overall, or (b) the chronicle introduces fewer
    than 2 numbers the opening did not already cite. Synonym swaps
    cannot pass it: a reworded restatement still cites the same
    snapshot key, so it adds no new number.

    Deliberately NOT a per-number spread cap: a session low or high
    legitimately anchors all four parts of a rich article (the
    pyr_chronicle_good fixture cites its low in every part while
    citing 13 distinct numbers overall), so a number recurring
    across parts is restatement only when the article is thin —
    which rule (a) already catches."""
    numbers = _article_numbers(snapshot_dict)
    cited = {k: _cited_number_keys(article[k], numbers)
             for k in ARTICLE_SECTION_KEYS}
    available = set(numbers)
    distinct = set().union(*cited.values())
    required_distinct = min(_MIN_DISTINCT_CITED_NUMBERS, len(available))
    if len(distinct) < required_distinct:
        return f"too_few_distinct_numbers:{len(distinct)}"
    new_possible = len(available - cited["opening"])
    required_new = min(_MIN_NEW_CHRONICLE_NUMBERS, new_possible)
    if len(cited["chronicle"] - cited["opening"]) < required_new:
        return "chronicle_adds_no_new_numbers"
    return None


def _split_paragraphs(text: str) -> list:
    """The blank-line-separated paragraphs of one article part."""
    return [p.strip() for p in re.split(r"\n\s*\n", text or "")
            if p.strip()]


# One job per paragraph (Chronicles round 2, point 2): a paragraph
# in the chronicle/conflict must not mix missing-data material with
# a verdict, and a verdict lives only in THE LAST WORD. The markers
# are structural phrasings, not the exact sentences Worker A bans
# from the model's output — "conclusion rests", "supports a
# bearish/bullish", "is the more" survive those bans, so the gate
# still fires on whatever verdict wording remains. No per-paragraph
# word cap: measured on the five v2 test articles, good chronicles
# run 145-170 words while the packed conflicts run 173-186, so any
# cap between them would overfit five samples by a few words.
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
    paragraph, matched case-insensitively as substrings."""
    lowered = paragraph.lower()
    limitations = [m for m in _PARAGRAPH_LIMITATION_MARKERS
                   if m in lowered]
    conclusions = [m for m in _PARAGRAPH_CONCLUSION_MARKERS
                   if m in lowered]
    return limitations, conclusions


def _gate_paragraph_jobs(article) -> "str | None":
    """Gate 1 (one job per paragraph): in the chronicle and the
    conflict, no paragraph may contain BOTH a limitation marker and
    a conclusion marker (the PYR v2 conflict packed interpretation
    + missing data + "the bearish conclusion rests on..." into one
    ~184-word paragraph); no paragraph in either part may carry a
    conclusion marker at all (the verdict lives only in THE LAST
    WORD); and the conflict must run at least two paragraphs, so the
    missing-data material cannot share a paragraph with the
    interpretation. The GALA v2 conflict is the passing shape: one
    paragraph weighing the readings, a second naming what the record
    cannot establish."""
    for key in ("chronicle", "conflict"):
        for paragraph in _split_paragraphs(article[key]):
            limitations, conclusions = _paragraph_markers(paragraph)
            if limitations and conclusions:
                return f"paragraph_mixed_jobs:{key}"
            if conclusions:
                return f"conclusion_in_body:{key}"
    if len(_split_paragraphs(article["conflict"])) < 2:
        return "conflict_single_paragraph"
    return None


def _gate_repetition(article) -> "str | None":
    """Gate 1: no part pair with content-word Jaccard > 0.45;
    at most 4 limitation sentences outside CONFLICT + LAST WORD
    (the allowed home for limitations), at most 2 inside any single
    other part."""
    sections = {k: article[k] for k in ARTICLE_SECTION_KEYS}
    words = {k: _content_words(v) for k, v in sections.items()}
    keys = list(ARTICLE_SECTION_KEYS)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if _jaccard(words[keys[i]], words[keys[j]]) > 0.45:
                return (f"section_repetition:{keys[i]}:{keys[j]}")
    outside = 0
    for key in ARTICLE_SECTION_KEYS:
        if key in ("conflict", "last_word"):
            continue
        hits = _limitation_sentences(sections[key])
        if len(hits) > 2:
            return f"limitation_restatement:{key}"
        outside += len(hits)
    if outside > 4:
        return "limitation_restatement:outside_conflict_last_word"
    return None


def _gate_missing(article, research_pack) -> "str | None":
    """Gate 3: CONFLICT or LAST WORD names >= 1 item from the
    pack's missing list."""
    text = (article["conflict"] + "\n" + article["last_word"]).lower()
    for item in _pack_missing(research_pack):
        if item.lower() in text:
            return None
    return "missing_data_not_named"


def _gate_differentiation(article) -> "str | None":
    """Gate 4: all 4 parts present/non-empty with word minimums
    (LAST WORD >= 25, the others >= 30); pairwise Jaccard <= 0.45;
    each part adds >= 5 new content words vs all earlier parts
    (OPENING exempt)."""
    for key in ARTICLE_SECTION_KEYS:
        text = article.get(key, "")
        if not isinstance(text, str) or not text.strip():
            return f"missing_section:{key}"
        words = len(text.split())
        if key == "last_word":
            if words < LONGFORM_MIN_CONCLUSION_WORDS:
                return "last_word_too_short"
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


def validate_article_json(article, snapshot_dict, research_pack):
    """Validate a parsed article JSON dict against spec §6.

    Returns (True, None, None) on pass, else (False, reason,
    failed_gate) with failed_gate one of "1", "2", "3", "4", "5",
    "6b" (first failure wins, in gate order 6b, literary, weighing,
    5, 2, 1, 3, 4). `snapshot_dict` is the research pack's facts
    (snapshot numbers + path facts); `research_pack` carries stance/
    catalyst/missing.
    """
    reason = _gate_completeness(article)
    if reason:
        return (False, reason, "6b")
    reason = _gate_literary(article, snapshot_dict)
    if reason:
        return (False, reason, "1")
    reason = _gate_weighing(article)
    if reason:
        return (False, reason, "1")
    reason = _gate_banner_text(article, snapshot_dict, research_pack)
    if reason:
        return (False, reason, "5")
    reason = _gate_unsupported(article, snapshot_dict, research_pack)
    if reason:
        return (False, reason, "2")
    reason = _gate_repetition(article)
    if reason:
        return (False, reason, "1")
    reason = _gate_progression(article, snapshot_dict)
    if reason:
        return (False, reason, "1")
    reason = _gate_paragraph_jobs(article)
    if reason:
        return (False, reason, "1")
    reason = _gate_missing(article, research_pack)
    if reason:
        return (False, reason, "3")
    reason = _gate_differentiation(article)
    if reason:
        return (False, reason, "4")
    return (True, None, None)
