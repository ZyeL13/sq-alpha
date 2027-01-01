# generators/post_generator.py
import json
import re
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
from config import (ADAPTION_QWEN4_ENABLED, ARTICLE_QWEN4_ENABLED,
                    LONGFORM_MAX_TOKENS, LONGFORM_REPAIR_MAX_TOKENS,
                    LONGFORM_TARGET_WORDS, NOTES_ENABLED, PROMPT_VERSION,
                    REBUILD_SCORING, REBUILD_SIMILARITY,
                    SHORTFORM_LONG_FORMAT_MAX_TOKENS, SHORTPOST_ENABLED)
from generators.json_validate import (ARTICLE_FIELDS, collect_article_failures,
                                      parse_json_reply,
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
from generators.content_brain import article_brain_block as \
    _article_brain_block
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
from generators.shortpost import generate_shortpost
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


# Article angle contracts (rebuild spec §5.2): the same five
# angles as the short-post contracts, expressed as emphasis over
# the existing code-chosen arc/stance. D1-D7 are unchanged; the
# angle only shifts where the weight sits. Inserted into the
# article prompt only when prepare_draft assigns an angle
# (REBUILD_ANGLES on); otherwise the prompt is byte-identical.
ARTICLE_ANGLE_CONTRACTS = {
    "observer": (
        "ANGLE CONTRACT (Observer): Chronicle the session as it "
        "happened, in order, and let the sequence carry the "
        "meaning. Place the most specific fact beside the fact "
        "that complicates it, without announcing what the pair "
        "proves. The Conflict still argues both readings from "
        "the same evidence; the emphasis stays on record, not "
        "verdict."),
    "contrarian": (
        "ANGLE CONTRACT (Contrarian): Sharpen the Conflict "
        "around the two facts that do not agree: the move "
        "against the volume, the headline against the tape, or "
        "this token against Bitcoin. Both readings must turn on "
        "that same disagreement, named plainly with its figures. "
        "Withhold the settlement; the Unwritten names what "
        "would decide between the sides."),
    "skeptic": (
        "ANGLE CONTRACT (Skeptic): State the claim the session "
        "arrives with, then keep returning to what the tape has "
        "not shown yet. Use absence markers such as 'no sign "
        "of' or 'nothing yet shows' where the record is silent, "
        "and never invent a cause to fill the gap. The "
        "cautious reading carries the emphasis; the positive "
        "reading stays honest."),
    "minimalist": (
        "ANGLE CONTRACT (Minimalist): Take the short "
        "Development band and keep every part at the lean end "
        "of its range. One fact carries the article; supporting "
        "figures enter only when the argument cannot stand "
        "without them. Cut any sentence that restates the "
        "stance in prettier words. Restraint is the emphasis, "
        "not thinness."),
    "structuralist": (
        "ANGLE CONTRACT (Structuralist): Shift Hidden Context "
        "toward the shape of the market: where the price sits "
        "in its range, how wide that range is, and how heavy "
        "turnover is against the token's size. Direction matters "
        "less than structure here. Name the shape in words and "
        "figures from the pack, and let the Conflict turn on it."),
}

# Title-pattern rotation (rebuild spec §8.3): code assigns one
# pattern per article; the prompt instructs the model to follow
# it (compliance is prompt-only, measured in the fixture leg —
# the code-enforced part is the worn-title ban below). The same
# pattern never runs twice consecutively: selection rotates to
# the next pattern after the last published article's. Token
# name spelled out, no ticker in the title (existing rule).
TITLE_PATTERNS = (
    ("without_x",
     "<Token> <Verb> Without <X>, where X is a specific thing "
     "from the research pack (never a generic 'explanation')"),
    ("noun_behind",
     "The <Noun> Behind <Token>'s <Move>"),
    ("colon_tension",
     "<Token>: <the tension in 3-5 words>"),
    ("fact_dash",
     "<a number-free fact> — <Token> <Verb>"),
    ("does_not_show",
     "What <Token>'s <Move> Does Not Show"),
    ("verb_on_condition",
     "<Token> <Verb> on <Condition>"),
)


def select_title_pattern(recent_patterns=None) -> str:
    """Next title pattern in the rotation: the pattern after the
    last published article's, so the same pattern never runs
    twice consecutively. No history (or an unknown last pattern)
    starts at the first pattern."""
    names = [name for name, _ in TITLE_PATTERNS]
    recent = [p for p in (recent_patterns or []) if p in names]
    if not recent:
        return names[0]
    return names[(names.index(recent[-1]) + 1) % len(names)]


# Worn-title ban (rebuild spec §7.2): the template titles the
# audit measured (each of the first two was 7 of the last 25
# titles). Checked after generate, before accept, under
# REBUILD_SCORING; a hit routes into the existing multi-field
# repair as a title-field failure (one repair call, D6 machinery)
# instead of publishing the template again. Ban, not a frequency
# cap: a cap only slows the same repetition. The list lives in
# code + tests and can grow without a prompt change.
WORN_TITLE_PATTERNS = (
    ("holds_flat_amid",
     re.compile(r"\b(?:holds?|held|holding)\s+flat\s+amid\b",
                re.IGNORECASE)),
    ("holds_flat",
     re.compile(r"\b(?:holds?|held|holding)\s+flat\b",
                re.IGNORECASE)),
    ("unexplained_move",
     re.compile(r"\bunexplained\s+(?:advance|decline|move|rise|"
                r"fall|gain|drop|surge|slide|climb)\b",
                re.IGNORECASE)),
    ("amid_mixed_signals",
     re.compile(r"\bamid\s+mixed\s+signals\b", re.IGNORECASE)),
    ("mixed_signals",
     re.compile(r"\bmixed\s+signals\b", re.IGNORECASE)),
    ("without_named_explanation",
     re.compile(r"\bwithout\s+an?\s+(?:named|clear)\s+explanation\b",
                re.IGNORECASE)),
    ("no_named_explanation",
     re.compile(r"\bno\s+named\s+explanation\b", re.IGNORECASE)),
)


def worn_title_match(title) -> "str | None":
    """The worn-pattern name a title matches, or None."""
    if not title or not isinstance(title, str):
        return None
    for name, pattern in WORN_TITLE_PATTERNS:
        if pattern.search(title):
            return name
    return None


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
    """RETIRED 2 Dec 2026 (owner): the footer is no longer appended
    to published articles — the body ends with The Unwritten. Kept
    (with generators/record_footer.py and its tests) for reference,
    following the PIL-retirement convention; do not re-wire without
    an explicit owner decision.

    (Original behavior: append the v2 article footer — the compact
    record line plus the series signature — AFTER validation, so the
    gates see the labelled form and the JSON, never the footer.)"""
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
                          allowed_metaphors: "list | None" = None,
                          angle: "str | None" = None,
                          title_pattern: "str | None" = None) -> str:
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

    Rebuild (spec §5.2/§8.3): `angle` inserts the ANGLE CONTRACT
    emphasis block over the arc/stance (D1-D7 unchanged);
    `title_pattern` inserts the code-assigned title-pattern
    instruction. Both default to None, which keeps the prompt
    byte-identical to the pre-rebuild prompt.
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
            "- No metaphor is assigned to this arc: build the story "
            "from sequence and contrast, with no guiding image.")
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
    angle_block = ""
    if angle in ARTICLE_ANGLE_CONTRACTS:
        angle_block = "\n" + ARTICLE_ANGLE_CONTRACTS[angle] + "\n"
    title_block = ""
    pattern_text = dict(TITLE_PATTERNS).get(title_pattern)
    if pattern_text:
        title_block = (
            "\nTITLE PATTERN (code-assigned for this article — "
            f"follow it): {pattern_text}. Spell out the token "
            "name in the title; never put the ticker in the "
            "title.\n")

    prompt = f"""You are writing a long-form market analysis article for Binance Square.

GOAL: Chronicle what ${symbol} did, in order, in literary prose, and make clear what would prove the read wrong. Meaning is built by how facts relate: a fact placed beside another says more than either alone. Never explain what the sequence already shows.

NORTH STAR ({CHRONICLES_NAME}): every movement leaves a record, and not every record reveals its meaning.

STANCE (code-derived — argue this stance, do not choose another): {stance}
ANGLE (why this is an article): {pack.get("angle")}
NARRATIVE FRAME (code-chosen from the data — this is the story; do not substitute another arc):
- Arc: {arc}
- About: {frame["about"]}
- Do not force: {frame["do_not_force"]}
HEADLINE VERB for a {chg:+.1f}% move: {verb}
{angle_block}{title_block}
RESEARCH PACK (JSON — cite ONLY numbers from here):
{_json.dumps(pack, sort_keys=True, default=str)}{memory_block}

PRINCIPLES (each applies once):
- Every part must add information no earlier part stated.
- Every paragraph must move the story one step further, never restate a fact with different synonyms.
- Every sentence must carry a fact, a relation, a reading, or an open question. A sentence that only restates the stance or the move in prettier words is cut — clever phrasing is not information.
- A limitation is stated once, in Hidden Context only.
- Separate fact, interpretation, speculation: a fact is a RESEARCH PACK number; an interpretation is a read labeled by its reasons; speculation names the unknown and the specific datum that would resolve it. A gap is NAMED in Hidden Context; what its resolution would MEAN for the stance belongs in The Unwritten.
- State a conclusion when the data supports it: the article argues the stance above — the stance is argued in the Conflict; The Unwritten states what would change it. The conclusion never lives inside the opening, the development, or the hidden context.
- Missing data is named specifically, from the MISSING list in the research pack — never "limited data" in the abstract.

CHRONICLE CRAFT (how meaning is built without announcing it):
- Relation over report: let two facts stand side by side (a move against its volume, a dip against its recovery, the token against Bitcoin) and let the gap speak.
- Sequence is the plot: what happened first, what changed, where it ended. A session is a day with a beginning and an end, not a table.
- Concrete over abstract: one human, physical image per part at most (a door, a queue, a ledger, a tide), and only if it comes from the arc. Never decorate.
- Dry wit sparingly. One wry line per article is enough.
- Restraint: the unwritten part of the story is what the reader finishes themselves.

CONTENT BRAIN — what past batches learned (follow these):
{_article_brain_block()}

DATA ROLES — numbers enter the narrative by role, not by inventory:
- baseline: the starting point a move is measured from;
- turning point: the number that shows something changed;
- supporting evidence: a number that strengthens an interpretation already argued;
- unresolved evidence: a number that keeps uncertainty open.
NOT every number must enter the narrative — a number with no role stays out of the prose; the key metrics live in the record line, not in the story.

LANGUAGE (brief §5 — devices used sparingly, never forced):
{metaphor_line}
- Banned: archaic or fake-Shakespearean language; forced king, empire, or war references; "In the ever-evolving landscape"; "That distinction matters"; repeating "It remains to be seen"; and the template habits the text gate rejects: "leaves room for", "size is not explanation", "in plain terms", "that gap prevents", "neither can be asserted", "go beyond the evidence", "that makes restraint", "a lack of analysis".
- Also banned, the weighing and hedging habits the validator rejects: "taken at face value", "the available data suggests", "a restrained ... interpretation is ... possible", "the evidence supports a ... reading", "this does not necessarily indicate", "on one hand", "on the other hand". Show the two forces in prose and let them stand; never rank readings against each other.

PARTS — {lo}-{hi} words total (floor 350 when the Development takes the short band). Each part has one job; do that job and nothing else. One job per paragraph: a paragraph does exactly one job — never pack interpretation, missing data, and a conclusion into a single paragraph. Every part MUST be at least 30 words (THE UNWRITTEN at least 25) — count each part before replying; a shorter part fails validation:
- THE OPENING (60-100 words, one paragraph): the most meaningful or most unusual verified event in the pack — never a mechanical price, percentage, or volume summary. State no number or figure in the Opening; name the tension in words only (the move, the volume, the market) and let Development state the figures. Open on the central tension the event creates, without explaining everything yet.
- THE DEVELOPMENT (120-180 words when the pack has a full path with distinct events; 40–80 words when the path is a single move with no distinct events): verified events in chronological order, told from the research pack's path facts — the 24h-ago price, the session low and high with the hours at which each occurred, and the sequence between them. Timestamps become sequence, not inventory: tell what happened first, what happened next, and where the session ended. Tell the sequence and stop — never stretch a thin sequence to fill the band. When the snapshot or path facts are missing, write a shorter, restrained development from the verified snapshot alone — never manufacture a timeline.
- THE HIDDEN CONTEXT (100-160 words): the numbers' home — volume vs its 7-day average, performance vs BTC, and the position in the 24h range — and the single home for any discrepancy or limitation in the record. A discrepancy is disclosed here once, proportionally, and nowhere else: state what does not reconcile and what it leaves unknown, then move on. Name missing data here, specifically, from the MISSING list in the research pack. No other part names a limitation.
- THE UNWRITTEN CONFLICT (120-180 words): the strongest evidence-supported positive reading AND the strongest evidence-supported cautious reading, developed in prose — no BULL or BEAR headings. Write it in two paragraphs: the first makes the positive case, the second the cautious case. Inside a JSON string a paragraph break is the two characters `\\n\\n` — write the conflict as ONE string, `\"conflict\": \"<positive case>\\n\\n<cautious case>\"`. Reuse numbers only as brief pointers, never re-explained. Both readings must argue from the SAME evidence: name the one fact or figure both readings turn on, state what each reading makes of it, and say what cannot yet be decided about it. Show the two forces in prose and let them stand: never label either side as "the X reading", never rank the interpretations against each other, and never close with an "on balance" verdict. The stance above is preserved; never manufacture certainty, and missing evidence never implies weakness.
- THE UNWRITTEN (50-80 words): state the specific unavailable information that would change the read, and how — but in implication rather than inventory. Name 1–2 items from the MISSING list — say what each would show, and what it would mean for the stance if it arrived — folded into the image or the tension, never listed as "X would show Y". Name what is missing by what the record cannot say. Do not restate the session's facts and do not close with a summary of the article. No new snapshot numbers. Never imply a cause the record does not show: imply the absence of the key, never a false key. Must end with terminal punctuation — a period, closing on a restrained observation or impression, never a question.{impression_line}
- INVALIDATION (one sentence, JSON field only — never printed in the body, and not counted in the parts total): the single condition that would prove the stance wrong.

RULES:
- Use normal sentence capitalization throughout (the old lowercase rule does not apply to long-form: sentence starts are capitalized, titles are Title Case).
- Headline must be Title Case: capitalize every major word (minor words like 'at', 'the', 'of' may stay lowercase) — never an all-lowercase headline like 'surges at the range edge', and never an ALL-CAPS word in the headline (write 'Collapses', not 'COLLAPSES'). Never put the ticker in the headline — spell out the token or say "the token". State the fact with a hook, in plain verbs — no sensational shouting.
- Format numbers for reading: round percentages to 1 decimal, write money with $ and commas ($106.0M for millions), round ratios to 2 decimals — never dump raw floats like 0.6000000024000001 or 133.33333333333331%.
- range_width_pct is (24h high - 24h low) / current price, as a percent — state that basis whenever you cite it (e.g. a $2.35 high and $1.53 low against a $2.32 price is a 35.3% range width).
- Use only the RESEARCH PACK above. Never invent numbers, technical levels, catalysts, or market sentiment. Figures computed from pack numbers are allowed only as exact arithmetic on pack numbers: the difference of two pack figures, or one pack figure divided by another and stated as a percent. A rounded restatement of a pack figure is allowed too ($16.76M for a $16,762,895.57 volume, "$16.76 million" spelled out). Anything else computed is invented — never compute from a number that is not in the pack.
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
Rules for the JSON: "stance" MUST be exactly "{stance}". "headline" uses the headline verb above when it carries a verb. "deck" names a catalyst only when the research pack names one, and then in words, without any figure from it. No markdown fences, no prose outside the JSON object."""
    return prompt


# Multi-field repair (Chronicles, generation-repair audit §3.3):
# attempt 1 is validated with collect_article_failures (ALL gates,
# all failures), and the retry repairs ONLY the failed fields in
# one call. The old single-field map's premise — "Every other field
# already passed" — was false whenever attempt 1 carried more than
# one failure, so the sentence is gone: the repair prompt now says
# "The fields NOT listed below passed", which is true by
# construction. _FIELD_REPAIR_REASONS maps exact reason strings to
# fields; _repair_field_for_reason below extends it to the
# parameterised reasons (weighing_language:*, section_too_short:*,
# number_not_in_snapshot:*, ...), which carry their field in the
# reason itself or in the article (search). stance_mismatch maps to
# None on purpose: it is fixed deterministically in code, never by
# an LLM call.
_FIELD_REPAIR_REASONS = {
    "headline_all_caps": "headline",
    "headline_too_long": "headline",
    "headline_not_title_case": "headline",
    "headline_verb_mismatch": "headline",
    "deck_too_long": "deck",
    "deck_names_catalyst_without_one": "deck",
    "mechanical_opening": "opening",
    # The close is a single field too: a too-short, questioning or
    # unterminated UNWRITTEN repairs by replacing only that field.
    "unwritten_too_short": "unwritten",
    "unwritten_has_question": "unwritten",
    "unwritten_incomplete": "unwritten",
    # §3.3: weighing and paragraph-jobs failures live in the
    # conflict; a missing-data failure is repaired in the hidden
    # context.
    "conflict_single_paragraph": "conflict",
    "missing_data_not_named": "hidden_context",
}


def _repair_field_for_reason(reason, article):
    """The field a failure reason repairs to, or None when the
    failure is structural, unattributable, or fixed deterministically
    (stance_mismatch). Exact map first, then the parameterised
    reasons (§3.3): weighing_language:* -> conflict, section reasons
    -> their key, number reasons -> the field containing the number,
    repetition -> the later section. Mirrors the collector's
    _field_for_reason; used when a failure arrives without a field
    (the loop itself trusts the collector's field)."""
    if reason in _FIELD_REPAIR_REASONS:
        return _FIELD_REPAIR_REASONS[reason]
    if reason == "stance_mismatch":
        return None
    if reason.startswith("worn_title:"):
        # Rebuild spec §7.2: a banned template title repairs as a
        # title-field failure.
        return "title"
    if reason.startswith("missing_list_catalogue:"):
        # D5: the catalogue lives in Hidden Context, same as the
        # unnamed-missing failure it refines.
        return "hidden_context"
    if reason.startswith("weighing_language:"):
        return "conflict"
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
            for key in _ARTICLE_PART_KEYS:
                value = article.get(key)
                if isinstance(value, str) and number in value:
                    return key
        return None
    if reason.startswith("section_repetition:"):
        parts = reason.split(":")
        if len(parts) >= 3 and parts[2] in ARTICLE_FIELDS:
            return parts[2]
        return None
    for prefix in ("section_too_short:", "missing_section:",
                   "article_missing_field:", "article_empty_field:",
                   "limitation_restatement:", "section_adds_no_new_info:",
                   "cross_section_restatement:", "paragraph_mixed_jobs:",
                   "conclusion_in_body:",
                   "limitation_outside_hidden_context:"):
        if reason.startswith(prefix):
            key = reason[len(prefix):]
            return key if key in ARTICLE_FIELDS else None
    if reason.startswith("hidden_context_adds_no_new_numbers"):
        return "hidden_context"
    return None

# Per-field repair instructions for the small repair prompt.
# {verb} is the headline verb for this move, in Title Case.
_FIELD_REPAIR_INSTRUCTIONS = {
    "headline": (
        "Write a replacement headline in Title Case — every non-minor "
        "word starts with a capital letter — with no all-caps word of "
        "2+ letters, at most 90 characters, and any verb in it "
        "matching the size of the move (the headline verb for this "
        "move is \"{verb}\", in Title Case). Spell out the token or "
        "say \"the token\" — never write the ticker in the headline."),
    "deck": (
        "Write a replacement deck of at most 140 characters. Name a "
        "catalyst only when the research pack names one, and then "
        "state it in words, without any figure from it."),
    "opening": (
        "Write a replacement opening in the same literary voice — "
        "open on a scene or a tension drawn from the verified event, "
        "never a price, percentage or volume summary, and never open "
        "with the cashtag followed by a move and a figure. State no "
        "number or figure in the Opening; name the tension in words "
        "only. Keep it about the same length as the original opening "
        "(at least 30 words)."),
    "unwritten": (
        "Write a replacement close of 50-80 words that states the "
        "specific unavailable information that would change the read, "
        "and how — but in implication rather than inventory: name "
        "1–2 items from the MISSING list — say what each would show, and "
        "what it would mean for the stance if it arrived — folded "
        "into the image or the tension, never listed as \"X would "
        "show Y\". Name what is missing by what the record cannot "
        "say. Do not restate the session's facts and do not close "
        "with a summary of the article. Ends with a period, and "
        "contains no question mark — never a question. No new "
        "snapshot numbers. Never imply a cause the record does not "
        "show: imply the absence of the key, never a false key."),
    # §3.3: the weighing failure lives in the conflict. The exact
    # weighing phrase is appended by _field_block_instruction.
    "conflict": (
        "Rewrite the conflict in two paragraphs, positive case then "
        "cautious case, in prose. Both readings must argue from the "
        "SAME evidence: name the one fact or figure both readings "
        "turn on, state what each reading makes of it, and say what "
        "cannot yet be decided about it. Do not label either side as "
        "'the X reading', do not rank them, do not close with an "
        "'on balance' verdict."),
    "development": (
        "Write a replacement development (120-180 words when the pack "
        "has a full path with distinct events; 40–80 words when the "
        "path is a single move with no distinct events): verified "
        "events in chronological order, told from the research pack's "
        "path facts — the 24h-ago price, the session low and high "
        "with the hours at which each occurred, and the sequence "
        "between them. Tell the sequence and stop — never stretch a "
        "thin sequence to fill the band. Never manufacture a "
        "timeline."),
    "hidden_context": (
        "Write a replacement hidden context of 100-160 words: the "
        "numbers' home — volume vs its 7-day average, performance vs "
        "BTC, and the position in the 24h range — and the single home "
        "for any discrepancy or limitation. Name missing data "
        "specifically, from the MISSING list in the research pack."),
    "title": (
        "Write a replacement title in Title Case, no cashtag, at most "
        "200 characters."),
    "invalidation": (
        "Write the invalidation as one sentence: the single condition "
        "that would prove the stance wrong."),
}


# Section specs for a missing-section repair block (§3.8 step 1):
# the model has no rejected value to react to, so the block carries
# the spec from the article prompt plus the context it needs to
# write consistently with the rest of the article.
_SECTION_SPECS = {
    "opening": (
        "Write THE OPENING (60-100 words, one paragraph): the most "
        "meaningful or most unusual verified event in the pack — never "
        "a mechanical price, percentage, or volume summary. State no "
        "number or figure in the Opening; name the tension in words "
        "only and let Development state the figures. Open on "
        "the central tension the event creates, without explaining "
        "everything yet."),
    "development": (
        "Write THE DEVELOPMENT (120-180 words when the pack has a "
        "full path with distinct events; 40–80 words when the path "
        "is a single move with no distinct events): verified events "
        "in chronological order, told from the research pack's path "
        "facts — the 24h-ago price, the session low and high with the "
        "hours at which each occurred, and the sequence between them. "
        "Tell the sequence and stop — never stretch a thin sequence "
        "to fill the band. Never manufacture a timeline."),
    "hidden_context": (
        "Write THE HIDDEN CONTEXT (100-160 words): the numbers' home "
        "— volume vs its 7-day average, performance vs BTC, and the "
        "position in the 24h range — and the single home for any "
        "discrepancy or limitation in the record. Name missing data "
        "here, specifically, from the MISSING list in the research "
        "pack."),
    "conflict": (
        "Write THE UNWRITTEN CONFLICT (120-180 words, two paragraphs): "
        "the strongest evidence-supported positive reading AND the "
        "strongest evidence-supported cautious reading, developed in "
        "prose — no BULL or BEAR headings. The first paragraph makes "
        "the positive case, the second the cautious case. Both "
        "readings must argue from the SAME evidence: name the one "
        "fact or figure both readings turn on, state what each "
        "reading makes of it, and say what cannot yet be decided "
        "about it. Never label either side as 'the X reading', never "
        "rank them, never close with an 'on balance' verdict."),
    "unwritten": (
        "Write THE UNWRITTEN (50-80 words): state the specific "
        "unavailable information that would change the read, and how "
        "— but in implication rather than inventory. Name 1–2 items "
        "from the MISSING list — say what each would show, and what it "
        "would mean for the stance if it arrived — folded into the "
        "image or the tension, never listed as \"X would show Y\". "
        "Name what is missing by what the record cannot say. Do not "
        "restate the session's facts and do not close with a summary "
        "of the article. No new snapshot numbers. Never imply a cause "
        "the record does not show: imply the absence of the key, "
        "never a false key. Must end with terminal punctuation — a "
        "period, never a question."),
}


# D6 helpers: one-line summaries for a missing-section repair
# block, so the model gets the content without the wording to echo.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_NUMBER_UNIT_RE = re.compile(
    r"\$?\d[\d,]*(?:\.\d+)?(?:\s*(?:%|x|M|B|K|points?|pp))?(?![A-Za-z0-9-])",
    re.IGNORECASE)


def _first_sentence(text, max_words=25):
    """First sentence of a section, truncated to max_words."""
    if not isinstance(text, str) or not text.strip():
        return ""
    first = _SENTENCE_SPLIT_RE.split(text.strip(), maxsplit=1)[0]
    words = first.split()
    if len(words) > max_words:
        first = " ".join(words[:max_words])
    return first


def _numbers_as_list(text):
    """Value+unit pairs from prose, comma-joined, order-preserved,
    de-duplicated — the numbers only, no prose around them. A
    number glued to a time unit ("24h", "24-hour") is not a value
    and is skipped."""
    if not isinstance(text, str):
        return ""
    seen = []
    for match in _NUMBER_UNIT_RE.finditer(text):
        value = match.group(0).strip()
        if value and value not in seen:
            seen.append(value)
    return ", ".join(seen)


def _missing_section_block(field, article, pack):
    """Spec + context for a missing section (§3.8 step 1). D6: the
    context is a one-line summary, not the full prose — the repair
    prompt used to hand the model the exact wording it must not
    repeat, which manufactures paraphrase. For `unwritten` the
    block carries the opening's first sentence and the conflict's
    two readings as one clause each; for `development` the pack's
    path facts; for `conflict` the hidden context's numbers as a
    value+unit list; for `hidden_context` the pack numbers and the
    MISSING list. Every block ends with the no-repeat constraints
    the differentiation and repetition gates enforce, plus the
    claim-level constraint (reference by value only)."""
    facts = pack.get("facts") or {}
    parts = [_SECTION_SPECS[field]]
    if field == "unwritten":
        opening = _first_sentence(article.get("opening"))
        if opening:
            parts.append(f"Opening tension: {opening}")
        conflict = article.get("conflict")
        if isinstance(conflict, str) and conflict.strip():
            paras = [p.strip() for p in conflict.split("\n\n")
                     if p.strip()]
            clauses = [_first_sentence(p) for p in paras[:2]]
            clauses = [c for c in clauses if c]
            if clauses:
                parts.append("Conflict readings: "
                             + " / ".join(clauses))
    elif field == "development":
        path = {k: facts[k] for k in sorted(facts)
                if any(s in k for s in ("price", "low", "high", "hour",
                                        "session", "24h", "change",
                                        "volume", "range", "btc"))}
        parts.append("Path facts from the research pack: "
                     + json.dumps(path, sort_keys=True, default=str))
    elif field == "conflict":
        numbers = _numbers_as_list(article.get("hidden_context"))
        if numbers:
            parts.append(f"Evidence: {numbers}")
        else:
            parts.append("Evidence: the numbers in the research pack.")
    elif field == "hidden_context":
        parts.append("Numbers from the research pack: "
                     + json.dumps(facts, sort_keys=True, default=str))
        missing = pack.get("missing") or {}
        items = (list(missing.get("fillable") or [])
                 + list(missing.get("unavailable") or []))
        if items:
            parts.append("Missing data to name, specifically: "
                         + "; ".join(items))
    elif field == "opening":
        parts.append(
            f"Angle (why this is an article): {pack.get('angle')}")
        parts.append(f"Stance: {pack.get('stance')}")
    parts.append("Do not repeat numbers, claims, or the discrepancy "
                 "already stated in the other sections. Do not "
                 "restate any fact already stated in an earlier "
                 "part; reference it by its value only.")
    return "\n".join(parts)


def _field_block_instruction(field, reasons, article, token, pack):
    """The per-field instruction for one repair block: the base
    instruction from _FIELD_REPAIR_INSTRUCTIONS, plus the
    reason-specific lines §3.3 names (the exact weighing phrase, an
    off-snapshot number, the missing-data items, restatement)."""
    facts = pack.get("facts") or {}
    chg = facts.get("change_24h", token.get("price_change_percent", 0))
    verb = verb_for_change(chg).title()
    base = _FIELD_REPAIR_INSTRUCTIONS[field].format(verb=verb)
    extra = []
    for reason in reasons:
        if reason.startswith("worn_title:"):
            pattern_name = reason.split(":", 1)[1]
            extra.append(
                f"The previous title used the worn template "
                f"pattern '{pattern_name}'. Write a specific "
                "title for THIS session; do not use 'Holds Flat "
                "Amid', 'Unexplained Advance/Decline/Move', 'Amid "
                "Mixed Signals', or 'Without a Named Explanation' "
                "phrasing, or close variants of them.")
        elif reason.startswith("weighing_language:"):
            phrase = reason.split(":", 1)[1]
            extra.append(
                f"Remove the weighing construction '{phrase}'.")
        elif reason.startswith("em_dash:"):
            extra.append(
                "Remove every em dash and dash substitute from "
                "this field; use a comma, a period, or the word "
                "\"and\" instead. Keep every other sentence "
                "unchanged.")
        elif reason.startswith(("number_not_in_snapshot:",
                                "headline_deck_number_not_in_snapshot:")):
            number = reason.split(":", 1)[1]
            extra.append(
                f"Remove or replace '{number}' — it is not in the "
                "snapshot and does not recompute from snapshot "
                "numbers. Every number in this field must come from "
                "the snapshot, or be exact arithmetic on snapshot "
                "numbers (a difference of two figures, or a ratio "
                "stated as a percent).")
        elif reason == "missing_data_not_named":
            missing = pack.get("missing") or {}
            items = list(missing.get("fillable") or [])
            named = ("; ".join(items) if items else "the MISSING list")
            extra.append(
                "Name the missing data specifically, from the MISSING "
                f"list in the research pack: {named}.")
        elif reason.startswith("missing_list_catalogue:"):
            extra.append(
                "Name at most 2 unavailable items from the MISSING "
                "list in Hidden Context. Keep every other sentence "
                "of the Hidden Context unchanged; only shorten the "
                "missing-data sentence to name at most 2 items.")
        elif reason.startswith(("section_repetition:",
                                "section_adds_no_new_info:")):
            extra.append(
                "Rewrite this section so it adds new information vs "
                "the earlier sections; do not restate numbers or "
                "claims already made.")
        elif reason.startswith(("limitation_restatement:",
                                "cross_section_restatement:",
                                "limitation_outside_hidden_context:")):
            extra.append(
                "Remove the restated limitation/discrepancy from this "
                "section — it belongs in the hidden context only.")
        elif reason == "hidden_context_adds_no_new_numbers":
            extra.append(
                "Introduce at least two numbers the opening and "
                "development did not already cite.")
        elif reason == "conclusion_in_body":
            extra.append(
                "Do not close with a verdict in this section — the "
                "stance is argued in the Conflict; The Unwritten "
                "states what would change it.")
        elif reason.startswith("paragraph_mixed_jobs:"):
            extra.append(
                "Give each paragraph one job only — do not mix a "
                "limitation with a verdict in the same paragraph.")
    if extra:
        base += " " + " ".join(extra)
    return base


def _build_multi_field_repair_prompt(failures, article, token, pack,
                                     previously_rejected=None):
    """Multi-field repair prompt (§3.3): one call addressing ALL
    known failures. Field blocks are grouped by field, ordered by
    gate order (the order `failures` arrives in); each block names
    all its reasons and carries its per-field instruction plus the
    rejected value — or, for a missing section, the section spec +
    context (§3.8 step 1). `previously_rejected` maps field -> the
    exact text the model already returned for it, quoted back when
    a round repeats the same failure list, so the prompt is strictly
    more specific than the previous round's (§3.5 rule 4)."""
    fields = []
    by_field = {}
    for reason, _gate, field in failures:
        if field is None:
            # Text-gate failures carry field None; the section is in
            # the reason itself ("Missing section: THE UNWRITTEN").
            field = (_text_failure_section_key(reason)
                     or _repair_field_for_reason(reason, article))
        if field is None:
            # Unattributable — no field repair can address it.
            continue
        if field not in by_field:
            by_field[field] = []
            fields.append(field)
        by_field[field].append(reason)
    n = len(fields)
    noun = "field" if n == 1 else "fields"
    lines = [
        f"{n} {noun} of a long-form article failed validation. The "
        "fields NOT listed below passed — do not change them, do not "
        "rewrite the article.",
    ]
    if n == 1:
        lines.append(
            "Reply with a JSON object containing ONLY that field, and "
            "nothing else:")
    else:
        lines.append(
            "Reply with a JSON object containing ONLY the fields listed "
            "below, and nothing else:")
    lines.append("{" + ", ".join(f'"{f}": "..."' for f in fields) + "}")
    lines.append("")
    for i, field in enumerate(fields, 1):
        reasons = by_field[field]
        lines.append(
            f"FIELD {i} — {field} (failed: {'; '.join(reasons)}):")
        lines.append(
            _field_block_instruction(field, reasons, article, token,
                                     pack))
        if previously_rejected and field in previously_rejected:
            lines.append(
                "Previously rejected — do not repeat this wording: "
                f"{previously_rejected[field]!r}")
        if (field in _SECTION_SPECS
                and any(r in (f"article_missing_field:{field}",
                              f"missing_section:{field}")
                        or _text_failure_section_key(r) == field
                        for r in reasons)):
            lines.append(_missing_section_block(field, article, pack))
        elif isinstance(article.get(field), str):
            lines.append(f"Rejected value: {article.get(field)!r}")
        else:
            lines.append("This field is missing from the article — "
                         "write it fresh.")
        lines.append("")
    facts = pack.get("facts") or {}
    symbol = token.get("symbol", "")
    chg = facts.get("change_24h", token.get("price_change_percent", 0))
    try:
        chg_text = f"{float(chg):+.1f}%"
    except (TypeError, ValueError):
        chg_text = str(chg)
    stance = pack.get("stance", "")
    context = (f"Context: ${symbol}, 24h change {chg_text}, "
               f"stance {stance}.")
    catalyst = (pack.get("catalyst") or {}).get("text")
    if catalyst:
        context += f" Catalyst: {catalyst}."
    lines.append(context)
    return "\n".join(lines)


# ------------------------------------------------------------------
# Generation-repair loop (audit §3): validate ALL failures, repair
# all failed fields in one call per round, 1 full + up to 2 repair
# rounds (3 LLM calls max), structural harvest -> targeted splice
# -> fail fast (§3.8).
# ------------------------------------------------------------------

_TITLE_FAILURES = ("Missing title", "Title too long", "Cashtag in title")

# §3.8 step 0: the word-count range a harvested garbage-key value
# must fall in. Unwritten has a prompt band (50–80); the other
# sections use their §6 gate minimum (30 words) as the floor — the
# audit's "per §6 minima".
_HARVEST_WORD_FLOOR = 30
_HARVEST_WORD_RANGE = {
    "unwritten": (50, 80),
}


def _format_failure_list(failures):
    """The audit-log form of a failure list (§3.6):
    'r1@g1:f1;r2@g2:f2' in gate order; a missing field renders as
    'none'."""
    return ";".join(
        f"{reason}@{gate}:{field if field is not None else 'none'}"
        for reason, gate, field in failures)


def _log_rejected_longform(symbol, category, failures, last_reason,
                           last_gate):
    """REJECTED_LONGFORM with the full remaining failure list (§3.6);
    `reason=` keeps the first failure for backward compat."""
    if failures:
        first_reason, first_gate, _field = failures[0]
        audit_logger.info(
            f"REJECTED_LONGFORM|{symbol}|{category}|reason={first_reason}"
            f"|gate={first_gate}|failures={len(failures)}"
            f"|failure_list={_format_failure_list(failures)}")
    elif last_reason is not None:
        audit_logger.info(
            f"REJECTED_LONGFORM|{symbol}|{category}|reason={last_reason}"
            f"|gate={last_gate}")
    else:
        audit_logger.info(
            f"REJECTED_LONGFORM|{symbol}|{category}|reason=unknown")


def _text_failure_section_key(result):
    """The section key a validate_longform reason names, or None."""
    for label, key in _ARTICLE_PART_LABELS:
        if result == f"Missing section: {label}":
            return key
        if result == f"{label} too short":
            return key
    if result in ("THE UNWRITTEN has question",
                  "THE UNWRITTEN incomplete"):
        return "unwritten"
    return None


def _section_family_reasons(key):
    """The JSON-gate reasons naming the same section defect as a
    text-gate failure for `key` (length / missing / close)."""
    out = {f"section_too_short:{key}", f"missing_section:{key}",
           f"article_missing_field:{key}", f"article_empty_field:{key}"}
    if key == "unwritten":
        out |= {"unwritten_too_short", "unwritten_has_question",
                "unwritten_incomplete"}
    return out


def _validate_candidate(parsed, pack, symbol, category,
                        require_question):
    """Full validation of one parsed article: the text gate (§2.2
    intercept included) + collect_article_failures, then the
    impression check and the lead gate when everything else passed.

    Returns (article_or_None, failures, lead_avoid). `failures` is
    the full list in gate order; [] with a non-None article means
    publish. A text-gate failure is filed under gate "6b" with field
    "title" for title failures, the missing key for the §2.2
    intercept, else None. When the text gate and a JSON gate name
    the same section defect (e.g. "THE DEVELOPMENT too short" vs
    "section_too_short:development"), only the text-gate label is
    kept, so a merely-short section retries as a length-preserving
    full rewrite instead of a single-field splice."""
    import re as _re

    title_candidate = _re.sub(r"\$([A-Z]+)", r"\1",
                              str(parsed.get("title") or "")).strip()
    body_candidate = ""
    if all(k in parsed and isinstance(parsed[k], str)
           for k in _ARTICLE_PART_KEYS):
        # The text gate validates the LABELLED form; the published
        # body (assembled on success) has no labels.
        body_candidate = _assemble_labelled_body(parsed)
    try:
        valid, result = validate_longform(
            title_candidate, body_candidate, symbol=symbol)
    except Exception:
        # A text gate that raises cannot validate: fail closed
        # (audit A5), never publish as if it passed.
        valid, result = False, "gate_exception:6b"
    if not valid and result == "Empty content" and not body_candidate:
        # §2.2: body_candidate is "" only when the section-key guard
        # above failed — the reply was not empty, a section key is
        # missing or not a string. Name the key, as
        # _gate_completeness does, instead of "Empty content".
        missing_key = next(
            k for k in _ARTICLE_PART_KEYS
            if k not in parsed or not isinstance(parsed[k], str))
        result = f"article_missing_field:{missing_key}"
    failures = list(collect_article_failures(parsed, pack["facts"], pack))
    if not valid:
        if result in _TITLE_FAILURES:
            text_failure = (result, "6b", "title")
        elif result.startswith("article_missing_field:"):
            text_failure = (result, "6b", result.split(":", 1)[1])
        else:
            text_failure = (result, "6b", None)
        section_key = _text_failure_section_key(result)
        if section_key is not None:
            drop = _section_family_reasons(section_key)
            failures = [f for f in failures if f[0] not in drop]
        # The em-dash text failure and the JSON gate's
        # "em_dash:<field>" are the same defect; keep the
        # field-level one so repair rewrites one field.
        same_defect = (
            text_failure[0].startswith("em_dash")
            and any(f[0].startswith("em_dash:") for f in failures))
        if not same_defect and all(
                f[0] != text_failure[0] for f in failures):
            # Gate order: the text gate files under "6b", first.
            failures.insert(0, text_failure)
    # Worn-title ban (rebuild spec §7.2, REBUILD_SCORING only):
    # a template title is a title-field failure, repaired by the
    # existing multi-field machinery. Checked on the same
    # cashtag-stripped candidate the text gate saw.
    if REBUILD_SCORING:
        try:
            worn = worn_title_match(title_candidate)
        except Exception:
            failures.insert(0, ("gate_exception:worn_title",
                                "6b", "title"))
            worn = None
        if worn and all(not f[0].startswith("worn_title:")
                        for f in failures):
            failures.insert(0, (f"worn_title:{worn}", "6b", "title"))
    if failures:
        return None, failures, None
    # Impression check (require_question experiment): THE UNWRITTEN
    # must close on a restrained impression ending with a period.
    # Defense in depth: _gate_completeness enforces the same close
    # unconditionally, so this fires only when that gate is bypassed.
    if require_question:
        unwritten = str(parsed.get("unwritten") or "")
        if "?" in unwritten or not unwritten.strip().endswith("."):
            reason = ("unwritten_has_question" if "?" in unwritten
                      else "unwritten_incomplete")
            return None, [(reason, "question", None)], None
    # Lead gate (Chronicles): the opening's first sentence must not
    # repeat a recent article lead. lead_is_unique is None while
    # Worker A's module has not landed — then the whole-article
    # similarity check below is the only dedup, and the skip is
    # audit-logged.
    lead_ok = True
    lead_stored = None
    if lead_is_unique is not None:
        try:
            lead_ok, lead_stored = lead_is_unique(
                title_candidate,
                _first_sentence(str(parsed.get("opening") or "")))
        except Exception:
            return None, [("gate_exception:lead", "1", None)], None
    else:
        audit_logger.warning(
            f"LEAD_GATE_UNAVAILABLE|{symbol}|{category}")
    if not lead_ok:
        # Avoid-list for the retry: the stored leads' first sentences
        # when the store is readable; otherwise the reason code the
        # gate returned (a stubbed gate may return the leads text
        # directly — then it is used verbatim).
        openers = _stored_lead_openers()
        lead_avoid = ("\n".join(openers) if openers
                      else lead_stored)
        return None, [("lead_not_unique", "1", None)], lead_avoid
    return parsed, [], None


def _apply_deterministic_fixes(parsed, failures, pack):
    """Fix stance failures in code (§3.3): overwrite
    article["stance"] with the pack stance and drop those failures
    from the list. Never spends an LLM call. Also covers a missing
    stance — the same one-word enum, set the same way. Returns
    (article, failures)."""
    if not isinstance(parsed, dict):
        return parsed, failures
    fixable = [f for f in failures
               if f[0] == "stance_mismatch"
               or f[0] == "article_missing_field:stance"]
    if not fixable:
        return parsed, failures
    parsed = dict(parsed)
    parsed["stance"] = pack.get("stance", parsed.get("stance"))
    return parsed, [f for f in failures if f not in fixable]


def _try_harvest(article):
    """Deterministic structural recovery (§3.8 step 0): the parsed
    dict is missing exactly one section key and carries exactly one
    unexpected key whose string value fits that section's word range
    — splice the value under the missing key, delete the garbage
    key. Returns the harvested dict, or None. Zero LLM cost; it
    restores structure only, never asserts validity (the caller
    re-validates the harvested article in full)."""
    if not isinstance(article, dict):
        return None
    missing = [k for k in _ARTICLE_PART_KEYS
               if k not in article or not isinstance(article[k], str)]
    if len(missing) != 1:
        return None
    unexpected = [k for k in article if k not in ARTICLE_FIELDS]
    if len(unexpected) != 1:
        return None
    value = article[unexpected[0]]
    if not isinstance(value, str):
        return None
    words = len(value.split())
    key = missing[0]
    lo, hi = _HARVEST_WORD_RANGE.get(key, (_HARVEST_WORD_FLOOR, None))
    if words < lo or (hi is not None and words > hi):
        return None
    harvested = {k: v for k, v in article.items() if k != unexpected[0]}
    harvested[key] = value
    return harvested


def _missing_section_keys(failures):
    """The distinct section keys a failure list reports missing."""
    return {reason.split(":", 1)[1]
            for reason, _gate, _field in failures
            if reason.startswith(("article_missing_field:",
                                  "missing_section:"))
            and reason.split(":", 1)[1] in _ARTICLE_PART_KEYS}


def _article_missing_section_keys(article):
    """Section keys absent, non-string, or blank in a parsed article.

    The collector reports only the first missing key, so the failure
    list cannot tell one missing section from two — the article
    itself is the ground truth for the §3.8 step 1/2 decision."""
    if not isinstance(article, dict):
        return set()
    return {key for key in _ARTICLE_PART_KEYS
            if not isinstance(article.get(key), str)
            or not article[key].strip()}


def _is_structural_failfast(failures, article=None):
    """§3.8 step 2: unparseable replies and 2+ missing sections fail
    fast to the short-form fallback — no splice, no full rewrite on
    a heavily broken article."""
    if any(reason in ("json_invalid", "article_not_a_dict")
           for reason, _gate, _field in failures):
        return True
    if article is not None:
        return len(_article_missing_section_keys(article)) >= 2
    return len(_missing_section_keys(failures)) >= 2


def _article_provider_order():
    """Article try-list by flag (31 Dec 2026).

    Adaption Qwen4 primary while credits last: Adaption first,
    Luna fallback, then the Inferway Qwen4 leg when its own
    flag is on, then Groq. Adaption off + Inferway on is the
    17 Dec chain exactly; both off is None = legacy weight
    rotation, byte-identical to before either flag existed.
    """
    if ADAPTION_QWEN4_ENABLED:
        order = ["adaption_qwen4", "coarena_luna"]
        if ARTICLE_QWEN4_ENABLED:
            order.append("inferway_qwen4")
        order.append("groq")
        return order
    if ARTICLE_QWEN4_ENABLED:
        return ["inferway_qwen4", "coarena_luna", "groq"]
    return None


def generate_longform(token: Dict[str, Any], category: str, scores: Dict[str, float],
                      snapshot=None, justification=None,
                      memory: "str | None" = None,
                      require_question: bool = False,
                      angle: "str | None" = None,
                      title_pattern: "str | None" = None) -> Optional[tuple[str, str]]:
    """Generate one long-form article as JSON. Returns (title, body)
    or None.

    One LLM call via output_format="json" (the step-1 bypass), parsed
    with parse_json_reply, then the §6 gates: validate_longform first
    (with the §2.2 Empty-content intercept naming the missing section
    key), then collect_article_failures — ALL gates, ALL failures.
    Retry budget is 1 full attempt + up to 2 multi-field repair
    rounds (3 LLM calls max): each repair round asks for ONLY the
    failed fields in one call and splices them into the article,
    which is then fully re-validated. A finish_reason=length reply
    retries once with a shorter "500 words max" target (a cut repair
    reply is REPAIR_FAILED, no extra attempt); after the budget is
    spent the article is skipped and prepare_draft falls back to a
    short post (LONGFORM_FALLBACK). A structurally broken reply is
    recovered deterministically first (harvest, §3.8 step 0), then by
    a targeted splice for one missing section; 2+ missing sections
    or an unparseable reply fails fast. System prompt is
    REBATE_SYSTEM_CORE.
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
    after the gates pass, a THE UNWRITTEN carrying any "?"
    (or not ending with ".") is rejected with 1 retry carrying the
    failure reason, then None. That check is defense in depth: the
    _gate_completeness rule enforces the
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
                                   arc=arc, allowed_metaphors=allowed,
                                   angle=angle,
                                   title_pattern=title_pattern)

    article = None
    body = None
    title = None
    last_reason = None
    last_gate = None
    lead_avoid = None
    current_prompt = prompt
    # Multi-field repair state (§3.7): round 0 is the full attempt;
    # rounds 1-2 are repair rounds (3 LLM calls max). `repair_fields`
    # is the set of fields the current repair round asked for (None
    # on full attempts and full rewrites); `repair_article` is the
    # article the repair splices into. `prev_failures` is the failure
    # list the previous round was built from, for the §3.5 stall
    # rule; `stall_used` records the one strictly-more-specific
    # re-try a stuck field gets.
    MAX_REPAIR_ROUNDS = 2
    failures = []
    prev_failures = None
    stall_used = False
    truncation_retried = False
    repair_fields = None
    repair_article = None
    round_no = 0
    while round_no <= MAX_REPAIR_ROUNDS:
        is_repair = repair_fields is not None
        content = generate(current_prompt, system_prompt=REBATE_SYSTEM_CORE,
                           category=category, output_format="json",
                           # Temporary Qwen4 article switch (zyel,
                           # 16 Dec 2026, Coarena 503): explicit
                           # try-list confines Inferway to articles;
                           # flag off = legacy weight rotation.
                           # Repair budget doubles while on: Qwen4
                           # reasoning eats the 2000 repair budget.
                           providers=(_article_provider_order()),
                           max_tokens=((4000 if (ARTICLE_QWEN4_ENABLED
                                                 or ADAPTION_QWEN4_ENABLED)
                                        else LONGFORM_REPAIR_MAX_TOKENS)
                                       if is_repair
                                       else LONGFORM_MAX_TOKENS),
                           # Prompts v3 section 3: long-form runs at
                           # temperature 0.6 (per PATH, not per
                           # provider — Groq articles also go to 0.6,
                           # down from 0.69). Repair rounds share this
                           # call site, so they use 0.6 too.
                           temperature=0.6)
        if not content or not isinstance(content, str):
            audit_logger.warning(f"GENERATE_LONGFORM_FAILED|{symbol}|{category}|no_content")
            return None

        # §6.6a: a non-empty reply cut by finish_reason=length is a
        # truncation, not a success — reject and retry shorter.
        finish = (llm.last_call_meta or {}).get("finish_reason")
        if finish == "length":
            if is_repair:
                # A cut repair reply is unusable — REPAIR_FAILED,
                # reject immediately, no extra attempt.
                audit_logger.info(
                    f"REPAIR_FAILED|{symbol}|{category}|reason=truncated_length"
                    f"|fields={','.join(sorted(repair_fields))}"
                    f"|round={round_no}")
                _log_rejected_longform(symbol, category, failures,
                                       last_reason, last_gate)
                return None
            last_reason = "truncated_length"
            last_gate = "6a"
            audit_logger.info(
                f"VALIDATION_FAILED_LONGFORM|{symbol}|{category}|reason={last_reason}|attempt={round_no + 1}")
            if not truncation_retried and round_no < MAX_REPAIR_ROUNDS:
                current_prompt = (
                    prompt + "\n\nYour previous reply was cut off before "
                    "finishing (finish_reason=length). Rewrite the article "
                    "at 500 words max, keeping all 10 JSON keys.")
                truncation_retried = True
                repair_fields = None
                repair_article = None
                round_no += 1
                continue
            break

        parsed = parse_json_reply(content)
        if is_repair:
            # The repair reply must be a JSON object carrying every
            # requested field as a non-empty string. An unusable reply
            # is a reject (REPAIR_FAILED) — no partial splice, no
            # extra attempt.
            if parsed is None:
                cause = "repair_reply_invalid_json"
            else:
                cause = None
                for field in repair_fields:
                    if field not in parsed:
                        cause = "repair_reply_missing_field"
                        break
                    value = parsed[field]
                    if not isinstance(value, str) or not value.strip():
                        cause = "repair_reply_bad_value"
                        break
            if cause:
                audit_logger.info(
                    f"REPAIR_FAILED|{symbol}|{category}|reason={cause}"
                    f"|fields={','.join(sorted(repair_fields))}"
                    f"|round={round_no}")
                _log_rejected_longform(symbol, category, failures,
                                       last_reason, last_gate)
                return None
            # Splice every repaired field into a copy of the article
            # the repair was built from; the full validation flow
            # below runs on the spliced article unchanged.
            spliced = dict(repair_article)
            for field in repair_fields:
                spliced[field] = parsed[field].strip()
            parsed = spliced
        if parsed is None:
            failures = [("json_invalid", "6b", None)]
            ok_article = None
            lead_avoid = None
        else:
            ok_article, failures, lead_avoid = _validate_candidate(
                parsed, pack, symbol, category, require_question)
        if ok_article is not None:
            article = ok_article
            title = re.sub(r"\$([A-Z]+)", r"\1",
                           str(article.get("title") or "")).strip()
            # Published body: the 5 parts with paragraph breaks only
            # — the labels stay in the gate form above, never in what
            # the reader sees. Same possessive cleanup
            # validate_longform applies to its (labelled) return.
            body = re.sub(r'\$([A-Z]+)[\'"]?s\b', r'$\1',
                          _assemble_article_body(article))
            body = body.strip()
            if is_repair:
                audit_logger.info(
                    f"REPAIR_ROUND|{symbol}|{category}|round={round_no}"
                    f"|result=pass|fields={','.join(sorted(repair_fields))}"
                    "|new_failures=|remaining=")
            break
        # Validation failed: record the full failure list (§3.6).
        last_reason = failures[0][0] if failures else last_reason
        last_gate = failures[0][1] if failures else last_gate
        audit_logger.info(
            f"VALIDATION_FAILED_LONGFORM|{symbol}|{category}|reason={last_reason}|attempt={round_no + 1}"
            f"|failures={len(failures)}|failure_list={_format_failure_list(failures)}")
        if is_repair:
            new_failures = [f for f in failures
                            if prev_failures is None
                            or f not in prev_failures]
            audit_logger.info(
                f"REPAIR_ROUND|{symbol}|{category}|round={round_no}"
                f"|result=fail|fields={','.join(sorted(repair_fields))}"
                f"|new_failures={_format_failure_list(new_failures)}"
                f"|remaining={_format_failure_list(failures)}")
        if round_no == MAX_REPAIR_ROUNDS:
            break
        # --- No-LLM recovery before planning the next round. ---
        # §3.8 step 0 — deterministic harvest (zero LLM cost): a
        # structurally broken reply whose one missing section sits
        # under a wrong key is repaired in code, then re-validated
        # in full before any repair round is spent on it.
        if isinstance(parsed, dict):
            harvested = _try_harvest(parsed)
            if harvested is not None:
                missing_key = next(
                    k for k in _ARTICLE_PART_KEYS if k not in parsed)
                garbage_key = next(
                    k for k in parsed if k not in ARTICLE_FIELDS)
                audit_logger.info(
                    f"HARVESTED|{symbol}|{category}|missing={missing_key}"
                    f"|from_key={garbage_key[:60]}")
                parsed = harvested
                ok_article, failures, lead_avoid = _validate_candidate(
                    parsed, pack, symbol, category, require_question)
                if ok_article is not None:
                    article = ok_article
                    title = re.sub(r"\$([A-Z]+)", r"\1",
                                   str(article.get("title") or "")).strip()
                    body = re.sub(r'\$([A-Z]+)[\'"]?s\b', r'$\1',
                                  _assemble_article_body(article))
                    body = body.strip()
                    break
                last_reason = failures[0][0] if failures else last_reason
                last_gate = failures[0][1] if failures else last_gate
                audit_logger.info(
                    f"VALIDATION_FAILED_LONGFORM|{symbol}|{category}|reason={last_reason}|attempt={round_no + 1}"
                    f"|failures={len(failures)}|failure_list={_format_failure_list(failures)}")
        # Deterministic fixes first (stance_mismatch: overwrite in
        # code, never an LLM call) — removed from the failure list
        # before any repair prompt is built.
        if isinstance(parsed, dict):
            parsed, failures = _apply_deterministic_fixes(
                parsed, failures, pack)
            if not failures:
                ok_article, failures, lead_avoid = _validate_candidate(
                    parsed, pack, symbol, category, require_question)
                if ok_article is not None:
                    article = ok_article
                    title = re.sub(r"\$([A-Z]+)", r"\1",
                                   str(article.get("title") or "")).strip()
                    body = re.sub(r'\$([A-Z]+)[\'"]?s\b', r'$\1',
                                  _assemble_article_body(article))
                    body = body.strip()
                    break
                last_reason = failures[0][0] if failures else last_reason
                last_gate = failures[0][1] if failures else last_gate
                audit_logger.info(
                    f"VALIDATION_FAILED_LONGFORM|{symbol}|{category}|reason={last_reason}|attempt={round_no + 1}"
                    f"|failures={len(failures)}|failure_list={_format_failure_list(failures)}")
        # §3.5 rule 4 — same-failure stall: this round's list is
        # identical to the previous round's. A repair round gets one
        # more try only with a strictly more specific prompt (the
        # exact rejected wording quoted back); a full rewrite that
        # changed nothing gets none — re-rolling the whole article
        # is the lottery the redesign removes. Either way the loop
        # still ends at the round cap.
        more_specific = False
        previously_rejected = None
        if prev_failures is not None and failures == prev_failures:
            if is_repair and not stall_used:
                stall_used = True
                more_specific = True
                previously_rejected = {
                    field: parsed[field]
                    for field in repair_fields
                    if isinstance(parsed, dict)
                    and isinstance(parsed.get(field), str)}
            else:
                break
        # §3.8 step 2 — fail fast on a heavily broken article: no
        # splice, no full rewrite, short-form fallback.
        if _is_structural_failfast(failures, parsed):
            break
        # §3.8 step 1 — exactly one section key missing (after the
        # harvest): a targeted splice for ONLY that section, with
        # the spec + context block. Other failures wait for round 2.
        missing_keys = _article_missing_section_keys(parsed)
        if len(missing_keys) == 1:
            key = next(iter(missing_keys))
            round_failures = [f for f in failures
                              if f[0] in (f"article_missing_field:{key}",
                                          f"missing_section:{key}")
                              or _text_failure_section_key(f[0]) == key]
            current_prompt = _build_multi_field_repair_prompt(
                round_failures, parsed, token, pack)
            repair_fields = {key}
            repair_article = parsed
            audit_logger.info(
                f"REPAIR_REQUESTED|{symbol}|{category}|round={round_no + 1}"
                f"|fields={key}"
                f"|reasons={';'.join(r for r, _g, _f in round_failures)}")
            prev_failures = failures
            round_no += 1
            continue
        # Every remaining failure maps to a field with a repair
        # instruction: one multi-field repair call for all of them.
        if (failures
                and all(field is not None
                        and field in _FIELD_REPAIR_INSTRUCTIONS
                        for _r, _g, field in failures)):
            fields = []
            for _r, _g, field in failures:
                if field not in fields:
                    fields.append(field)
            current_prompt = _build_multi_field_repair_prompt(
                failures, parsed, token, pack,
                previously_rejected=previously_rejected
                if more_specific else None)
            repair_fields = set(fields)
            repair_article = parsed
            audit_logger.info(
                f"REPAIR_REQUESTED|{symbol}|{category}|round={round_no + 1}"
                f"|fields={','.join(fields)}"
                f"|reasons={';'.join(r for r, _g, _f in failures)}")
            prev_failures = failures
            round_no += 1
            continue
        # Otherwise the article is parseable but carries a failure no
        # field maps to (a text-gate failure, a lead collision, or an
        # unattributable reason): a full rewrite carrying the FULL
        # failure list, if a round remains — the only "full rewrite
        # if safe" case. Length-preserving retry (VPS 28-29 Nov:
        # "Fix ONLY that" shrank the whole article — THESIS 44->25,
        # 45->26, 45->25 words on LAYER/DODO/TFUEL attempt 2, failing
        # the 30-word minimum attempt 1 had passed). Name the floor
        # explicitly: attempt-1 BULL CASEs ran 22-29 words against a
        # 30-word minimum the prompt never stated.
        lo, hi = LONGFORM_TARGET_WORDS
        detail = "; ".join(reason for reason, _g, _f in failures)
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
        repair_fields = None
        repair_article = None
        prev_failures = failures
        round_no += 1
    if article is None or body is None:
        _log_rejected_longform(symbol, category, failures,
                               last_reason, last_gate)
        return None

    # Exactly-1 cashtag: the model may cite $SYMBOL in several
    # sections; keep the first, rewrite the rest as "the token". If
    # it cited none, open the body with it.
    if f"${symbol}" not in body.upper():
        body = f"${symbol} " + body
    body = clean_redundant_symbol_references(body, symbol)

    # Rebuild (spec §7.3/§7.4): under REBUILD_SIMILARITY the
    # similarity check runs at pool scoring against published
    # texts and history recording happens winner-only at
    # schedule time; the legacy in-memory check stays otherwise.
    # Lead/metaphor recording below is unchanged either way.
    if not REBUILD_SIMILARITY and is_similar_to_recent(
            title + "\n\n" + body):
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

    if not REBUILD_SIMILARITY:
        add_to_recent(title + "\n\n" + body)

    # Long-form carries no opener angle: reset LAST_DRAFT_META so a
    # later schedule-time read cannot pick up a stale short-form angle.
    meta = llm.last_call_meta or {}
    LAST_DRAFT_META.clear()
    LAST_DRAFT_META.update({
        "angle": None,
        "rebuild_angle": angle,
        "title_pattern": title_pattern,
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
                  notes_store_path: "str | None" = None,
                  device_store_path: "str | None" = None,
                  angle: "str | None" = None) -> Optional[dict]:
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

    Dedicated short-post path (owner brief 3 Dec 2026): when
    SHORTPOST_ENABLED (default true), ALL short-form generation
    goes through generators/shortpost.py — ahead of the Notes
    branch and ahead of the JSON path — because the brief
    supersedes Notes' no-numbers rule (the owner's own HYPE
    rewrite uses a number). The new path is not gated on `mode`,
    so it cannot be bypassed the way the Notes branch was on
    2 Dec (mode=None when the experiment is inactive -> old
    JSON path). Notes stays reachable when SHORTPOST_ENABLED is
    false. The returned dict keeps the short-form shape so
    prepare_draft unwraps it unchanged; angle is "shortpost".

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
    `device_store_path` overrides the short-post device-ledger
    store the same way (template correction, 4 Dec 2026).
    """
    # Dedicated short-post path first (3 Dec 2026): the brief's
    # identity applies to every short post, whatever the mode.
    # The insufficient-insight skip runs inside
    # generate_shortpost (logged as SKIPPED_SHORTPOST).
    if SHORTPOST_ENABLED:
        # angle (rebuild spec §5) steers the dedicated short-post
        # path only; the Notes/JSON paths below ignore it.
        post = generate_shortpost(token, category, scores,
                                  snapshot=snapshot,
                                  snapshot_dict=snapshot_dict,
                                  avoid_openers=avoid_openers,
                                  device_store_path=device_store_path,
                                  angle=angle)
        if post is not None:
            meta = llm.last_call_meta or {}
            LAST_DRAFT_META.clear()
            LAST_DRAFT_META.update({
                "angle": post["angle"],
                "provider": meta.get("provider") or "",
                "model": meta.get("model") or "",
            })
        return post

    # Notes branch: no opening angle is drawn or recorded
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

    # Check similarity with recent posts (legacy path; under
    # REBUILD_SIMILARITY this runs at pool scoring instead and
    # history recording moves to schedule time, spec §7.3/§7.4).
    if not REBUILD_SIMILARITY:
        if is_similar_to_recent(content):
            print("  🔄 Post too similar to recent, skipping...")
            return None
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
