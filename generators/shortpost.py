# generators/shortpost.py — dedicated short-post generation (3 Dec 2026).
"""Short posts with Zyel's storytelling identity: one compact
observational post (<=280 chars), not a mini-article.

WHY THIS MODULE EXISTS (root cause, 2 Dec 2026 evening)
--------------------------------------------------------
The live short posts (HYPE 374 chars, PYTH 400 chars, both
multi-paragraph analyst voice) came from the OLD JSON short-form
path even though NOTES_ENABLED=true was live in the container.
The Notes switch in generate_post only fires when `mode` is one
of pulse/contrarian/onchain — and `mode` comes from
experiment.current_day_plan(), which returns None whenever the
experiment is inactive. The experiment flag IS the post-window
flag (experiment.py: experiment_active() == window active). When
the window was removed from .env on 2 Dec ~12:05 to open posting
hours, the experiment — and with it the mode, the rotation, and
the Notes routing — silently died, and every pool draft fell
through to the old JSON path. The bypass is a coupling, not a
bug in the Notes switch itself.

This module is the fix at the generation layer: a DEDICATED
short-post path that does not depend on mode or the window to be
reached. generate_post routes here FIRST when SHORTPOST_ENABLED
(default true). The experiment decoupling (EXPERIMENT_ACTIVE env)
restores the rotation separately; this path never waits for it.

RELATION TO THE UNWRITTEN NOTES
--------------------------------
Notes (generators/notes.py) is PRESERVED, not rewritten: its
framework prompt is verbatim/frozen, its module and tests are
untouched, and it stays reachable through generate_note and
through generate_post when SHORTPOST_ENABLED=false. The live
engine is now this module because the owner's 3 Dec brief
supersedes Notes' strictest rule: Notes forbids ALL numbers /
percentages / statistics, while the brief — and the owner's own
HYPE rewrite ("Forty-four million changed hands...") — allows
ONE number when it materially strengthens the narrative. Same
soul (cryptic observation, one metaphor, no prediction), a wider
number rule, plus a dedicated prompt and validator of its own.

SECOND CONTRIBUTING CAUSE (shared system prompt)
-------------------------------------------------
Every generation path, Notes included, shares
REBATE_SYSTEM_CORE: "Write analytically, skeptically... State
direct conclusions". That framing pushes the model toward
analyst voice even when the user prompt asks for observation.
This module therefore uses its OWN system prompt (below) — the
observer identity, the Square rules, data-only — and does not
inherit the analyst framing. The cashtag rule is enforced in
code anyway (insert_ticker + validator), so nothing is lost.

DESIGN (owner brief, 3 Dec 2026)
--------------------------------
- One LLM call, plain-text reply (no JSON contract — the old
  JSON contract is what taught the model the data ->
  interpretation -> disclaimer shape).
- The prompt teaches the A–E transformation as a working method
  (observation -> tension -> device -> write -> strip filler),
  not as five calls.
- Deterministic validation in code (validate_shortpost):
  <=280 chars, one paragraph, ticker first and once, no
  hashtags / section labels / predictions / disclaimers /
  generic filler, at most 2 numbers, every number traced to
  the snapshot. Never silently truncate: fail -> 1 retry ->
  reject.
- Anti-template is enforced across posts by the pool's
  avoid_openers (recent scheduled texts in the prompt) plus
  the similarity guard — NOT by banning the owner's own
  example devices ("another green session", mountain/storm)
  outright, which would forbid his own direction.
"""
from __future__ import annotations

import logging
import re

import llm
from config import SHORTFORM_LONG_FORMAT_MAX_TOKENS
from generators.notes import insert_ticker
from generators.quality_gate import (
    has_editorial_violation,
    is_reasoning_leak,
    is_similar_to_recent,
)
from llm import generate
from processors.draft_scoring import _token_numbers, find_unmatched_numbers
from prompts.styles import insufficient_insight
from storage.post_history import record_post as add_to_recent

logger = logging.getLogger(__name__)
audit_logger = logging.getLogger("post_audit")

SHORTPOST_MAX_CHARS = 280
# Body budget: the ticker prefix ("$SYMBOL: ", up to ~12 chars)
# is added by code after generation, so the model keeps its reply
# under 265 characters and the finished post stays within 280.
SHORTPOST_BODY_MAX_CHARS = 265
# At most this many number tokens in a post. The owner's
# rewrites use 0-1; 2 allows one number carrying the story plus
# one supporting figure. More than that is data repetition.
SHORTPOST_MAX_NUMBERS = 2

# System prompt for this path ONLY (see module docstring: the
# shared REBATE_SYSTEM_CORE frames the writer as an analyst).
SHORTPOST_SYSTEM_PROMPT = (
    "You are Zyel, an observer documenting unusual behavior in "
    "the crypto market. You write short observations, not market "
    "reports. Never give buy or sell advice, never make profit "
    "claims, never promote anything, never present a post as "
    "financial advice. Use only the DATA given. Never invent "
    "metrics, levels, catalysts, or sentiment."
)

# Explicit price predictions / directional recommendations.
# Past-tense description ("another green session") is NOT banned
# — the brief forbids predictions, not describing what happened.
# Word-boundary matching, case-insensitive.
PREDICTION_PHRASES = (
    "will rise", "will fall", "will go up", "will go down",
    "will climb", "will drop", "will rally", "will crash",
    "will surge", "will plunge", "will soar", "will pump",
    "will dump", "will break out", "will break down",
    "going to rise", "going to fall", "going to climb",
    "going to drop", "going to rally", "going to crash",
    "set to rise", "set to fall", "set to climb", "set to drop",
    "poised to rise", "poised to fall",
    "likely to rise", "likely to fall",
    "expect it to rise", "expect it to fall",
    "expect to rise", "expect to fall",
    "headed for new highs", "headed for new lows",
    "on track to rise", "on track to fall",
    "buy now", "buy the dip", "buy this", "time to buy",
    "sell now", "sell the", "time to sell", "load up",
    "accumulate now", "bullish", "bearish",
)

# Generic disclaimers (the post must not apologize for itself).
DISCLAIMER_PHRASES = (
    "not financial advice", "not investment advice",
    "do your own research", "dyor", "nfa",
    "this is not advice", "not a recommendation",
)

# Generic filler endings / openers (owner's anti-template list,
# minus the two devices his own examples use once: "another
# green session" and mountain/storm imagery are repetition
# problems, handled by avoid_openers + the similarity guard,
# not by a flat ban — banning them would forbid his direction).
GENERIC_FILLER_PHRASES = (
    "time will tell", "only time will tell",
    "the market is watching", "the market will decide",
    "the story isn't over", "the story is not over",
    "follow-through matters", "follow through matters",
    "stay tuned", "watch this space",
    "in conclusion", "to sum up",
)

# Section labels from the article world. A short post has no
# sections; these words (whole-word match) mean the model fell
# back to report structure.
SECTION_LABELS = ("thesis", "conclusion", "analysis", "verdict")

# Time-window expressions are not statistics ("24-hour range",
# "7-day average") and are stripped before number extraction,
# so they neither count toward the number cap nor need a
# snapshot match.
_TIME_WINDOW_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*-?\s*(?:h|hr|hrs|hour|hours|day|days|d|"
    r"w|week|weeks|mo|month|months|y|yr|yrs|year|years)\b",
    re.IGNORECASE)

# A number token: optional $, digits with commas/decimals,
# optional unit (%, x, K/M/B, million/billion/thousand).
_NUMBER_RE = re.compile(
    r"\$?\d[\d,]*\.?\d*\s*(?:%|x|M|B|K|million|billion|thousand)?",
    re.IGNORECASE)
_UNIT_RE = re.compile(r"[\$%x]|[KMB]\b|million|billion|thousand",
                      re.IGNORECASE)


def _prompt_facts(token, snapshot_dict) -> list:
    """Compact research-pack facts for the prompt. Only figures
    the validator can trace are listed as citable numbers; the
    range position/width describe SHAPE (near the low, wide
    range), and the prompt says so — a %-citation of the range
    width would fail validation, so the model is steered away
    from citing it."""
    d = snapshot_dict or {}
    token = token or {}
    facts = []

    def _add(label, value):
        if value is not None:
            facts.append(f"- {label}: {value}")

    _add("price", d.get("price", token.get("price")))
    _add("24h change", d.get("change_24h",
                             token.get("price_change_percent")))
    _add("24h volume", d.get("volume_24h", token.get("volume_24h")))
    _add("volume ratio (vs 7d avg)", d.get("volume_ratio",
                                           token.get("volume_ratio_7d")))
    _add("7d avg volume", d.get("volume_7d_avg",
                                token.get("volume_7d_avg")))
    _add("24h high", d.get("high", token.get("high_24h")))
    _add("24h low", d.get("low", token.get("low_24h")))
    _add("BTC 24h change", d.get("btc_change",
                                 token.get("btc_change_24h")))
    _add("BTC-relative (points)", d.get("btc_relative"))
    rp = d.get("range_position", token.get("range_position"))
    if rp is not None:
        facts.append(f"- range position: {rp} (0 = session low, "
                     f"1 = session high; shape, not an amount)")
    rw = d.get("range_width_pct")
    if rw is not None:
        facts.append(f"- range width: {rw} percent of the price "
                     f"(shape, not an amount to cite)")
    catalyst = token.get("news_catalyst")
    if catalyst:
        facts.append(f"- catalyst (24h headline): {catalyst}")
    return facts


def build_shortpost_prompt(token, snapshot_dict, avoid_openers=None,
                           category=None) -> str:
    """The dedicated short-post prompt: identity + the A–E
    working method + hard rules + narrative devices + data.
    One call only. The owner's two example rewrites are NOT
    included — they establish direction, never templates; putting
    them in the prompt would invite the model to copy their
    wording and metaphors."""
    symbol = (token or {}).get("symbol", "?")
    facts = "\n".join(_prompt_facts(token, snapshot_dict))
    cat = f" (category: {category})" if category else ""
    prompt = (
        "Write one short market observation as Zyel — an observer "
        "documenting unusual behavior, not an analyst explaining "
        "it. Observational, not instructional. Subtle, not "
        "dramatic. Story-driven, not report-driven. Cryptic when "
        "appropriate, but still understandable. Intelligent "
        "without trying to sound intelligent.\n\n"
        "Work in this order, in your head, before writing:\n"
        "A. Find the central observation — what is actually "
        "unusual, contradictory, repetitive, or noteworthy in "
        "this data?\n"
        "B. Find the narrative tension — what makes it "
        "interesting beyond its numerical value?\n"
        "C. Pick ONE narrative device: a familiar pattern "
        "repeating; activity without visible progress; strength "
        "that has not yet proven itself; a crowded room suddenly "
        "going quiet; a signal that looks meaningful but stays "
        "inconclusive; a character or system behaving "
        "differently from expectations.\n"
        "D. Write the observation as one compact standalone "
        "piece.\n"
        "E. Delete every sentence that merely explains what the "
        "reader can already infer. Do not compress an article "
        "sentence by sentence — rebuild the observation as a "
        "story.\n\n"
        "HARD RULES (the post is rejected if any fails):\n"
        "- At most 280 characters including the ticker; keep your "
        "reply under 265 characters, one paragraph only, no "
        "headings, labels, explanations, or commentary.\n"
        "- A number only when it materially strengthens the "
        "narrative — at most 2 numbers in the whole post, and "
        "only figures from the DATA below. Never restate the "
        "whole dataset.\n"
        "- Never invent market events, motives, participants, or "
        "causal explanations. Never predict a direction or give "
        "a recommendation. Never write a generic disclaimer.\n"
        "- Never use the token's name or symbol anywhere in your "
        "reply — start with the observation itself, and say 'it' "
        "if you need to refer to the token; the ticker is added "
        "in front by the publisher. (If you open with the "
        "token's name, the publisher strips it and the sentence "
        "breaks — the 3 Dec re-test caught '$ETH: and BTC are "
        "both lower...' from exactly that.)\n"
        "- The range position and range width describe shape "
        "('near the low', 'a wide range'), not amounts — do not "
        "cite them as figures.\n"
        "- Do not open or close like a market report ('The token "
        "is at $X on $Y volume...', 'follow-through would change "
        "that read', 'time will tell', 'the market is watching').\n"
        "- Do not use the same opening or closing structure as "
        "your recent posts, and do not lean on mountain, storm, "
        "battlefield, or chess imagery in every post — vary the "
        "device.\n\n"
        f"DATA — verified current market conditions for "
        f"${symbol}{cat}:\n{facts}\n\n"
        "Do not include the ticker in your reply; it is added in "
        "front by the publisher. Keep your reply under "
        f"{SHORTPOST_BODY_MAX_CHARS} characters so the finished "
        f"post stays within {SHORTPOST_MAX_CHARS} characters "
        "including the ticker.\n\n"
        "Output only the finished post."
    )
    if avoid_openers:
        prompt += (
            "\n\nDo not open like any of these recent posts:\n"
            + "\n".join(f"- {opener}" for opener in avoid_openers))
    return prompt


# ----------------------------------------------------------------
# Deterministic validation.
# ----------------------------------------------------------------

def _numbers_from_snapshot(token, snapshot, snapshot_dict):
    """The matchable figures: the validator's keyed numbers
    (unit-carrying citations) plus the bare-citable values
    (range position/width, session prices, price 24h ago)."""
    numbers = _token_numbers(token or {}, snapshot)
    d = snapshot_dict or {}
    token = token or {}

    def _f(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    for key in ("range_position", "range_width_pct", "price_24h_ago",
                "session_high", "session_low"):
        value = _f(d.get(key, token.get(key)))
        if value is not None:
            numbers.setdefault(key, value)
    return numbers


def _bare_number_values(match_text: str) -> list:
    """Bare digit-groups (no unit) in the body, after time-window
    expressions are stripped. The leading ticker prefix is
    removed by the caller."""
    stripped = _TIME_WINDOW_RE.sub(" ", match_text)
    out = []
    for m in _NUMBER_RE.finditer(stripped):
        text = m.group(0).strip()
        if not text or not re.search(r"\d", text):
            continue
        if _UNIT_RE.search(text):
            continue
        cleaned = text.replace(",", "")
        try:
            out.append(float(cleaned))
        except ValueError:
            continue
    return out


def _bare_matches(value: float, matchable: dict) -> bool:
    """A bare number matches when it (or it scaled by 1e3/1e6/1e9
    — '44.7 million' vs a 44.7M volume) is within 1% of any
    snapshot figure. Spelled-out numbers ('forty-four') carry
    no digits and are not checked here — a documented limit;
    factual integrity for those is verified in the test run."""
    actuals = [v for v in matchable.values()
               if isinstance(v, (int, float))]
    for scaled in (value, value * 1e3, value * 1e6, value * 1e9):
        for actual in actuals:
            if abs(scaled - actual) <= 0.01 * max(abs(actual), 1e-9):
                return True
    return False


def validate_shortpost(post, symbol, token=None, snapshot=None,
                       snapshot_dict=None):
    """Validate a finished short post (ticker already inserted).
    Returns (True, cleaned_text) or (False, reason). Every check
    is deterministic in code — length, structure, phrases, and
    numbers are never left to the model. The checks run in the
    same order as validate_note where they overlap (length,
    ticker, structure, phrases, numbers, leak/violation)."""
    if not post or not post.strip():
        return False, "empty"
    if "\n" in post:
        return False, "multi_paragraph"
    text = re.sub(r"\s+", " ", post).strip()
    if len(text) > SHORTPOST_MAX_CHARS:
        return False, f"too_long_{len(text)}_chars"
    if not text.startswith(f"${symbol}:") \
            and not text.startswith(f"${symbol} "):
        return False, "ticker_not_first"
    if text.upper().count(f"${symbol.upper()}") != 1:
        return False, "ticker_count"
    if "#" in text:
        return False, "has_hashtag"
    body = re.sub(rf"^\${re.escape(symbol)}[: ]\s*", "", text,
                  count=1, flags=re.IGNORECASE)
    # A body starting with "and " means the model opened with
    # the token's name as the sentence subject ("ETH and BTC
    # are both lower...") and insert_ticker stripped it, leaving
    # a broken fragment (3 Dec re-test: ETH). Reject so the
    # retry rewrites the opening instead of publishing it.
    if body.lower().startswith("and "):
        return False, "leading_conjunction"
    lowered = text.lower()
    for label in SECTION_LABELS:
        if re.search(rf"\b{re.escape(label)}\b", lowered):
            return False, f"section_label:{label}"
    for phrase in PREDICTION_PHRASES:
        if phrase in lowered:
            return False, f"prediction:{phrase}"
    for phrase in DISCLAIMER_PHRASES:
        if phrase in lowered:
            return False, f"disclaimer:{phrase}"
    for phrase in GENERIC_FILLER_PHRASES:
        if phrase in lowered:
            return False, f"generic_filler:{phrase}"
    # Numbers: at most SHORTPOST_MAX_NUMBERS tokens; every one
    # traced to the snapshot. Unit-carrying numbers go through
    # the battle-tested class matcher; bare digits get the
    # scaled tolerance match (range_position included).
    numbers = _numbers_from_snapshot(token, snapshot, snapshot_dict)
    body_no_time = _TIME_WINDOW_RE.sub(" ", body)
    tokens = [m.group(0).strip() for m in _NUMBER_RE.finditer(body_no_time)
              if re.search(r"\d", m.group(0))]
    if len(tokens) > SHORTPOST_MAX_NUMBERS:
        return False, f"too_many_numbers:{len(tokens)}"
    unmatched = find_unmatched_numbers(text, numbers)
    if unmatched:
        return False, f"number_not_in_snapshot:{unmatched}"
    for value in _bare_number_values(body):
        if not _bare_matches(value, numbers):
            return False, f"number_not_in_snapshot:{value}"
    if is_reasoning_leak(text):
        return False, "reasoning_leak"
    violation = has_editorial_violation(text)
    if violation:
        return False, f"editorial_violation:{violation}"
    return True, text


def _shortpost_fact_summary(token, snapshot_dict) -> str:
    """A short code-derived data summary for the returned dict's
    'fact' field (labels, never posted)."""
    d = snapshot_dict or {}
    token = token or {}
    parts = []
    chg = d.get("change_24h", token.get("price_change_percent"))
    if chg is not None:
        parts.append(f"change {chg}%")
    vol = d.get("volume_ratio", token.get("volume_ratio_7d"))
    if vol is not None:
        parts.append(f"volume {vol}x avg")
    rp = d.get("range_position", token.get("range_position"))
    if rp is not None:
        parts.append(f"range position {rp}")
    return "; ".join(parts) or "no snapshot numbers"


# ----------------------------------------------------------------
# Generation (the full production path for one short post).
# ----------------------------------------------------------------

def generate_shortpost(token, category, scores, snapshot=None,
                       snapshot_dict=None, avoid_openers=None):
    """Generate one short post through the full production path.

    Returns {"event", "fact", "interpretation", "angle", "post"}
    or None — the same dict shape generate_post returns, so
    prepare_draft unwraps it unchanged. "angle" is "shortpost"
    so the CSV angle column identifies the new engine (vs
    "notes:..." and the old reaction/angle names). One
    validation retry, then the draft is skipped — never silently
    truncated. The path writes nothing except add_to_recent (the
    same recent-posts list the similarity guard reads); no
    angle/metaphor/lead store is touched.
    """
    symbol = token.get("symbol", "?")
    skip_reason = insufficient_insight(token, scores)
    if skip_reason:
        print(f"  ⏭️ Skipping ${symbol}: {skip_reason}")
        audit_logger.info(f"SKIPPED_SHORTPOST|{symbol}|{category}|"
                          f"{skip_reason}")
        return None
    prompt = build_shortpost_prompt(token, snapshot_dict,
                                    avoid_openers=avoid_openers,
                                    category=category)
    failure_note = None
    post = None
    for attempt in (1, 2):
        current_prompt = prompt
        if failure_note is not None:
            current_prompt = (
                prompt + "\n\nYour previous reply failed validation: "
                f"{failure_note}. Fix ONLY that and reply with the "
                "finished post only.")
        content = generate(current_prompt,
                           system_prompt=SHORTPOST_SYSTEM_PROMPT,
                           category=category, output_format="json",
                           max_tokens=SHORTFORM_LONG_FORMAT_MAX_TOKENS)
        if not content or not isinstance(content, str):
            audit_logger.warning(f"GENERATE_FAILED_SHORTPOST|{symbol}|"
                                 f"{category}|no_content")
            return None
        candidate = insert_ticker(content, symbol)
        ok, result = validate_shortpost(candidate, symbol, token,
                                        snapshot, snapshot_dict)
        if ok:
            post = result
            break
        failure_note = result
        audit_logger.info(f"VALIDATION_FAILED_SHORTPOST|{symbol}|"
                          f"{category}|reason={failure_note}|"
                          f"attempt={attempt}")
    if post is None:
        audit_logger.info(f"GENERATE_FAILED_SHORTPOST|{symbol}|"
                          f"{category}|reason={failure_note}")
        return None
    if is_similar_to_recent(post):
        print("  🔄 Short post too similar to recent, skipping...")
        audit_logger.info(f"REJECTED_SHORTPOST|{symbol}|{category}|"
                          "too_similar")
        return None
    add_to_recent(post)
    meta = llm.last_call_meta or {}
    audit_logger.info(
        f"GENERATED_SHORTPOST|{symbol}|{category}|{len(post)}_chars"
        f"|model={meta.get('model') or ''}"
        f"|provider={meta.get('provider') or ''}")
    return {"event": _shortpost_fact_summary(token, snapshot_dict),
            "fact": _shortpost_fact_summary(token, snapshot_dict),
            "interpretation": "shortpost",
            "angle": "shortpost",
            "post": post}
