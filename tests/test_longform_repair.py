# tests/test_longform_repair.py — generation-repair loop (audit §3).
"""Multi-field generation repair for long-form articles: the prompt
`\n\n` join (§1.4 Option 1) + headline-ticker instruction (owner
decision 1, prompt-only), the Empty-content intercept (§2.2), the
multi-field repair prompt (§3.3), the 1+2 attempt budget (§3.4),
termination rules (§3.5), the audit log (§3.6), and structural
recovery — harvest -> targeted splice -> fail fast (§3.8).

Fixtures are copies of the stored 5-character-test payloads
(`~/workspace/five-character-test/raw_replies/`, read-only) plus
their research packs, copied into tests/fixtures/ — the raw payloads
themselves are never modified. Only the LLM is stubbed; the §6 gates
(validate_longform + collect_article_failures) and the lead gate
(stubbed pass by default) are real.
"""
import copy
import json
import logging
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

PYR_TOKEN = {"symbol": "PYR", "price": 0.0210, "price_change_percent": -48.8,
             "high_24h": 0.0470, "low_24h": 0.0190,
             "volume_24h": 500_000, "range_position": 0.07}
CREAM_TOKEN = {"symbol": "CREAM", "price": 2.10, "price_change_percent": 65.4,
               "high_24h": 2.25, "low_24h": 1.22,
               "volume_24h": 276_098, "range_position": 0.854}
DJTB_TOKEN = {"symbol": "DJTB", "price": 4.67, "price_change_percent": 12.5,
              "high_24h": 4.84, "low_24h": 4.13,
              "volume_24h": 500_000, "range_position": 0.5}

# PYR attempt-1 replacements that make the spliced article pass the
# real collector against the five-character pack: the good fixture's
# opening/conflict/headline with the test-pack numbers re-based to
# the five-character pack (BTC -1.1% not -1.7%, volume $0.47M not
# $0.5M, 24h-ago price $0.049 not $0.0408, volume ratio 0.83x not
# 0.6x). Verified: spliced article collects [] and passes the text
# gate.
PYR_FIXED_OPENING = (
    "The session cut the token nearly in half while the wider market "
    "barely moved. That distance between the token and the market is "
    "the event: BTC fell only 1.1% over the same day, so the token "
    "underperformed it by 47.1 points in twenty-four hours, a gap too "
    "wide to read as market weather. $PYR fell 48.8% to $0.0210 on "
    "$0.47M of volume, closing just above the session low of $0.0190 "
    "after opening the day at $0.049. What follows is a record of how "
    "the session unfolded and what the two honest readings of it are.")
PYR_FIXED_CONFLICT = (
    "Price touched $0.0190 three hours ago and held above it into the "
    "close, so sellers did not push through the session floor, and the "
    "$0.47M of volume shows the move was widely traded rather than an "
    "empty quote drifting down. A widely traded low can mark a selling "
    "climax when buyers return, and the bounce from $0.0190 to the "
    "$0.0210 close gives that reading its one foothold.\n\n"
    "Against it, a 48.8% decline with price closing near the low shows "
    "sellers in control through the session, volume at 0.83x its "
    "average confirms participation on the way down, and the absence "
    "of a bounce leaves no evidence of demand stepping in at size. "
    "Every rally attempt during the day faded, and the token now trades "
    "closer to its low than its high. A bounce from here would need "
    "buyers to appear at size, and the session gave no sign of them.")
PYR_FIXED_HEADLINE = "Pyr Collapses 48.8% With No Explanation"

# PYR attempt-1 replacement hidden context: the attempt-1 HC names
# 6 unavailable items, so D5 adds a catalogue failure to the repair
# round. The fixed HC keeps the numbers and trims the missing list
# to 2 unavailable items (+ the fillable news catalyst).
PYR_FIXED_HIDDEN_CONTEXT = (
    "Trading volume was 467,347 against a seven-day average of "
    "562,832, a 0.83 ratio. That is below the recent baseline, not a "
    "surge in reported activity accompanying the collapse. The "
    "token's 48.8% decline compares with Bitcoin's 1.1% fall, a "
    "47.7-percentage-point difference; its range position is 7.1%, "
    "near the reported low. The record's 24-hour high and low "
    "($0.047 and $0.019) do not reconcile with the session high and "
    "low ($0.049 and $0.021), leaving the exact range basis unclear. "
    "No news catalyst is identified. Also unavailable are market cap "
    "at move time and funding rates and open interest.")

# CREAM attempt-1 replacement opening: literary, no numbers, no
# limitation/conclusion markers — so it clears the literary,
# repetition and paragraph-jobs gates the attempt-1 opening failed.
CREAM_FIXED_OPENING = (
    "The session left a mark the record cannot explain away: a sharp "
    "advance with no named cause, standing out against a falling "
    "benchmark. Attention gathers not on the direction alone but on "
    "the silence around it, the absence of any single event to anchor "
    "the move. What the tape shows is a market willing to reprice "
    "quickly; what it withholds is the reason anyone should trust the "
    "new level.")
CREAM_FIXED_HEADLINE = "Cream Surges 65.4% Without a Named Catalyst"

# CREAM attempt-1 unwritten with its em dashes rewritten as
# commas (em-dash gate, 1 Jan 2027); otherwise verbatim.
CREAM_FIXED_UNWRITTEN = (
    "The bullish conclusion is that the token made a substantial "
    "advance, outperformed BTC, and ended the recorded session at "
    "its high. The absence of an identified cause does not erase "
    "those facts; it does keep the meaning unfinished. What would "
    "change the read is a reversal that breaks the recorded "
    "session low and fails to recover it. Until the record adds "
    "that confirmation, or a clearer explanation, the advance "
    "remains a strong event without a settled account.")

# CREAM attempt-1 replacement hidden context: same D5 trim as the
# PYR one — the attempt-1 HC names 6 unavailable items; the fixed
# HC keeps the numbers and names 2 (+ the fillable news catalyst).
CREAM_FIXED_HIDDEN_CONTEXT = (
    "The move stands out against BTC, which declined 1.1%; the token "
    "outperformed by 66.5 percentage points. Yet 24-hour volume was "
    "276,098 against a seven-day average of 2,056,406, or 0.13x that "
    "baseline. The reported range position is 85.4%, with a 49.0% "
    "range width, calculated from the $2.25 high and $1.22 low "
    "against the current $2.10 price. Those range figures do not "
    "reconcile with the path figures: the stated 24-hour low is "
    "above both the $1.15 price 24 hours ago and the $1.10 session "
    "low, while the stated high exceeds the $2.10 session high. The "
    "record does not establish whether those fields use different "
    "windows or definitions. No news catalyst is identified; market "
    "cap at move time and funding rates and open interest are "
    "unavailable.")


PYR_CLOSES = [
    0.0408, 0.0420, 0.0445, 0.0470, 0.0455, 0.0430, 0.0410, 0.0390,
    0.0375, 0.0360, 0.0340, 0.0325, 0.0310, 0.0295, 0.0280, 0.0265,
    0.0250, 0.0235, 0.0220, 0.0215, 0.0190, 0.0195, 0.0205, 0.0210,
]


def _snapshot():
    """The real PYR snapshot the good fixture was written against
    (same closes as test_chronicles_longform) — without it the pack
    carries no BTC/volume-ratio facts and the good fixture fails
    gate 2 on numbers the test pack does contain."""
    from schedulers.snapshot import CardSnapshot

    return CardSnapshot(token=dict(PYR_TOKEN, btc_change_24h=-1.7),
                        closes=list(PYR_CLOSES),
                        volume_7d_avg=833333.33, btc_change=-1.7)


def _load(name):
    with open(FIXTURES / name) as f:
        return json.load(f)


def _load_good():
    return _load("pyr_chronicle_good.json")


@pytest.fixture
def audit_lines():
    """Captured post_audit log lines for one test."""
    lines = []

    class _Handler(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    handler = _Handler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger("post_audit")
    old_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    try:
        yield lines
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)


def _setup(monkeypatch, replies, pack=None, lead=None, record=None):
    """Stub the LLM + lead gate for generate_longform (same shape as
    test_chronicles_longform._setup). `pack`, when given, is the
    research pack generate_longform builds from — the copied
    five-character-test pack, so the real gates judge the fixture
    articles against the numbers they were written against. Returns
    (pg, calls, recorded)."""
    import generators.post_generator as pg

    calls = {"prompts": [], "max_tokens": []}
    recorded = []

    def fake_generate(prompt, system_prompt=None, category=None,
                      max_tokens=None, **kw):
        calls["prompts"].append(prompt)
        calls["max_tokens"].append(max_tokens)
        pg.llm.last_call_meta = {"provider": "test", "model": "test-model",
                                 "finish_reason": "stop"}
        return replies.pop(0) if replies else None

    monkeypatch.setattr(pg, "generate", fake_generate)
    monkeypatch.setattr(pg, "is_similar_to_recent", lambda c: False)
    monkeypatch.setattr(pg, "add_to_recent", lambda c: None)
    monkeypatch.setattr(pg, "lead_is_unique",
                        lead or (lambda t, s, path=None: (True, None)))
    monkeypatch.setattr(pg, "record_article_lead",
                        record or (lambda t, s, path=None:
                                   recorded.append((t, s))))
    if pack is not None:
        monkeypatch.setattr(pg, "build_research_pack",
                            lambda *a, **k: pack)
    return pg, calls, recorded


# ------------------------------------------------------- prompt (§1.4, §3.3)
def test_prompt_states_conflict_json_join_literally():
    """§1.4 Option 1: the conflict bullet states the `\n\n` join
    inside one JSON string — with literal backslash-n characters,
    not real newlines (an f-string escaping trap)."""
    from generators.post_generator import build_longform_prompt

    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {})
    assert r"\n\n" in prompt
    assert '"conflict": "<positive case>' in prompt
    assert r"\n\n<cautious case>" in prompt
    assert "write the conflict as ONE string" in prompt


def test_prompt_forbids_ticker_in_headline_prompt_only():
    """Owner decision 1 (prompt-only): the headline rule forbids the
    ticker — spell it out or say "the token". No gate change: the
    banner gate still rejects an all-caps ticker (see the CREAM
    fixture test below)."""
    from generators.post_generator import build_longform_prompt
    from generators.json_validate import _has_all_caps_word

    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {})
    assert "Never put the ticker in the headline" in prompt
    assert 'spell out the token or say "the token"' in prompt
    assert _has_all_caps_word("CREAM Surges 65.4%") is True


def test_multi_field_prompt_says_unlisted_fields_passed():
    """§3.3: the repair prompt says "The fields NOT listed below
    passed" — and the false "Every other field already passed"
    appears nowhere in it."""
    from generators.post_generator import _build_multi_field_repair_prompt

    article = _load("pyr_attempt1_article.json")
    pack = _load("pyr_attempt1_pack.json")
    failures = [("mechanical_opening", "1", "opening"),
                ("weighing_language:the cautious reading", "1", "conflict"),
                ("headline_all_caps", "5", "headline")]
    prompt = _build_multi_field_repair_prompt(
        failures, article, PYR_TOKEN, pack)
    assert "The fields NOT listed below passed" in prompt
    assert "Every other field already passed" not in prompt
    assert '{"opening": "...", "conflict": "...", "headline": "..."}' \
        in prompt
    assert "FIELD 1 — opening (failed: mechanical_opening):" in prompt
    assert ("FIELD 2 — conflict (failed: weighing_language:the "
            "cautious reading):") in prompt
    assert "FIELD 3 — headline (failed: headline_all_caps):" in prompt
    assert ("Remove the weighing construction 'the cautious reading'."
            in prompt)
    assert "Spell out the token" in prompt


# ------------------------------------------------------- fixture truth (§3.2)
def test_collector_failure_lists_for_fixtures():
    """Validate-all on the stored attempt-1 articles returns the
    complete failure sets production used to hide. PYR: 3 failures;
    CREAM: 4 (the audit's §3.1 table ran only literary/weighing/
    banner and missed the two opening repetition failures — the
    collector runs all ten gates); DJTB: the missing unwritten
    first."""
    from generators.json_validate import collect_article_failures

    pyr = _load("pyr_attempt1_article.json")
    pyr_pack = _load("pyr_attempt1_pack.json")
    assert collect_article_failures(pyr, pyr_pack["facts"], pyr_pack) == [
        ("mechanical_opening", "1", "opening"),
        ("weighing_language:the cautious reading", "1", "conflict"),
        ("headline_all_caps", "5", "headline"),
        # D5: the Hidden Context names all 7 unavailable items.
        ("missing_list_catalogue:hidden_context", "3", "hidden_context"),
    ]
    cream = _load("cream_attempt1_article.json")
    cream_pack = _load("cream_attempt1_pack.json")
    assert collect_article_failures(
        cream, cream_pack["facts"], cream_pack) == [
        # Em-dash gate (1 Jan 2027): opening and unwritten
        # carry em dashes, each reported on its field.
        ("em_dash:opening", "1", "opening"),
        ("em_dash:unwritten", "1", "unwritten"),
        ("mechanical_opening", "1", "opening"),
        ("headline_all_caps", "5", "headline"),
        ("cross_section_restatement:opening", "1", "opening"),
        ("limitation_outside_hidden_context:opening", "1", "opening"),
        # D5: the Hidden Context names all 7 unavailable items.
        ("missing_list_catalogue:hidden_context", "3", "hidden_context"),
    ]
    djtb = _load("djtb_attempt1_article.json")
    djtb_pack = _load("djtb_attempt1_pack.json")
    failures = collect_article_failures(
        djtb, djtb_pack["facts"], djtb_pack)
    assert failures[0] == ("article_missing_field:unwritten", "6b",
                            "unwritten")


# ------------------------------------------------------- §2.2 intercept
def test_missing_unwritten_reports_missing_field_not_empty_content(
        monkeypatch, audit_lines):
    """§2.2: the DJTB att1 fixture (unwritten emitted under a bare
    sentence-key) reports article_missing_field:unwritten — never
    "Empty content". The attempt-1 audit line carries it; the
    harvest then fires and the repair round is requested for the
    re-validated list, but the stubbed second reply is the same
    broken article (no unwritten key), so the repair fails."""
    import json

    djtb = _load("djtb_attempt1_article.json")
    pack = _load("djtb_attempt1_pack.json")
    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(djtb), json.dumps(djtb)], pack=pack)
    assert pg.generate_longform(DJTB_TOKEN, "GAINERS", {}) is None
    assert len(calls["prompts"]) == 2
    assert not any("Empty content" in line for line in audit_lines)
    assert any(
        "VALIDATION_FAILED_LONGFORM" in line
        and "reason=article_missing_field:unwritten" in line
        for line in audit_lines)
    # The harvest fired: the repair round is requested for the
    # harvested article's failures, not the missing unwritten.
    assert any(
        "REPAIR_REQUESTED" in line
        and "fields=opening,headline,unwritten,hidden_context,conflict"
        in line
        for line in audit_lines)


def test_non_string_section_reports_missing_field(monkeypatch,
                                                  audit_lines):
    """§2.2, synthetic: a non-string section value is missing too."""
    import json

    good = _load_good()
    bad = copy.deepcopy(good)
    bad["unwritten"] = ["not", "a", "string"]
    pg, calls, _ = _setup(monkeypatch, [json.dumps(bad), json.dumps(bad)])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is None
    assert len(calls["prompts"]) == 2
    assert not any("Empty content" in line for line in audit_lines)
    assert any(
        "VALIDATION_FAILED_LONGFORM" in line
        and "reason=article_missing_field:unwritten" in line
        for line in audit_lines)


def test_empty_string_section_still_missing_section_label(monkeypatch):
    """§2.2 regression: an empty-string section still reports
    "Missing section: {LABEL}" — the intercept only renames the
    derived-empty-body case, it does not relabel blank sections."""
    import json

    good = _load_good()
    bad = copy.deepcopy(good)
    bad["unwritten"] = ""
    pg, calls, _ = _setup(
        monkeypatch, [json.dumps(bad), json.dumps(good)])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is not None
    assert len(calls["prompts"]) == 2
    assert "Missing section: THE UNWRITTEN" in calls["prompts"][1]


def test_short_section_still_too_short_label(monkeypatch):
    """§2.2 regression: a present-but-short section still reports
    "{LABEL} too short" — the only reporter for section minimums."""
    import json

    good = _load_good()
    bad = copy.deepcopy(good)
    bad["unwritten"] = (
        "The stance stays bearish and the record stays thin. "
        "Watch the low.")
    assert len(bad["unwritten"].split()) == 12
    pg, calls, _ = _setup(
        monkeypatch, [json.dumps(bad), json.dumps(good)])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is not None
    assert len(calls["prompts"]) == 2
    assert "THE UNWRITTEN too short" in calls["prompts"][1]


# ------------------------------------------------------- multi-field repair
def test_pyr_multifield_repair_one_round(monkeypatch, audit_lines):
    """§3.3: PYR att1's four failures are repaired in ONE round —
    one call, four fields, no full rewrite. (D5 adds the catalogue
    failure — the repair also trims the Hidden Context list.)"""
    import json

    pyr = _load("pyr_attempt1_article.json")
    pack = _load("pyr_attempt1_pack.json")
    repair = {"opening": PYR_FIXED_OPENING,
              "conflict": PYR_FIXED_CONFLICT,
              "headline": PYR_FIXED_HEADLINE,
              "hidden_context": PYR_FIXED_HIDDEN_CONTEXT}
    pg, calls, _ = _setup(
        monkeypatch, [json.dumps(pyr), json.dumps(repair)], pack=pack)
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot())
    assert result is not None
    title, body = result
    assert len(calls["prompts"]) == 2
    assert calls["max_tokens"] == [6000, 2000]
    repair_prompt = calls["prompts"][1]
    assert "The fields NOT listed below passed" in repair_prompt
    assert "Every other field already passed" not in repair_prompt
    assert "Rewrite the FULL article" not in repair_prompt
    assert "mechanical_opening" in repair_prompt
    assert "weighing_language:the cautious reading" in repair_prompt
    assert "headline_all_caps" in repair_prompt
    assert "missing_list_catalogue:hidden_context" in repair_prompt
    assert "Name at most 2 unavailable items" in repair_prompt
    assert "Remove the weighing construction 'the cautious reading'." \
        in repair_prompt
    assert PYR_FIXED_OPENING in body
    assert PYR_FIXED_CONFLICT in body
    assert PYR_FIXED_HIDDEN_CONTEXT in body
    assert pg.LAST_DRAFT_META["article"]["headline"] == PYR_FIXED_HEADLINE
    assert title == pyr["title"]
    assert any(
        "REPAIR_REQUESTED" in line
        and "fields=opening,conflict,headline,hidden_context" in line
        for line in audit_lines)
    assert any(
        "REPAIR_ROUND" in line and "result=pass" in line
        for line in audit_lines)


def test_cream_multifield_repair_one_round(monkeypatch, audit_lines):
    """§3.3: CREAM att1's five failures (three fields) are repaired
    in ONE round — the opening block carries all three opening
    reasons, including the restatement instruction. (D5 adds the
    catalogue failure — the repair also trims the Hidden Context
    list.)"""
    import json

    cream = _load("cream_attempt1_article.json")
    pack = _load("cream_attempt1_pack.json")
    repair = {"opening": CREAM_FIXED_OPENING,
              "headline": CREAM_FIXED_HEADLINE,
              "hidden_context": CREAM_FIXED_HIDDEN_CONTEXT,
              "unwritten": CREAM_FIXED_UNWRITTEN}
    pg, calls, _ = _setup(
        monkeypatch, [json.dumps(cream), json.dumps(repair)], pack=pack)
    result = pg.generate_longform(CREAM_TOKEN, "GAINERS", {})
    assert result is not None
    _, body = result
    assert len(calls["prompts"]) == 2
    assert calls["max_tokens"] == [6000, 2000]
    repair_prompt = calls["prompts"][1]
    assert "The fields NOT listed below passed" in repair_prompt
    assert "Every other field already passed" not in repair_prompt
    assert "Rewrite the FULL article" not in repair_prompt
    assert "mechanical_opening" in repair_prompt
    assert "headline_all_caps" in repair_prompt
    assert "cross_section_restatement:opening" in repair_prompt
    assert "limitation_outside_hidden_context:opening" in repair_prompt
    assert "missing_list_catalogue:hidden_context" in repair_prompt
    assert "Name at most 2 unavailable items" in repair_prompt
    assert ("Remove the restated limitation/discrepancy from this "
            "section" in repair_prompt)
    assert CREAM_FIXED_OPENING in body
    assert CREAM_FIXED_HIDDEN_CONTEXT in body
    assert pg.LAST_DRAFT_META["article"]["headline"] == \
        CREAM_FIXED_HEADLINE
    assert "em_dash:opening" in repair_prompt
    assert "em_dash:unwritten" in repair_prompt
    assert any(
        "REPAIR_REQUESTED" in line
        and "fields=opening,unwritten,headline,hidden_context"
        in line
        for line in audit_lines)


def test_missing_list_catalogue_repair_is_a_surgical_cut():
    """Iter1: the D5 repair line no longer asks for a rewrite of
    the Hidden Context — 'cut the catalogue to the 1–2 items the
    reading turns on' made the model rewrite the whole section,
    and rewrites invent (after-leg CREAM). It now says: keep every
    other sentence unchanged; only shorten the missing-data
    sentence to name at most 2 items."""
    from generators.post_generator import _field_block_instruction

    line = _field_block_instruction(
        "hidden_context", ["missing_list_catalogue:hidden_context"],
        {}, {"symbol": "X"}, {"facts": {}})
    assert ("Keep every other sentence of the Hidden Context "
            "unchanged; only shorten the missing-data sentence to "
            "name at most 2 items." in line)
    assert "cut the catalogue" not in line


# ------------------------------------------------------- §3.8 targeted splice
def test_targeted_splice_repairs_one_missing_section(monkeypatch):
    """§3.8 step 1: exactly one section key missing (no garbage key
    to harvest) gets a targeted splice — the repair prompt asks for
    ONLY that section, with the spec + the opening and conflict as
    context, and the spliced article publishes."""
    import json

    good = _load_good()
    bad = copy.deepcopy(good)
    del bad["unwritten"]
    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(bad),
         json.dumps({"unwritten": good["unwritten"]})])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 2
    assert calls["max_tokens"] == [6000, 2000]
    repair_prompt = calls["prompts"][1]
    assert "FIELD 1 — unwritten" in repair_prompt
    assert '"unwritten": "..."' in repair_prompt
    assert "50-80 words" in repair_prompt
    # D6: the block carries one-line summaries, not the full prose.
    assert ("Opening tension: The session cut the token nearly in "
            "half while the wider market barely moved."
            in repair_prompt)
    assert "Conflict readings:" in repair_prompt
    assert good["opening"] not in repair_prompt
    assert good["conflict"] not in repair_prompt
    assert ("Do not restate any fact already stated in an earlier "
            "part; reference it by its value only." in repair_prompt)
    assert "Rewrite the FULL article" not in repair_prompt
    assert "Do not repeat numbers, claims, or the discrepancy already" \
        " stated in the other sections" in repair_prompt


def test_missing_section_block_summarises_instead_of_pasting():
    """D6: a missing-section repair block carries one-line summaries,
    not the full prose of the other sections — the model gets what it
    needs (the tension, the readings, the numbers) without the
    wording to echo."""
    from generators.post_generator import _missing_section_block

    good = _load_good()
    pack = _load("pyr_attempt1_pack.json")
    block = _missing_section_block("unwritten", good, pack)
    assert ("Opening tension: The session cut the token nearly in "
            "half while the wider market barely moved." in block)
    assert "Conflict readings:" in block
    assert "Price touched $0.0190 three hours ago" in block
    assert "Against it, a 48.8% decline" in block
    assert good["opening"] not in block
    assert good["conflict"] not in block
    assert ("Do not restate any fact already stated in an earlier "
            "part; reference it by its value only." in block)
    conflict_block = _missing_section_block("conflict", good, pack)
    assert "Evidence: $0.5M, $833K, 0.6x, 1.7%, 47.1 points" \
        in conflict_block
    assert good["hidden_context"] not in conflict_block
    assert good["opening"] not in conflict_block


# ------------------------------------------------------- §3.8 harvest
def test_harvest_accepts_djtb_shape():
    """§3.8 step 0: DJTB-shape (one missing key, one garbage key,
    value 57 words, in the 50–80 unwritten range) is harvested and
    re-validated — the harvested article still carries the five
    failures the audit found, so harvest restores structure only."""
    from generators.json_validate import collect_article_failures
    from generators.post_generator import _try_harvest

    djtb = _load("djtb_attempt1_article.json")
    pack = _load("djtb_attempt1_pack.json")
    harvested = _try_harvest(djtb)
    assert harvested is not None
    assert "unwritten" in harvested
    assert len(harvested["unwritten"].split()) == 57
    assert len(harvested) == 10
    assert not any(len(k) > 60 for k in harvested)
    assert collect_article_failures(
        harvested, pack["facts"], pack) == [
        ("mechanical_opening", "1", "opening"),
        ("headline_all_caps", "5", "headline"),
        ("limitation_restatement:unwritten", "1", "unwritten"),
        ("hidden_context_adds_no_new_numbers", "1", "hidden_context"),
        ("conflict_single_paragraph", "1", "conflict"),
        # D5: the harvested article's Hidden Context names 6
        # unavailable items (recovered fixture — text untouched).
        ("missing_list_catalogue:hidden_context", "3", "hidden_context"),
    ]
    # Nothing missing in the good fixture: no harvest.
    assert _try_harvest(_load_good()) is None


def _djtb_shape():
    """The DJTB att1 article as stored: missing `unwritten`, exactly
    one garbage key (the cautious-case paragraph) holding the 57-word
    unwritten paragraph."""
    return _load("djtb_attempt1_article.json")


def _garbage_key(article):
    return next(k for k in article if k.startswith("The cautious case"))


@pytest.mark.parametrize("mutate", [
    # Two missing keys.
    lambda a: a.pop("conflict"),
    # Garbage value word count out of range: 20 words.
    lambda a: a.__setitem__(_garbage_key(a), "word " * 20),
    # Garbage value word count out of range: 100 words.
    lambda a: a.__setitem__(_garbage_key(a), "word " * 100),
    # Two garbage keys.
    lambda a: a.__setitem__("garbage two", "some more words here"),
    # Garbage value not a string.
    lambda a: a.__setitem__(_garbage_key(a), ["not", "a", "string"]),
])
def test_harvest_rejects(mutate):
    """§3.8 step 0 preconditions: harvest applies ONLY to exactly
    one missing key + exactly one unexpected string key in range."""
    from generators.post_generator import _try_harvest

    article = _djtb_shape()
    assert _try_harvest(article) is not None  # baseline: harvestable
    mutate(article)
    assert _try_harvest(article) is None


def test_harvest_rejects_two_missing_keys_direct():
    """Two missing keys, one garbage key in range: harvest does not
    guess which key the value belongs to."""
    from generators.post_generator import _try_harvest

    good = _load_good()
    article = copy.deepcopy(good)
    unwritten = article.pop("unwritten")
    article.pop("conflict")
    article["the cautious case ran long"] = unwritten
    assert _try_harvest(article) is None


# ------------------------------------------------------- §3.8 fail fast
def test_failfast_two_missing_sections_no_repair_call(
        monkeypatch, audit_lines):
    """§3.8 step 2: 2+ missing sections fail fast — one LLM call,
    no repair round spent, short-form fallback."""
    import json

    good = _load_good()
    bad = copy.deepcopy(good)
    del bad["opening"]
    del bad["unwritten"]
    pg, calls, _ = _setup(monkeypatch, [json.dumps(bad)])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is None
    assert len(calls["prompts"]) == 1
    assert any(
        "REJECTED_LONGFORM" in line
        and "article_missing_field:opening" in line
        for line in audit_lines)


def test_failfast_unparseable_reply_no_repair_call(monkeypatch):
    """§3.8 step 2: an unparseable reply fails fast — one LLM call,
    no repair round spent on heavily broken JSON."""
    pg, calls, _ = _setup(monkeypatch, ["not json at all"])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is None
    assert len(calls["prompts"]) == 1


# ------------------------------------------------------- deterministic stance
def test_deterministic_stance_fix_no_llm_call(monkeypatch, audit_lines):
    """§3.3: stance_mismatch is fixed in code — the pack stance is
    written over the article's stance, no LLM call is spent, and the
    article publishes."""
    import json

    good = _load_good()
    bad = copy.deepcopy(good)
    bad["stance"] = "BULLISH"
    assert bad["stance"] != "BEARISH"
    pg, calls, _ = _setup(monkeypatch, [json.dumps(bad)])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 1
    assert pg.LAST_DRAFT_META["article"]["stance"] == "BEARISH"
    assert any(
        "VALIDATION_FAILED_LONGFORM" in line
        and "stance_mismatch" in line
        for line in audit_lines)
    assert not any("REPAIR_REQUESTED" in line for line in audit_lines)


# ------------------------------------------------------- §3.4 cap + §3.5 stall
_MECHANICAL_TEMPLATE = (
    "$PYR fell 48.8% to $0.0210 on $0.5M volume. The move arrived "
    "without a named catalyst, and the feeds offered no single "
    "explanation for the scale of the decline. Traders watched the "
    "session unfold in silence while the order book thinned and "
    "the usual explanations failed to appear. Nothing in the "
    "public record pointed to a cause, and the absence itself "
    "became the story of the day as the hours passed.")


def _mechanical_article(variant=""):
    good = _load_good()
    bad = copy.deepcopy(good)
    bad["opening"] = _MECHANICAL_TEMPLATE + variant
    return bad


def test_three_call_hard_cap(monkeypatch, audit_lines):
    """§3.4/§3.5: a stubbed LLM that always fails validation gets
    exactly 3 calls, then REJECTED_LONGFORM with the full failure
    list — the loop never exceeds the budget."""
    import json

    bad = _mechanical_article()
    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(bad), json.dumps(bad), json.dumps(bad)])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is None
    assert len(calls["prompts"]) == 3
    assert calls["max_tokens"] == [6000, 2000, 2000]
    # The mechanical opening carries a second failure on the same
    # field (limitation_restatement:opening — the opening discloses
    # a limitation); both ride the one-field repair and stall.
    assert any(
        "REJECTED_LONGFORM" in line
        and "failures=2" in line
        and "failure_list=mechanical_opening@1:opening"
           ";limitation_restatement:opening@1:opening" in line
        for line in audit_lines)


def test_same_failure_stall_ends_at_cap(monkeypatch, audit_lines):
    """§3.5 rule 4: a stub returning a replacement that fails the
    same gate the same way ends the loop at the cap — the second
    repair round's prompt is strictly more specific (it quotes the
    previously rejected wording), and no fourth call is ever made."""
    import json

    pg, calls, _ = _setup(monkeypatch, [])
    seen = {"n": 0}

    def stubborn(prompt, system_prompt=None, category=None,
                 max_tokens=None, **kw):
        calls["prompts"].append(prompt)
        calls["max_tokens"].append(max_tokens)
        seen["n"] += 1
        pg.llm.last_call_meta = {
            "provider": "test", "model": "test-model",
            "finish_reason": "stop"}
        if seen["n"] == 1:
            return json.dumps(_mechanical_article())
        # A fresh replacement that fails the same gate the same way.
        return json.dumps({"opening": _MECHANICAL_TEMPLATE
                           + f" Variant {seen['n']}."})

    monkeypatch.setattr(pg, "generate", stubborn)
    monkeypatch.setattr(pg, "is_similar_to_recent", lambda c: False)
    monkeypatch.setattr(pg, "add_to_recent", lambda c: None)
    monkeypatch.setattr(pg, "lead_is_unique",
                        lambda t, s, path=None: (True, None))
    monkeypatch.setattr(pg, "record_article_lead",
                        lambda t, s, path=None: None)
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is None
    assert len(calls["prompts"]) == 3
    assert calls["prompts"][1] != calls["prompts"][2]
    assert "Previously rejected" in calls["prompts"][2]
    assert "Variant 2." in calls["prompts"][2]
    assert any(
        "REJECTED_LONGFORM" in line
        and "mechanical_opening" in line
        for line in audit_lines)
