# generators/post_generator.py
import json
from typing import Dict, Any, Optional
import llm
from llm import generate
from prompts.fewshot import load_fewshot_examples
from prompts.rebate import REBATE_SYSTEM_CORE
from prompts.styles import (
    STYLE_GUIDANCE,
    VOICE_CALIBRATION,
    derive_stance,
    generate_data_anchor,
    insufficient_insight,
    next_opening_angle,
    record_angle_used,
    select_editorial_style,
    select_post_format_with_reason,
    verb_for_change,
)
from config import (LONGFORM_MAX_TOKENS, LONGFORM_REPAIR_MAX_TOKENS,
                    LONGFORM_TARGET_WORDS, NOTES_ENABLED, PROMPT_VERSION,
                    SHORTFORM_LONG_FORMAT_MAX_TOKENS)
from generators.json_validate import (ARTICLE_FIELDS, parse_json_reply,
                                      validate_article_json,
                                      validate_draft_json)
# Lead gate (Chronicles, Worker A owns generators/article_leads):
# the import is defensive so this module stays importable until
# Worker A's module lands on the branch; while it is absent the
# lead check is skipped (audit-logged in generate_longform) and
# the whole-article similarity check still applies. Tests patch
# these names directly. The store loader is imported the same way:
# lead_is_unique returns a reason code, not the leads themselves,
# so the retry avoid-list reads the stored leads from the store
# (see _stored_lead_openers).
try:
    from generators.article_leads import lead_is_unique, record_article_lead
except ImportError:  # Worker A has not landed the module yet
    lead_is_unique = None
    record_article_lead = None
try:
    from generators.article_leads import (
        DEFAULT_LEADS_PATH as _LEADS_PATH,
        _load_leads as _load_stored_leads)
except ImportError:  # same module as above; kept separate so a
    # partial import can never clear the two names above.
    _LEADS_PATH = None
    _load_stored_leads = None
from generators.chronicles_identity import (
    NAME as CHRONICLES_NAME, TAGLINE as CHRONICLES_TAGLINE)
from generators.record_footer import (
    format_record_line as _format_record_line)
from generators.quality_gate import validate_post, validate_longform, is_similar_to_recent, clean_redundant_symbol_references, proofread_post, validate_mode_post
# Chronicles v2 (Worker B): the arc is chosen by the data in code
# (generators/story_arcs) and the prompt receives only the 2-3
# metaphors fitting that arc (generators/metaphor_registry) — never
# the full list, never the four v1-overused phrases.
from generators.metaphor_registry import (
    allowed_metaphors as _allowed_metaphors,
    record_metaphor_use as _record_metaphor_use,
)
from generators.notes import generate_note
from generators.story_arcs import (
    classify_arc as _classify_arc,
    frame_for_arc as _frame_for_arc,
)
from processors.draft_scoring import _token_numbers, find_unmatched_numbers
from storage.post_history import record_post as add_to_recent
import logging_config
import logging

logger = logging_config.get_logger("post_generator")

# Last successful generation, for the per-post CSV log (the
# orchestrator reads it at schedule time): the drawn angle plus the
# provider/model that actually answered (from llm.last_call_meta).
# generate_longform resets the angle to None on success. Single
# processor worker, so no race; a concurrent caller would overwrite
# it (same known limitation as llm.last_call_meta).
LAST_DRAFT_META: dict = {}

# Setup audit logger
audit_logger = logging.getLogger('post_audit')
if not audit_logger.handlers:
    audit_handler = logging.FileHandler('logs/post_audit.log')
    audit_handler.setFormatter(logging.Formatter('%(asctime)s|%(message)s', datefmt='%Y-%m-%d %H:%M:%S'))
    audit_logger.addHandler(audit_handler)


def _fmt_price(price: float) -> str:
    """Format harga dengan presisi yang sama seperti data anchor."""
    if price < 0.001:
        return f"${price:.7f}"
    if price < 1:
        return f"${price:.4f}"
    return f"${price:.2f}"


def news_price_context(token: Dict[str, Any]) -> str:
    """Perbandingan harga/volume saat berita ditempel vs sekarang.

    Kedua angka berasal dari ticker 24h Binance: harga/volume saat
    collector menempel katalis vs saat post di-generate. Volume 24h
    adalah angka rolling, jadi yang dibandingkan adalah "volume 24h
    saat itu vs sekarang" — bukan volume pada menit berita keluar.
    Kembalikan "" kalau tidak ada snapshot (token tanpa katalis, atau
    snapshot 0) supaya prompt tidak mengandung angka karangan.
    """
    if not token.get("news_catalyst"):
        return ""
    price_then = token.get("price_at_news", 0) or 0
    price_now = token.get("price", 0) or 0
    if not price_then or not price_now:
        return ""
    chg = (price_now - price_then) / price_then * 100
    parts = [f"price at news time {_fmt_price(price_then)}, "
             f"now {_fmt_price(price_now)} ({chg:+.1f}%)"]
    vol_then = token.get("volume_at_news", 0) or 0
    vol_now = token.get("volume_24h", 0) or 0
    if vol_then and vol_now:
        vol_chg = (vol_now - vol_then) / vol_then * 100
        parts.append(f"24h volume at news time ${vol_then / 1_000_000:.1f}M, "
                     f"now ${vol_now / 1_000_000:.1f}M ({vol_chg:+.1f}%)")
    return "news price context: " + "; ".join(parts)


def _data_section(token: Dict[str, Any]) -> str:
    """The data anchor + range/news context shared by short and
    long-form prompts. Same numbers, same wording — one source of
    truth so the two formats can never disagree about the data."""
    symbol = token["symbol"]
    price = token.get("price", 0)
    chg = token.get("price_change_percent", 0)
    volume_raw = token.get("volume_24h", 0)
    range_pos = token.get("range_position", 0.5)
    data_anchor = generate_data_anchor(symbol, price, chg, volume_raw)
    news = token.get("news_catalyst", "")
    news_context = f"\nrelevant news: {news}" if news else ""
    price_context = news_price_context(token)
    price_context_line = f"\n{price_context}" if price_context else ""

    if range_pos >= 0.85:
        range_context = f"${symbol} trading near 24h high."
    elif range_pos <= 0.15:
        range_context = f"${symbol} trading near 24h low."
    else:
        range_context = ""

    # Snapshot context (image posts only): prepare_post enriches the
    # token copy with these fields, so the prompt carries the same
    # derived numbers the card shows. Short/long-form tokens never
    # carry volume_ratio_7d, so their prompts are byte-identical.
    snapshot_context = ""
    ratio = token.get("volume_ratio_7d")
    if ratio is not None:
        try:
            snapshot_context += f"\nvolume vs 7-day average: {float(ratio):.1f}x"
        except (TypeError, ValueError):
            pass
        btc = token.get("btc_change_24h")
        if btc is not None:
            try:
                snapshot_context += (
                    f"\nBTC 24h change: {float(btc):+.1f}% "
                    f"(this token {float(chg) - float(btc):+.1f} pts vs BTC)")
            except (TypeError, ValueError):
                pass

    data_section = data_anchor
    if range_context:
        data_section += f"\n{range_context}"
    if news_context:
        data_section += news_context
    if price_context_line:
        data_section += price_context_line
    if snapshot_context:
        data_section += snapshot_context
    return data_section


# ------------------------------------------------------------------
# Experiment modes (worker C, audit §G): one instruction block per
# short-form mode, in exactly one place. `mode` is one of pulse /
# contrarian / onchain (deep-signal goes through generate_longform,
# not here). A mode post always ends with one SPECIFIC discussion
# question (audit §G.5: a number, a choice, or a falsifiable claim
# in it) — the gate enforces presence only; the prompt teaches the
# specificity.
# ------------------------------------------------------------------
MODE_INSTRUCTIONS = {
    "pulse": (
        "MODE: Market Pulse — one move, one reason it matters, one question.\n"
        "Headline: line 1 is {symbol} + the fact (price + change + volume, exact); "
        "line 2 is the hook. The headline block is at most 2 lines, "
        "each line at most 90 characters. Then the one-sentence read, "
        "then the question. No background paragraph, no disclaimer paragraph."),
    "contrarian": (
        "MODE: Contrarian View — take a position the consensus would argue with, and show the evidence.\n"
        "State what everyone believes in one sentence, fairly stated; give 2-3 checkable facts "
        "from the SNAPSHOT; state the author's stance; and state what would prove the author wrong.\n"
        "NUMBERS RULE (contrarian): every number in the post must be copied verbatim from the "
        "SNAPSHOT — never compute a new one. Never subtract the token's change from the BTC "
        "change to state a gap, never restate the volume ratio as a percent (the ratio stays as "
        "a multiple, never a %), never state the 7-day average volume as a $ figure (only the "
        "ratio is citable), and never invent a threshold level or price. State what would prove "
        "the author wrong in words only, with no numbers at all — e.g. \"the read is wrong if "
        "volume returns to its weekly average\" or \"unless the gap widens on stronger volume\". "
        "The closing question may carry a number only if it is copied verbatim from the "
        "SNAPSHOT; otherwise ask a choice or a falsifiable claim with no number in it."),
    "onchain": (
        "MODE: On-chain Watch — numbers first, narrative second.\n"
        "Lead with one metric + its source + timeframe, say what changed vs the previous reading, "
        "what it means in one paragraph, and what to watch next (one specific level or event)."),
}
MODE_QUESTION_LINE = (
    "End the post with ONE specific discussion question — a question with a number, a choice, "
    "or a falsifiable claim in it (audit §G.5). The question must be the last sentence of the post.")


def build_prompt(token: Dict[str, Any], category: str, scores: Dict[str, float] | None = None,
                 opening_angle: "tuple[str, str] | None" = None,
                 closing_question: bool = False,
                 reaction: "tuple[str, str] | None" = None,
                 memory: "str | None" = None,
                 snapshot_dict: "dict | None" = None,
                 avoid_openers: "list[str] | None" = None,
                 mode: "str | None" = None) -> str:
    """Build the user prompt for one post.

    Editorial v2: the style is selected from the token's own data
    (see prompts.styles.select_editorial_style) and the prompt carries
    the style guidance plus the voice calibration. Nothing is forced
    verbatim — no hook first line, no angle paragraph, no closing line.
    The old build_prompt forced all three, which is exactly the
    identical-structure template Editorial v2 removes.

    The opening angle is the one exception to "nothing forced": it is
    an instruction (never verbatim text) drawn from a rotating deck,
    so consecutive posts open differently instead of converging on
    the model's default price-move opener. Callers may pass an
    explicit (name, instruction) pair; otherwise one is drawn here.

    On the JIT path the angle is replaced by a REACTION (see
    prompts/reactions.py): the same instruction-block mechanism, but
    the opener is a human reaction to the data shape, and first
    person is allowed in the opening line only. When a reaction is
    passed, no angle is drawn and the person rule is relaxed for the
    opener line alone; the rest of the prompt is identical.

    closing_question=True is the second, deliberate exception —
    image posts only: the post must end with a closing question,
    which the card then repeats verbatim (see extract_closing_
    question). Text posts keep the no-forced-question rule.

    memory is a pre-formatted MEMORY block (see
    storage/memory_store.format_memory_block) describing the last
    post about this token, or None. It is appended to the DATA
    section so reactions may draw on it; it is never required.

    Step 1 (JSON output): the prompt carries the snapshot as JSON
    (cite ONLY numbers from it), the 5 most recent scheduled openers
    as an avoid-list, a 2-good/1-bad few-shot subset for the drawn
    reaction (pooled across reactions on the flag-off path), and the
    JSON instruction. The system prompt (REBATE_SYSTEM_CORE) stays
    format-agnostic — the JSON contract lives here, in the user
    prompt, so Luna never sees conflicting format demands.
    """
    symbol = token["symbol"]
    if mode is not None and mode not in MODE_INSTRUCTIONS:
        raise ValueError(f"unknown mode: {mode!r}")
    mode_block = ""
    if mode is not None:
        mode_block = (
            "\n" + MODE_INSTRUCTIONS[mode].format(symbol=f"${symbol}")
            + "\n" + MODE_QUESTION_LINE)
    data_section = _data_section(token)
    if memory:
        data_section += f"\nMEMORY: {memory}"

    style = select_editorial_style(token, scores)
    reaction_name = reaction[0] if reaction is not None else None
    if reaction is not None:
        _, reaction_text = reaction
        opening_block = (
            f"OPENING REACTION: {reaction_text}\n"
            "The first line decides whether the reader stops scrolling. Follow the\n"
            "reaction above — react to the data the way a person following this\n"
            "token would, do NOT open with a plain price-move sentence. The post\n"
            f"MUST begin with ${symbol} as the very first characters: put the\n"
            "reaction voice AFTER the cashtag in the same first line, never\n"
            "before it. Do NOT open with any reaction word or phrase before the\n"
            "cashtag — no leading I, Wait, Hmm, Hold on, So, Now, Again,\n"
            "Surprise, or any other word before the cashtag. Shape:\n"
            f"\"${symbol} did it again, third fade this week...\" — cashtag\n"
            "first, reaction second."
        )
        person_rule = ("- First person (\"I\") is allowed ONLY AFTER the cashtag in the "
                       "opening line, never as the first word. No \"we\", no "
                       "\"you\" anywhere; the rest of the post stays third-person.")
        drawn_angle = reaction_name
    else:
        angle_name, angle_text = opening_angle or next_opening_angle()
        opening_block = (
            f"OPENING ANGLE: {angle_text}\n"
            "The first line decides whether the reader stops scrolling. Follow the\n"
            "angle above — do NOT open with a plain price-move sentence. The first\n"
            f"line still carries ${symbol} exactly once: weave the cashtag into the\n"
            "angle, do not bolt a price sentence in front of it."
        )
        person_rule = "- No first or second person: no \"i\", \"we\", \"you\"."
        drawn_angle = angle_name
    if closing_question or mode is not None:
        # Mode posts always end with the specific closing question
        # (MODE_QUESTION_LINE above); image posts keep the old rule.
        ending_rule = ("- End the post with a closing question: the question "
                       "the observation raises. It must be the last sentence "
                       "of the post.")
    else:
        ending_rule = ("- End where the observation ends. No forced closing line, "
                       "no forced question, no \"watching from here\" style sign-off.")

    # SNAPSHOT JSON: the numbers the post may cite, and only those.
    # A missing field means that comparison is unavailable — the
    # prompt says so plainly instead of letting the model invent it.
    snapshot_block = ""
    if snapshot_dict:
        snapshot_block = (
            "\nSNAPSHOT (JSON — cite ONLY numbers from here):\n"
            f"{json.dumps(snapshot_dict, sort_keys=True)}")
        missing = []
        if "btc_change" not in snapshot_dict:
            missing.append("BTC 24h change is unavailable — do not mention "
                           "any BTC comparison.")
        if "volume_ratio" not in snapshot_dict:
            missing.append("Volume vs 7-day average is unavailable — do not "
                           "mention it.")
        if "range_position" not in snapshot_dict:
            missing.append("Position in the 24h range is unavailable — do "
                           "not mention it.")
        if missing:
            snapshot_block += "\n" + " ".join(missing)

    # AVOID-LIST: first lines of the most recent scheduled posts.
    avoid_block = ""
    if avoid_openers:
        lines = []
        for text in avoid_openers[:5]:
            first = (text or "").split("\n")[0].strip()
            if first:
                lines.append(f"- {first}")
        if lines:
            avoid_block = (
                "\nAVOID THESE OPENERS — the last scheduled posts opened "
                "this way; do not repeat their first lines:\n"
                + "\n".join(lines))

    # FEW-SHOT: 2 good + 1 bad for the drawn reaction (pooled across
    # reactions on the flag-off path, where there is no reaction).
    fewshot_block = ""
    examples = load_fewshot_examples(reaction_name)
    good = [post for kind, post in examples if kind == "good"]
    bad = [post for kind, post in examples if kind == "bad"]
    if good or bad:
        parts = ["\nEXAMPLES — follow the good ones' voice and shape, "
                 "never copy their wording:"]
        if good:
            parts.append("GOOD EXAMPLES:")
            parts += [f"{i}. {post}" for i, post in enumerate(good, 1)]
        if bad:
            parts.append("BAD EXAMPLES — do not do this:")
            parts += [f"{i}. {post}" for i, post in enumerate(bad, 1)]
        fewshot_block = "\n".join(parts)

    json_instruction = (
        "Reply with a single JSON object and nothing else:\n"
        '{"event": "<what happened, one sentence>", '
        '"fact": "<the key number(s) from the SNAPSHOT>", '
        '"interpretation": "<why it may matter, one or two sentences>", '
        f'"angle": "{drawn_angle}", '
        '"post": "<the post>"}'
        f"\nRules for the JSON: \"angle\" MUST be exactly \"{drawn_angle}\". "
        f"\"post\" is 40-90 words, MUST begin with ${symbol} as the very "
        "first characters, exactly one cashtag in the first line; afterwards "
        "refer to \"the token\". Cite ONLY numbers from the SNAPSHOT above "
        "(MEMORY is context, not citable numbers). Do not wrap the post in "
        "tags, no markdown fences, no prose outside the JSON object.")

    prompt = f"""You are writing a short market observation post for Binance Square.

GOAL: Make the reader curious enough to check ${symbol}'s chart.

{opening_block}{mode_block}

DATA:
{data_section}{snapshot_block}{avoid_block}{fewshot_block}

EDITORIAL STYLE: {style}
{STYLE_GUIDANCE[style]}

{VOICE_CALIBRATION}

RULES:
- Lowercase everything except ${symbol} and other $TOKENS
- Use only the DATA above. Never invent numbers, technical levels,
  catalysts, or market sentiment.
- An interpretation is a view with reasons, not a trade instruction:
  never tell readers to buy, sell, hold, enter, or exit, and never
  present the post as financial advice.
- Observable facts first, interpretation second.
- Explain why the behavior may matter.
- Compare the move to normal market behavior when relevant.
- Short by default (40-90 words). Longer only when the observation
  needs the room; never pad to fill space.
- Separate paragraphs with ONE blank line. Never write large text blocks.
- Paragraph count and lengths must vary; do not fall into a fixed shape.
{ending_rule}
- Do not mention related tokens unless directly relevant to the data.
- $SYMBOL and all token tickers MUST be uppercase: $XRP not $xrp, $BTC not $btc
- Volume format: use capital M, $106.0M not $106.0m
- Refer to the token as ${symbol} (with $ prefix, uppercase) exactly ONCE, in the first line. In every later sentence use "the token" — never repeat the cashtag.
{person_rule}

{json_instruction}"""
    return prompt


# ------------------------------------------------------------------
# Article redesign (spec §4.1): the research pack is the single
# source of truth for a long-form article — code-built, no LLM.
# ------------------------------------------------------------------

# Gaps that are NEVER collected by any existing collector, so LIMITS
# must name them specifically instead of papering them over (§4.1).
_MISSING_UNAVAILABLE = (
    ">24h price history",
    "market cap at move time",
    "funding rates and open interest",
    "holder flows",
    "order-book depth",
    "sub-hourly timing",
    "catalyst source beyond RSS text",
)


def build_research_pack(token: Dict[str, Any], snapshot, category: str,
                        justification, memory: "str | None" = None) -> dict:
    """Build the research pack for one long-form article (spec §4.1).

    `snapshot` is a CardSnapshot or None (klines failed — the article
    still generates from the token dict, and the pack marks the
    snapshot fields missing). Keys: facts / stance / angle /
    catalyst / memory / missing. `facts` is the snapshot dict (or
    the token dict when snapshot is None) PLUS code-derived path
    facts from the closes; `stance` is the code-derived stance;
    `angle` is the select_post_format justification that triggered
    long-form; `missing` is the two-group split (fillable-but-absent
    vs genuinely-unavailable).
    """
    # Local import: schedulers/ must never be imported at module
    # load by generators/ (orchestrator imports both ways round).
    from schedulers.snapshot import snapshot_dict_for_prompt

    facts = snapshot_dict_for_prompt(token, snapshot)
    if snapshot is not None:
        try:
            facts.update(snapshot.path_facts())
        except Exception:
            pass

    chg = token.get("price_change_percent", 0) or 0
    stance = derive_stance(chg, category)
    if justification is None:
        _, justification = select_post_format_with_reason(token, category)

    catalyst = None
    news = token.get("news_catalyst")
    if news:
        catalyst = {"text": news}
        if token.get("price_at_news"):
            catalyst["price_at_news"] = token.get("price_at_news")
        if token.get("volume_at_news"):
            catalyst["volume_at_news"] = token.get("volume_at_news")

    fillable = []
    if "volume_ratio" not in facts:
        fillable.append("volume vs 7-day average")
    if "btc_change" not in facts:
        fillable.append("BTC 24h change")
    if "range_position" not in facts:
        fillable.append("position in the 24h range")
    if catalyst is None:
        fillable.append("news catalyst")

    return {
        "facts": facts,
        "stance": stance,
        "angle": justification,
        "catalyst": catalyst,
        "memory": memory,
        "missing": {
            "fillable": fillable,
            "unavailable": list(_MISSING_UNAVAILABLE),
        },
    }


_ARTICLE_PART_KEYS = ("opening", "development", "hidden_context",
                      "conflict", "unwritten")
_ARTICLE_PART_LABELS = (
    ("THE OPENING", "opening"),
    ("THE DEVELOPMENT", "development"),
    ("THE HIDDEN CONTEXT", "hidden_context"),
    ("THE UNWRITTEN CONFLICT", "conflict"),
    ("THE UNWRITTEN", "unwritten"),
)


def _assemble_article_body(article: dict) -> str:
    """The publishable body text of a validated article JSON: the 5
    parts joined with paragraph breaks only — no section labels.
    The labels live in the JSON contract and in the gates, never in
    what the reader sees (Chronicles v2)."""
    return "\n\n".join(article[key].strip()
                       for key in _ARTICLE_PART_KEYS)


def _assemble_labelled_body(article: dict) -> str:
    """The labelled form of the same 5 parts, for the text gate
    (validate_longform) only: the gate splits the body on the
    uppercase labels, so it still sees the parts it checks. Never
    published."""
    parts = []
    for label, key in _ARTICLE_PART_LABELS:
        parts.append(f"{label}\n\n{article[key].strip()}")
    return "\n\n".join(parts)


def _append_article_footer(body: str, token, facts) -> str:
    """Append the v2 article footer: the compact record line plus the
    series signature (identity name + tagline). Wired at integration
    (Chronicles v2): the footer is added AFTER validation — the gates
    see the labelled form and the JSON — so its code-formatted
    numbers are exact by construction and it never trips a gate."""
    record_line = _format_record_line(token, facts)
    signature = f"{CHRONICLES_NAME} — {CHRONICLES_TAGLINE}"
    lines = [line for line in (record_line, signature) if line]
    if not lines:
        return body
    return body + "\n\n" + "\n".join(lines)


def _first_sentence(text: str) -> str:
    """The first sentence of a part's text (the article lead), for
    the lead gate: split on sentence terminators, fall back to the
    whole text when it carries none."""
    import re

    stripped = (text or "").strip()
    if not stripped:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", stripped)
    return parts[0].strip() if parts else stripped


def _stored_lead_openers() -> list:
    """First sentences of the stored article leads, for the retry
    avoid-list. Worker A's lead_is_unique returns a reason code
    ("lead_opening_too_similar", ...), not the leads — the leads
    themselves are read back from the store. Returns [] when the
    store is unavailable or empty (the loader never raises)."""
    if _load_stored_leads is None or _LEADS_PATH is None:
        return []
    try:
        stored = _load_stored_leads(_LEADS_PATH)
    except Exception:
        return []
    openers = []
    for entry in stored or []:
        first = _first_sentence(str((entry or {}).get("opening") or ""))
        if first:
            openers.append(f"- {first}")
    return openers


def build_longform_prompt(token: Dict[str, Any], category: str,
                          scores: Dict[str, float] | None = None,
                          research_pack: "dict | None" = None,
                          require_question: bool = False,
                          arc: "str | None" = None,
                          allowed_metaphors: "list | None" = None) -> str:
    """Build the user prompt for one long-form article (Chronicles
    of the Market: the 5-part contract).

    Research pack as JSON + the part contracts (each part's job
    stated once) + the §3.1-style principles stated once + the §5
    language guidance stated once. The old prompt's ~7x repeated
    caution is deleted, not reworded: the prompt says "never invent"
    exactly once, and the system prompt is the trimmed
    REBATE_SYSTEM_CORE. Output is JSON (same contract as step 1).
    Callers that already built a pack pass it; otherwise one is
    built here from the token (no snapshot, no memory).

    require_question (experiment, deep-signal): the question meaning
    is RETIRED for long-form (Chronicles round 2, point 3 — zyel's
    latest instruction overrides the experiment's question rule).
    When set, ONE line is added reinforcing the opposite: THE LAST
    WORD must close on a restrained impression ending with a period,
    never a question. The line repeats no part job and no §3.1
    principle, so the prompt-contract tests still count each exactly
    once. Short-form's question rule is separate (build_prompt's
    mode block + validate_mode_post) and unchanged.

    Chronicles v2: the NARRATIVE FRAME is code-chosen from the data
    (generators/story_arcs.classify_arc) and the prompt receives
    only the 2-3 metaphors fitting that arc
    (generators/metaphor_registry.allowed_metaphors) — the four
    v1-overused phrases never appear here. Callers may pass a
    precomputed arc / allowed-metaphor list (generate_longform does,
    so it can record the chosen metaphor on success); otherwise
    both are derived from the research pack here.
    """
    import json as _json

    symbol = token["symbol"]
    if research_pack is None:
        _, justification = select_post_format_with_reason(
            token, category, scores)
        research_pack = build_research_pack(token, None, category,
                                            justification)
    pack = research_pack
    if arc is None:
        arc, frame = _classify_arc(pack, token)
    else:
        frame = _frame_for_arc(arc)
    if allowed_metaphors is None:
        allowed_metaphors = _allowed_metaphors(arc)
    if allowed_metaphors:
        metaphor_line = (
            "- Allowed metaphors, used sparingly and at most one each: "
            + ", ".join(allowed_metaphors) + ". Use no other guiding "
            "metaphor.")
    else:
        metaphor_line = (
            "- No metaphor is assigned to this arc: write plainly, "
            "without a guiding image.")
    stance = pack["stance"]
    chg = token.get("price_change_percent", 0) or 0
    verb = verb_for_change(chg)
    lo, hi = LONGFORM_TARGET_WORDS
    memory_block = f"\nMEMORY: {pack['memory']}" if pack.get("memory") else ""
    impression_line = ""
    if require_question:
        impression_line = ("\nTHE UNWRITTEN must close on a restrained "
                           "observation or impression ending with a period "
                           "— never a question, never a reader-directed "
                           "interrogative.")

    prompt = f"""You are writing a long-form market analysis article for Binance Square.

GOAL: Explain what is happening with ${symbol} and what would prove the read wrong.

NORTH STAR ({CHRONICLES_NAME}): every movement leaves a record, and not every record reveals its meaning.

STANCE (code-derived — argue this stance, do not choose another): {stance}
ANGLE (why this is an article): {pack.get("angle")}
NARRATIVE FRAME (code-chosen from the data — this is the story; do not substitute another arc):
- Arc: {arc}
- About: {frame["about"]}
- Do not force: {frame["do_not_force"]}
HEADLINE VERB for a {chg:+.1f}% move: {verb}

RESEARCH PACK (JSON — cite ONLY numbers from here):
{_json.dumps(pack, sort_keys=True, default=str)}{memory_block}

PRINCIPLES (each applies once):
- Every part must add information no earlier part stated.
- Every paragraph must move the story one step further, never restate a fact with different synonyms.
- A limitation is stated once, in Hidden Context only.
- Separate fact, interpretation, speculation: a fact is a RESEARCH PACK number; an interpretation is a read labeled by its reasons; speculation names the unknown and the specific datum that would resolve it, and belongs only in Hidden Context.
- State a conclusion when the data supports it: the article argues the stance above — but the conclusion itself lives ONLY in THE UNWRITTEN, never inside the opening, the development, the hidden context, or the conflict.
- Missing data is named specifically, from the MISSING list in the research pack — never "limited data" in the abstract.

DATA ROLES — numbers enter the narrative by role, not by inventory:
- opening fact: the one number that earns attention (usually the anomaly itself);
- baseline: the starting point a move is measured from;
- turning point: the number that shows something changed;
- supporting evidence: a number that strengthens an interpretation already argued;
- unresolved evidence: a number that keeps uncertainty open.
NOT every number must enter the narrative — a number with no role stays out of the prose; the key metrics live in the record line, not in the story.

LANGUAGE (brief §5 — devices used sparingly, never forced):
{metaphor_line}
- Banned: archaic or fake-Shakespearean language; forced king, empire, or war references; "In the ever-evolving landscape"; "That distinction matters"; repeating "It remains to be seen"; and the template habits the text gate rejects: "leaves room for", "size is not explanation", "in plain terms", "that gap prevents", "neither can be asserted", "go beyond the evidence", "that makes restraint", "a lack of analysis".
- Also banned, the weighing and hedging habits the validator rejects: "taken at face value", "the available data suggests", "a restrained ... interpretation is ... possible", "the evidence supports a ... reading", "this does not necessarily indicate", "on one hand", "on the other hand". Show the two forces in prose and let them stand; never rank readings against each other.

PARTS — {lo}-{hi} words total. Each part has one job; do that job and nothing else. One job per paragraph: a paragraph does exactly one job — never pack interpretation, missing data, and a conclusion into a single paragraph. Every part MUST be at least 30 words (THE UNWRITTEN at least 25) — count each part before replying; a shorter part fails validation:
- THE OPENING (60-100 words, one paragraph): the most meaningful or most unusual verified event in the pack — never a mechanical price, percentage, or volume summary. Open on the central tension the event creates, without explaining everything yet.
- THE DEVELOPMENT (120-180 words): verified events in chronological order, told from the research pack's path facts — the 24h-ago price, the session low and high with the hours at which each occurred, and the sequence between them. Timestamps become sequence, not inventory: tell what happened first, what happened next, and where the session ended. When the snapshot or path facts are missing, write a shorter, restrained development from the verified snapshot alone — never manufacture a timeline.
- THE HIDDEN CONTEXT (100-160 words): the numbers' home — volume vs its 7-day average, performance vs BTC, and the position in the 24h range — and the single home for any discrepancy or limitation in the record. A discrepancy is disclosed here once, proportionally, and nowhere else: state what does not reconcile and what it leaves unknown, then move on. Name missing data here, specifically, from the MISSING list in the research pack. No other part names a limitation.
- THE UNWRITTEN CONFLICT (120-180 words): the strongest evidence-supported positive reading AND the strongest evidence-supported cautious reading, developed in prose — no BULL or BEAR headings. Write it in two paragraphs: the first makes the positive case, the second the cautious case. Reuse numbers only as brief pointers, never re-explained. Show the two forces in prose and let them stand: never label either side as "the X reading", never rank the interpretations against each other, and never close with an "on balance" verdict. The stance above is preserved; never manufacture certainty, and missing evidence never implies weakness.
- THE UNWRITTEN (50-80 words): return to the tension the opening raised and close the reading — convey what the evidence means without lecturing, and leave the reader with one relevant thought to carry away. The condition that would prove the read wrong belongs here only when it helps the reader see what still needs proving, never as a report instruction. No new facts, no new numbers. Must end with terminal punctuation — a period, closing on a restrained observation or impression, never a question.{impression_line}
- INVALIDATION (one sentence, JSON field only — never printed in the body, and not counted in the parts total): the single condition that would prove the stance wrong.

RULES:
- Use normal sentence capitalization throughout (the old lowercase rule does not apply to long-form: sentence starts are capitalized, titles are Title Case).
- Headline must be Title Case: capitalize every major word (minor words like 'at', 'the', 'of' may stay lowercase) — never an all-lowercase headline like 'surges at the range edge', and never an ALL-CAPS word in the headline (write 'Collapses', not 'COLLAPSES'). State the fact with a hook, in plain verbs — no sensational shouting.
- Format numbers for reading: round percentages to 1 decimal, write money with $ and commas ($106.0M for millions), round ratios to 2 decimals — never dump raw floats like 0.6000000024000001 or 133.33333333333331%.
- range_width_pct is (24h high - 24h low) / current price, as a percent — state that basis whenever you cite it (e.g. a $2.35 high and $1.53 low against a $2.32 price is a 35.3% range width).
- Use only the RESEARCH PACK above. Never invent numbers, technical levels, catalysts, or market sentiment.
- An interpretation is a view with reasons, not a trade instruction: never tell readers to buy, sell, hold, enter, or exit, and never present the article as financial advice.
- Refer to the token as ${symbol} (with $ prefix, uppercase) exactly ONCE, in the first line of the body. In every later sentence use "the token" — never repeat the cashtag.
- Do not mention related tokens unless directly relevant to the data.
- $SYMBOL and all token tickers MUST be uppercase: $XRP not $xrp, $BTC not $btc
- Volume format: use capital M, $106.0M not $106.0m
- No first or second person: no "i", "we", "you".
- State the comparison directly: never open a paragraph with a meta-sentence about the comparison itself.
- Separate paragraphs with ONE blank line. Never write large text blocks.

Reply with a single JSON object and nothing else:
{{"title": "<article title, Title Case, no cashtag, <= 200 chars>", "stance": "{stance}", "opening": "<THE OPENING>", "development": "<THE DEVELOPMENT>", "hidden_context": "<THE HIDDEN CONTEXT>", "conflict": "<THE UNWRITTEN CONFLICT>", "unwritten": "<THE UNWRITTEN>", "invalidation": "<the single condition that would prove the stance wrong, one sentence>", "headline": "<short punchy headline in natural Title Case, <= 90 chars>", "deck": "<one supporting sentence, <= 140 chars>"}}
Rules for the JSON: "stance" MUST be exactly "{stance}". "headline" uses the headline verb above when it carries a verb. "deck" names a catalyst only when the research pack names one, and then verbatim. No markdown fences, no prose outside the JSON object."""
    return prompt


# Field-targeted repair (Chronicles): when attempt 1 fails in
# validate_article_json with a reason that maps cleanly to ONE JSON
# field, the retry repairs ONLY that field instead of regenerating
# the whole article. The literary gate runs BEFORE the banner-text
# gate in validate_article_json, so an attempt-1 headline failure
# PROVES its opening already passed the literary gate — throwing
# that opening away and re-rolling it (the old full-rewrite retry)
# is what turned headline_all_caps into mechanical_opening on the
# PYR/VOLT round-2 tests. Everything not in this map keeps the
# existing full-rewrite retry unchanged.
_FIELD_REPAIR_REASONS = {
    "headline_all_caps": "headline",
    "headline_too_long": "headline",
    "headline_not_title_case": "headline",
    "headline_verb_mismatch": "headline",
    "deck_too_long": "deck",
    "deck_names_catalyst_without_one": "deck",
    "deck_catalyst_not_verbatim": "deck",
    "mechanical_opening": "opening",
    # The close is a single field too: a too-short, questioning or
    # unterminated UNWRITTEN repairs by replacing only that field.
    "unwritten_too_short": "unwritten",
    "unwritten_has_question": "unwritten",
    "unwritten_incomplete": "unwritten",
}

# Per-field repair instructions for the small repair prompt.
# {verb} is the headline verb for this move, in Title Case.
_FIELD_REPAIR_INSTRUCTIONS = {
    "headline": (
        "Write a replacement headline in Title Case — every non-minor "
        "word starts with a capital letter — with no all-caps word of "
        "2+ letters, at most 90 characters, and any verb in it "
        "matching the size of the move (the headline verb for this "
        "move is \"{verb}\", in Title Case)."),
    "deck": (
        "Write a replacement deck of at most 140 characters. Name a "
        "catalyst only when the research pack names one, and then "
        "quote it verbatim."),
    "opening": (
        "Write a replacement opening in the same literary voice — "
        "open on the scene, never a price, percentage or volume "
        "summary, and never open with the cashtag followed by a move "
        "and a figure. Keep it about the same length as the original "
        "opening (at least 30 words)."),
    "unwritten": (
        "Write a replacement close of 50-80 words that returns to "
        "the tension the opening raised, ends with a period, and "
        "contains no question mark. No new facts, no new numbers."),
}


def _build_field_repair_prompt(field, article, reason, token, pack):
    """Small repair prompt: ask for ONLY the failed field, as a
    JSON object {"<field>": "..."}. The model gets a one-line
    context (symbol, move, stance, catalyst) plus the rejected
    value — never the whole article, and never the other fields
    to rewrite."""
    facts = pack.get("facts") or {}
    symbol = token.get("symbol", "")
    chg = facts.get("change_24h", token.get("price_change_percent", 0))
    try:
        chg_text = f"{float(chg):+.1f}%"
    except (TypeError, ValueError):
        chg_text = str(chg)
    stance = pack.get("stance", "")
    verb = verb_for_change(chg).title()
    catalyst = (pack.get("catalyst") or {}).get("text")
    context = (f"Context: ${symbol}, 24h change {chg_text}, "
               f"stance {stance}.")
    if catalyst:
        context += f" Catalyst: {catalyst}."
    return "\n".join([
        "One field of a long-form article failed validation "
        f"({reason}). Every other field already passed — do not "
        "change them, do not rewrite the article.",
        "Reply with a JSON object containing ONLY that field, and "
        "nothing else:",
        f'{{"{field}": "..."}}',
        "",
        _FIELD_REPAIR_INSTRUCTIONS[field].format(verb=verb),
        "",
        context,
        f"Rejected value: {article.get(field)!r}",
    ])


def generate_longform(token: Dict[str, Any], category: str, scores: Dict[str, float],
                      snapshot=None, justification=None,
                      memory: "str | None" = None,
                      require_question: bool = False) -> Optional[tuple[str, str]]:
    """Generate one long-form article as JSON. Returns (title, body)
    or None.

    One LLM call via output_format="json" (the step-1 bypass), parsed
    with parse_json_reply, then the §6 gates: validate_longform first,
    then validate_article_json. Max 1 retry carrying the failure
    reason (a finish_reason=length reply retries with a shorter
    "500 words max" target); after the retry fails the article is
    skipped and prepare_draft falls back to a short post
    (LONGFORM_FALLBACK). System prompt is REBATE_SYSTEM_CORE.
    After the gates pass, the lead gate checks the opening's first
    sentence against recent article leads (generators.article_leads);
    a collision is a validation failure (reason "lead_not_unique",
    gate "1") with 1 retry carrying the stored leads as an
    avoid-list, and a passing lead is recorded on success. On
    success the validated article JSON is stashed under
    LAST_DRAFT_META["article"] and the research pack under
    LAST_DRAFT_META["research_pack"] (finalize_draft reads these for
    the banner; when absent it falls back to the code-built headline).

    require_question (experiment, deep-signal; default False): the
    question meaning is RETIRED for long-form (Chronicles round 2,
    point 3 — zyel's latest instruction overrides the experiment's
    question rule). The prompt reinforces the impression close, and
    after validate_article_json passes, a THE UNWRITTEN carrying any "?"
    (or not ending with ".") is rejected with 1 retry carrying the
    failure reason, then None. That check is defense in depth: the
    _gate_completeness rule in validate_article_json enforces the
    same close unconditionally, so this branch fires only when that
    gate is bypassed. Short-form's question gate is separate
    (validate_mode_post) and unchanged.
    """
    import re

    skip_reason = insufficient_insight(token, scores)
    if skip_reason:
        print(f"  ⏭️ Skipping long-form ${token['symbol']}: {skip_reason}")
        audit_logger.info(f"SKIPPED_LONGFORM|{token['symbol']}|{category}|{skip_reason}")
        return None

    symbol = token["symbol"]
    if justification is None:
        _, justification = select_post_format_with_reason(token, category, scores)
    pack = build_research_pack(token, snapshot, category, justification,
                               memory=memory)
    # Chronicles v2: the arc is code-chosen from the pack and the
    # prompt gets only its allowed metaphors; the first allowed
    # metaphor is recorded on success (like the lead) so the next
    # article with the same condition rotates to a different one.
    arc, _frame = _classify_arc(pack, token)
    allowed = _allowed_metaphors(arc)
    prompt = build_longform_prompt(token, category, scores, research_pack=pack,
                                   require_question=require_question,
                                   arc=arc, allowed_metaphors=allowed)

    article = None
    body = None
    title = None
    last_reason = None
    last_gate = None
    lead_avoid = None
    current_prompt = prompt
    # Field-targeted repair state: set at the end of attempt 1 when
    # its failure maps to one JSON field; the retry then asks for
    # ONLY that field (small max_tokens) and splices it into the
    # attempt-1 article instead of regenerating everything.
    repair_field = None
    repair_article = None
    repair_mode = False
    for attempt in (1, 2):
        content = generate(current_prompt, system_prompt=REBATE_SYSTEM_CORE,
                           category=category, output_format="json",
                           max_tokens=(LONGFORM_REPAIR_MAX_TOKENS
                                       if repair_mode
                                       else LONGFORM_MAX_TOKENS))
        if not content or not isinstance(content, str):
            audit_logger.warning(f"GENERATE_LONGFORM_FAILED|{symbol}|{category}|no_content")
            return None

        # §6.6a: a non-empty reply cut by finish_reason=length is a
        # truncation, not a success — reject and retry shorter.
        finish = (llm.last_call_meta or {}).get("finish_reason")
        if finish == "length":
            if repair_mode:
                # A cut repair reply is unusable — reject, no extra
                # attempt (the production rule is 1 call + 1 retry).
                audit_logger.info(
                    f"REPAIR_FAILED|{symbol}|{category}|reason=truncated_length|field={repair_field}")
                return None
            last_reason = "truncated_length"
            last_gate = "6a"
            audit_logger.info(
                f"VALIDATION_FAILED_LONGFORM|{symbol}|{category}|reason={last_reason}|attempt={attempt}")
            if attempt == 1:
                current_prompt = (
                    prompt + "\n\nYour previous reply was cut off before "
                    "finishing (finish_reason=length). Rewrite the article "
                    "at 500 words max, keeping all 10 JSON keys.")
                continue
            break

        parsed = parse_json_reply(content)
        if repair_mode:
            # The repair reply must be {"<field>": "..."} only. An
            # unusable reply is a reject (return None) — no crash,
            # no extra attempt.
            if parsed is None:
                cause = "repair_reply_invalid_json"
            elif not isinstance(parsed, dict) or repair_field not in parsed:
                cause = "repair_reply_missing_field"
            elif (not isinstance(parsed[repair_field], str)
                    or not parsed[repair_field].strip()):
                cause = "repair_reply_bad_value"
            else:
                cause = None
            if cause:
                audit_logger.info(
                    f"REPAIR_FAILED|{symbol}|{category}|reason={cause}|field={repair_field}")
                return None
            # Splice the repaired field into a copy of the attempt-1
            # article; the existing validation flow below (gates,
            # impression check, lead gate) runs on it unchanged.
            repaired = parsed[repair_field].strip()
            parsed = dict(repair_article)
            parsed[repair_field] = repaired
        if parsed is None:
            last_reason = "json_invalid"
            last_gate = "6b"
            detail = "json_invalid"
        else:
            title_candidate = re.sub(r"\$([A-Z]+)", r"\1",
                                     str(parsed.get("title") or "")).strip()
            body_candidate = ""
            if isinstance(parsed, dict) and all(
                    k in parsed and isinstance(parsed[k], str)
                    for k in ("opening", "development", "hidden_context",
                              "conflict", "unwritten")):
                # The text gate validates the LABELLED form; the
                # published body (assembled below, on success) has
                # no labels.
                body_candidate = _assemble_labelled_body(parsed)
            valid, result = validate_longform(
                title_candidate, body_candidate, symbol=symbol)
            if not valid:
                last_reason = result
                last_gate = "6b"
                detail = result
            else:
                ok, reason, gate = validate_article_json(
                    parsed, pack["facts"], pack)
                if not ok:
                    last_reason = reason
                    last_gate = gate
                    detail = f"gate {gate}: {reason}"
                    # Field-targeted repair: a reason that maps to
                    # ONE field (and a parsed dict with the required
                    # keys — completeness already passed before this
                    # gate, so the rest of the article is intact)
                    # retries by repairing only that field.
                    if (attempt == 1
                            and reason in _FIELD_REPAIR_REASONS
                            and isinstance(parsed, dict)
                            and all(k in parsed
                                    and isinstance(parsed[k], str)
                                    for k in ARTICLE_FIELDS)):
                        repair_field = _FIELD_REPAIR_REASONS[reason]
                        repair_article = parsed
                elif (require_question
                        and ("?" in str(parsed.get("unwritten") or "")
                             or not str(parsed.get("unwritten") or "")
                             .strip().endswith("."))):
                    # Impression gate (experiment, round 2 point 3):
                    # THE UNWRITTEN must close on a restrained
                    # impression ending with a period — never a
                    # question. Same 1-retry mechanism as every
                    # other failure. The _gate_completeness rule in
                    # validate_article_json enforces the same close
                    # unconditionally, so this branch is defense in
                    # depth for the experiment path.
                    _lw = str(parsed.get("unwritten") or "")
                    last_reason = ("unwritten_has_question"
                                   if "?" in _lw
                                   else "unwritten_incomplete")
                    last_gate = "question"
                    detail = ("THE UNWRITTEN must close on a restrained "
                              "impression ending with a period, never a "
                              "question")
                else:
                    # Lead gate (Chronicles): the opening's first
                    # sentence must not repeat a recent article lead.
                    # A collision is a validation failure (gate "1")
                    # with 1 retry carrying the stored leads as an
                    # avoid-list; lead_is_unique is None while
                    # Worker A's module has not landed — then the
                    # whole-article similarity check below is the
                    # only dedup, and the skip is audit-logged.
                    lead_ok = True
                    lead_stored = None
                    if lead_is_unique is not None:
                        lead_ok, lead_stored = lead_is_unique(
                            title_candidate,
                            _first_sentence(
                                str(parsed.get("opening") or "")))
                    else:
                        audit_logger.warning(
                            f"LEAD_GATE_UNAVAILABLE|{symbol}|{category}")
                    if not lead_ok:
                        last_reason = "lead_not_unique"
                        last_gate = "1"
                        detail = "lead_not_unique"
                        # Avoid-list for the retry: the stored leads'
                        # first sentences when the store is readable;
                        # otherwise the reason code the gate returned
                        # (a stubbed gate may return the leads text
                        # directly — then it is used verbatim).
                        openers = _stored_lead_openers()
                        lead_avoid = ("\n".join(openers) if openers
                                      else lead_stored)
                    else:
                        article = parsed
                        title = title_candidate
                        # Published body: the 5 parts with paragraph
                        # breaks only — the labels stay in the gate
                        # form above, never in what the reader sees.
                        # Same possessive cleanup validate_longform
                        # applies to its (labelled) return.
                        body = re.sub(r'\$([A-Z]+)[\'"]?s\b', r'$\1',
                                      _assemble_article_body(parsed))
                        body = body.strip()
                        body = _append_article_footer(
                            body, token, pack["facts"])
                        break
        audit_logger.info(
            f"VALIDATION_FAILED_LONGFORM|{symbol}|{category}|reason={last_reason}|attempt={attempt}")
        if attempt == 1:
            if repair_field is not None:
                # Field-targeted repair: ask for ONLY the failed
                # field; the rest of the attempt-1 article (including
                # its already-passing opening) is kept verbatim.
                current_prompt = _build_field_repair_prompt(
                    repair_field, repair_article, last_reason,
                    token, pack)
                repair_mode = True
                continue
            # Length-preserving retry (VPS 28-29 Nov: "Fix ONLY that"
            # shrank the whole article — THESIS 44->25, 45->26,
            # 45->25 words on LAYER/DODO/TFUEL attempt 2, failing the
            # 30-word minimum attempt 1 had passed). Name the floor
            # explicitly: attempt-1 BULL CASEs ran 22-29 words
            # against a 30-word minimum the prompt never stated.
            lo, hi = LONGFORM_TARGET_WORDS
            retry_prompt = (
                prompt + "\n\nYour previous reply failed validation: "
                f"{detail}. Rewrite the FULL article at the SAME "
                f"length — {lo}-{hi} words total, every part at "
                "least 30 words (THE UNWRITTEN at least 25) — fixing "
                "ONLY the named problem. Reply with the JSON object "
                "again.")
            if lead_avoid:
                # Lead collision: the stored leads ride along as an
                # avoid-list so the retry opens differently.
                retry_prompt += (
                    "\n\nDo not open like these recent article leads "
                    "— write a different opening first sentence:\n"
                    f"{lead_avoid}")
            current_prompt = retry_prompt
    if article is None or body is None:
        audit_logger.info(
            f"REJECTED_LONGFORM|{symbol}|{category}|{last_reason}|gate={last_gate}")
        return None

    # Exactly-1 cashtag: the model may cite $SYMBOL in several
    # sections; keep the first, rewrite the rest as "the token". If
    # it cited none, open the body with it.
    if f"${symbol}" not in body.upper():
        body = f"${symbol} " + body
    body = clean_redundant_symbol_references(body, symbol)

    if is_similar_to_recent(title + "\n\n" + body):
        print("  🔄 Long-form too similar to recent, skipping...")
        return None

    # Lead recorded only for an article that actually publishes:
    # a whole-article similarity skip above must not burn the lead.
    if record_article_lead is not None:
        record_article_lead(
            title, _first_sentence(article.get("opening") or ""))

    # Same rule for the metaphor: record the chosen one only on a
    # published article, so a failed or skipped generation does not
    # burn a rotation slot.
    if allowed:
        _record_metaphor_use(allowed[0])

    add_to_recent(title + "\n\n" + body)

    # Long-form carries no opener angle: reset LAST_DRAFT_META so a
    # later schedule-time read cannot pick up a stale short-form angle.
    meta = llm.last_call_meta or {}
    LAST_DRAFT_META.clear()
    LAST_DRAFT_META.update({
        "angle": None,
        "provider": meta.get("provider") or "",
        "model": meta.get("model") or "",
        "article": article,
        "research_pack": pack,
    })

    audit_logger.info(f"GENERATED_LONGFORM|{symbol}|{category}|{len(body)}_chars")
    return title, body


def extract_closing_question(content: str):
    """The post's closing question, or None.

    The last sentence of the post, when the post ends with '?'.
    Pure string work — the question is generated as part of the
    post (one LLM call) and passed to the renderer, never invented
    by it. Returns None when the post does not end with a question,
    and the card then omits the question row.
    """
    import re

    stripped = (content or "").strip()
    if not stripped.endswith("?"):
        return None
    sentences = re.split(r"(?<=[.!?])\s+", stripped)
    last = sentences[-1].strip() if sentences else ""
    return last or None


def generate_post(token: Dict[str, Any], category: str, scores: Dict[str, float],
                  opening_angle: "tuple[str, str] | None" = None,
                  closing_question: bool = False,
                  reaction: "tuple[str, str] | None" = None,
                  memory: "str | None" = None,
                  snapshot=None, snapshot_dict: "dict | None" = None,
                  avoid_openers: "list[str] | None" = None,
                  card_type: "str | None" = None,
                  mode: "str | None" = None,
                  notes_store_path: "str | None" = None) -> Optional[dict]:
    """Generate one short-form post as a JSON dict.

    Returns {"event", "fact", "interpretation", "angle", "post"} or
    None. Only "post" is published; the other fields are the LLM's
    structured reasoning (logged, never posted). The reply is
    parsed + validated in code (JSON shape, angle echo, numbers vs
    snapshot, forbidden phrases, quality gate); one retry on
    validation failure, then the draft is skipped. Long-form keeps
    the old <post>-tag flow (generate_longform) — this function is
    short-form only.

    `mode` (experiment): pulse / contrarian / onchain. When set, the
    prompt carries the mode instruction block + the closing-question
    ending rule, and the validation loop adds the mode checks +
    the question gate (validate_mode_post) before accepting the
    post — same 1-retry mechanism as every other failure.

    Unwritten Notes switch (owner decision 2 Dec 2026, "coba pake
    style baru"): when NOTES_ENABLED, the experiment short-form
    modes generate a Note instead of the JSON short-form post.
    Rotation is untouched — the day plan still picks the mode;
    only the generation changes. The returned dict keeps the
    short-form shape so prepare_draft unwraps it unchanged;
    angle is "notes:<family>:<image>" and the CSV mode column
    keeps the rotation slot (the Day-14 split keys on the angle
    prefix + the 2 Dec switch date — see the charter).
    `notes_store_path` overrides the Notes avoid-list store
    (tests + the re-test driver); None uses the default store.
    """
    # Notes branch first: no opening angle is drawn or recorded
    # for a Note (Notes do not use opening angles or reactions),
    # and the insufficient-insight skip runs inside generate_note
    # (logged as SKIPPED_NOTES).
    if mode in ("pulse", "contrarian", "onchain") and NOTES_ENABLED:
        note = generate_note(token, category, scores,
                             snapshot_dict=snapshot_dict,
                             avoid_openers=avoid_openers,
                             store_path=notes_store_path)
        if note is not None:
            meta = llm.last_call_meta or {}
            LAST_DRAFT_META.clear()
            LAST_DRAFT_META.update({
                "angle": note["angle"],
                "provider": meta.get("provider") or "",
                "model": meta.get("model") or "",
            })
        return note

    # Quality over quota: skip before any LLM call when there is
    # genuinely nothing to observe. The reason is audit-logged so the
    # skip rate can be evaluated (Editorial v2 KPI).
    skip_reason = insufficient_insight(token, scores)
    if skip_reason:
        print(f"  ⏭️ Skipping ${token['symbol']}: {skip_reason}")
        audit_logger.info(f"SKIPPED|{token['symbol']}|{category}|{skip_reason}")
        return None

    # Draw the opening angle here (not inside build_prompt) so the
    # audit log can record which angle each published post used.
    # Callers may pass an explicit angle (card-type mapping for
    # image posts); it is recorded as used today, like a draw.
    # A reaction replaces the angle entirely (JIT path): no angle is
    # drawn or recorded, and the reaction itself is NOT recorded
    # here — the pool records only the winning draft's reaction.
    reaction_name = None
    if reaction is not None:
        angle_name = None
        reaction_name, _ = reaction
    elif opening_angle is None:
        angle_name, angle_text = next_opening_angle()
        opening_angle = (angle_name, angle_text)
    else:
        angle_name, angle_text = opening_angle
        record_angle_used(angle_name)
    drawn_angle = reaction_name or angle_name

    prompt = build_prompt(token, category, scores,
                          opening_angle=opening_angle,
                          closing_question=closing_question,
                          reaction=reaction, memory=memory,
                          snapshot_dict=snapshot_dict,
                          avoid_openers=avoid_openers,
                          mode=mode)
    numbers = _token_numbers(token, snapshot)
    symbol = token["symbol"]

    # Validation loop: at most 2 attempts (1 call + 1 retry). The
    # first failure stops the pipeline and triggers the retry with
    # a note naming the failure; after the second failure the draft
    # is skipped, never posted.
    parsed = None
    post = None
    last_reason = None
    current_prompt = prompt
    # Long experiment formats (contrarian / onchain) carry a
    # 120-300-word post inside the 5-field JSON — ~500-700 content
    # tokens after Luna's reasoning spend — so they get the
    # 2000-token budget (config.SHORTFORM_LONG_FORMAT_MAX_TOKENS);
    # 1200 truncated the reply mid-object on Day 3 (30 Nov).
    # Pulse (40-90 words) and the no-mode path stay at 1200.
    budget = (SHORTFORM_LONG_FORMAT_MAX_TOKENS
              if mode in ("contrarian", "onchain") else 1200)
    for attempt in (1, 2):
        content = generate(current_prompt, system_prompt=REBATE_SYSTEM_CORE,
                           category=category, output_format="json",
                           max_tokens=budget)
        if not content or not isinstance(content, str):
            audit_logger.warning(f"GENERATE_FAILED|{symbol}|{category}|no_content")
            return None
        parsed = parse_json_reply(content)
        if parsed is None:
            last_reason = "json_invalid"
            detail = "json_invalid"
        else:
            ok, reason = validate_draft_json(parsed, drawn_angle, numbers,
                                             symbol=symbol)
            if not ok:
                last_reason = reason
                detail = reason
            else:
                candidate = parsed["post"]
                valid, result = validate_post(candidate, symbol=symbol)
                if not valid:
                    last_reason = "quality_gate"
                    detail = result
                elif mode is not None:
                    # Mode checks + question gate, before accepting.
                    # Same 1-retry mechanism as every other failure.
                    # (post is assigned ONLY on success: a failed
                    # attempt must never leak past the loop.)
                    candidate_post = result.strip()
                    ok_m, reason_m = validate_mode_post(
                        candidate_post, symbol, mode)
                    if not ok_m:
                        last_reason = reason_m
                        detail = reason_m
                    else:
                        post = candidate_post
                        break
                else:
                    post = result.strip()
                    break
        audit_logger.info(
            f"VALIDATION_FAILED|{symbol}|{category}|reason={last_reason}|attempt={attempt}")
        if attempt == 1:
            current_prompt = (
                prompt + "\n\nYour previous reply failed validation: "
                f"{detail}. Fix ONLY that and reply with the JSON object again.")
    if post is None:
        audit_logger.info(f"GENERATE_FAILED|{symbol}|{category}|reason={last_reason}")
        return None

    content = post

    if len(content) < 50:
        print(f"  🚫 Post too short ({len(content)} chars)")
        audit_logger.info(f"REJECTED|{symbol}|{category}|too_short_{len(content)}_chars")
        return None

    # Add $SYMBOL temporarily if missing (so cleaner can detect it)
    if symbol.upper() not in content.upper():
        content = f"${symbol} " + content

    # CLEAN REDUNDANT SYMBOL REFERENCES

    content = clean_redundant_symbol_references(content, symbol)
    # Bug 2 (30 Nov, $ROBO): proofread's bare-decimal $ step must
    # know the snapshot's range_position — a 0-1 ratio the model may
    # cite bare — or it $s it into a phantom price the safety net
    # then rejects. snapshot_dict is the same dict the prompt and
    # the validator read; fall back to the enriched token field.
    range_position = None
    if snapshot_dict is not None:
        range_position = snapshot_dict.get("range_position")
    if range_position is None:
        range_position = token.get("range_position")
    content = proofread_post(content, symbol, range_position=range_position)

    # Safety net (Bug 1): proofread runs AFTER validation, so a
    # cleaner that mangles a number would otherwise publish
    # corrupted figures (29 Nov: "$1,292,$224.54"). Re-run the
    # snapshot number check on the final text and skip the draft —
    # exactly like a validation failure — if any unit-carrying
    # number no longer matches the snapshot. No retry here: the
    # corruption comes from the deterministic cleaner, so asking
    # the LLM again would re-corrupt the same way; skipping is the
    # correct branch of the retry/skip path.
    unmatched = find_unmatched_numbers(content, numbers)
    if unmatched:
        audit_logger.info(
            f"REJECTED|{symbol}|{category}|number_not_in_snapshot_after_proofread|{unmatched}")
        print(f"  🚫 Post rejected after proofread: unmatched numbers {unmatched}")
        return None

    # Ensure $SYMBOL present — but only add it if absent entirely.
    # Prepending when the ticker already sits mid-post would create
    # a second occurrence (the cleaner above already ran).
    if f"${symbol}" not in content.upper():
        content = f"${symbol} " + content

    # Check similarity with recent posts
    if is_similar_to_recent(content):
        print("  🔄 Post too similar to recent, skipping...")
        return None

    # Add to recent posts
    add_to_recent(content)

    # LAST_DRAFT_META: the drawn angle + the provider/model that
    # actually answered, for the per-post CSV log at schedule time.
    meta = llm.last_call_meta or {}
    LAST_DRAFT_META.clear()
    LAST_DRAFT_META.update({
        "angle": drawn_angle,
        "provider": meta.get("provider") or "",
        "model": meta.get("model") or "",
    })

    # AUDIT LOG: Post berhasil di-generate
    extra = (f"|card_type={card_type or 'none'}"
             f"|model={LAST_DRAFT_META['model']}"
             f"|provider={LAST_DRAFT_META['provider']}"
             f"|prompt_version={PROMPT_VERSION}")
    if reaction_name is not None:
        audit_logger.info(f"GENERATED|{symbol}|{category}|{len(content)}_chars|reaction={reaction_name}{extra}")
    else:
        audit_logger.info(f"GENERATED|{symbol}|{category}|{len(content)}_chars|angle={angle_name}{extra}")

    return {"event": parsed["event"], "fact": parsed["fact"],
            "interpretation": parsed["interpretation"],
            "angle": parsed["angle"], "post": content}
