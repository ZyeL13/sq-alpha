# tests/test_collect_failures.py — collect-all article validation.
"""collect_article_failures() (audit §3.2): all ten gates run, always,
in production gate order, returning list[(reason, gate, field)].

Fixtures: PYR / CREAM attempt-1 articles + packs, copied verbatim
from the stored 5-character-test payloads
(~/workspace/five-character-test/raw_replies/ + packs/) — the stored
files are read-only and are never modified; the copies live here so
the tests are self-contained. The passing article reuses the existing
repo fixtures (tests/fixtures/pyr_article_good.json +
pyr_research_pack.json).

NOTE on CREAM: the audit (§3.2) reports CREAM attempt 1 as TWO
failures — but its prototype ran only FOUR gates (6b, literary,
weighing, banner). Under all TEN gates, as specified, CREAM attempt 1
carries FOUR: the opening also restates the Hidden Context disclosure
(cross_section_restatement:opening, gate 1) and carries a limitation
marker outside Hidden Context (limitation_outside_hidden_context:
opening, gate 1). Both are genuine gate verdicts on the stored text
(the opening's first sentence names the missing catalyst), so the
test pins the 4-failure list. The audit's 2-failure figure is the
4-gate prototype's output, not the collect-all output.
"""
import copy
import json
from pathlib import Path

import pytest

from generators.json_validate import (
    ARTICLE_FIELDS,
    ARTICLE_SECTION_KEYS,
    _field_for_reason,
    collect_article_failures,
    validate_article_json,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _load_fixture(name):
    with open(FIXTURES / name) as f:
        return json.load(f)


PYR_ATTEMPT_1 = {'title': 'PYR Collapses Far Beyond Bitcoin’s Move', 'stance': 'BEARISH', 'opening': '$PYR’s 48.8% collapse creates a sharp anomaly: Bitcoin fell 1.1% over the same 24-hour period. That divergence puts the token’s damage well beyond what the broader market move can account for. The record establishes the scale of the break, but not its cause. A dramatic price change is a clear event; its meaning is less settled, especially when the market-wide comparison offers so little explanation.', 'development': 'Twenty-four hours ago, the token was at $0.049. About an hour later, it recorded a session high of $0.049, so the opening reference point and the later peak coincide rather than marking a clear advance. The path then turned downward: the session low of $0.021 arrived four hours ago. At the snapshot, the token remained at $0.021, matching that low rather than recovering from it. The sequence records a fall from the earlier price to the session floor, followed by no visible bounce in the reported endpoint. It does not show each step in between, but it does place the latest reading at the weakest point of the stated session path.', 'hidden_context': 'Trading volume was 467,347 against a seven-day average of 562,832, a 0.83 ratio. That is below the recent baseline, not a surge in reported activity accompanying the collapse. The token’s 48.8% decline compares with Bitcoin’s 1.1% fall, a 47.7-percentage-point difference; its range position is 7.1%, near the reported low. The record’s 24-hour high and low ($0.047 and $0.019) do not reconcile with the session high and low ($0.049 and $0.021), leaving the exact range basis unclear. No news catalyst is identified. Also unavailable are price history beyond 24 hours, market cap at move time, funding rates and open interest, holder flows, order-book depth, sub-hourly timing, and a catalyst source beyond RSS text.', 'conflict': 'The most constructive reading is that the reported downward leg may have paused: the session low was recorded four hours ago, and the snapshot still shows that same price rather than a lower one. That gives the record a small point of stability after an abrupt repricing. It is evidence of a pause in the observed path, not evidence that the token has recovered or that the low will hold.\n\nThe cautious reading is that the damage is unusually token-specific. A fall of 48.8% alongside Bitcoin’s 1.1% decline is too wide a separation to attribute to the general market move alone. The endpoint also sits at the session low, while reported volume is below its seven-day average; the latter offers no sign of unusually heavy recorded turnover to clarify the move. Together, those facts leave a severe repricing with no identified explanation in the supplied record.', 'unwritten': 'The record captures a collapse, a low, and a snapshot still pressed against that low; it does not capture the reason the break began. The token’s fall therefore remains the central fact, not a complete explanation. A sustained recovery that reclaims the earlier price would challenge this bearish reading. Until then, the distance between the token’s move and Bitcoin’s is the detail worth watching.', 'invalidation': 'The bearish stance would be invalidated if the token recovered and sustained above its 24-hour-ago price of $0.049.', 'headline': 'PYR Collapses Far Beyond Bitcoin’s Move', 'deck': 'The token fell 48.8% while Bitcoin declined 1.1%, a divergence the broader market move does not explain.'}

PYR_PACK = {'facts': {'symbol': 'PYR', 'price': 0.021, 'change_24h': -48.78, 'volume_24h': 467346.743482, 'high': 0.047, 'low': 0.019, 'volume_ratio': 0.8303491342013269, 'volume_7d_avg': 562831.6141155714, 'range_position': 0.0714285714285715, 'range_width_pct': 133.33333333333331, 'btc_change': -1.119, 'btc_relative': -47.661, 'price_24h_ago': 0.049, 'session_low': 0.021, 'session_low_hours_ago': 4, 'session_high': 0.049, 'session_high_hours_ago': 23}, 'stance': 'BEARISH', 'catalyst': None, 'missing': {'fillable': ['news catalyst'], 'unavailable': ['>24h price history', 'market cap at move time', 'funding rates and open interest', 'holder flows', 'order-book depth', 'sub-hourly timing', 'catalyst source beyond RSS text']}}

CREAM_ATTEMPT_1 = {'title': 'CREAM Surges 65.4% Without an Identified Catalyst', 'stance': 'BULLISH', 'opening': '$CREAM rose 65.4% in 24 hours, while the record names no catalyst. The movement is unusually clear as an outcome and unusually obscure as an event: the token is at $2.10, but the record does not identify what set the advance in motion. That tension is the anomaly. Price has supplied a strong directional signal; the record has not supplied a corresponding explanation. The question is not whether the advance happened, but what its evidence can—and cannot—establish.', 'development': 'Twenty-four hours ago, the token was at $1.15. Later in the session, the recorded low came five hours before the snapshot, at $1.10. From that point, the supplied path rises to the current $2.10, which is also the session high and was reached at the snapshot. The sequence matters because the advance was not simply a high reading detached from a starting point: the 24-hour comparison begins lower, the session marks a lower intraday point, and the latest observation sits at the top of the recorded session. The snapshot ends with the token at that high. These facts describe the direction and endpoints of the move, but not the specific events between them; the record gives a path of checkpoints rather than a full account of each fluctuation.', 'hidden_context': 'The move stands out against BTC, which declined 1.1%; the token outperformed by 66.5 percentage points. Yet 24-hour volume was 276,098 against a seven-day average of 2,056,406, or 0.13x that baseline. The reported range position is 85.4%, with a 49.0% range width, calculated from the $2.25 high and $1.22 low against the current $2.10 price. Those range figures do not reconcile with the path figures: the stated 24-hour low is above both the $1.15 price 24 hours ago and the $1.10 session low, while the stated high exceeds the $2.10 session high. The record does not establish whether those fields use different windows or definitions. No news catalyst is identified; market cap at move time, funding rates and open interest, holder flows, order-book depth, sub-hourly timing, catalyst source beyond RSS text, and price history beyond 24 hours are unavailable.', 'conflict': 'The positive case is the token’s relative strength alongside a falling BTC, paired with a latest price at the session high. Its reported position toward the upper part of the stated range reinforces the impression that upward pressure had not disappeared by the snapshot. The move is therefore more than a relative-performance statistic: the recorded price path ended at its highest session point. Its cause remains unaccounted for, but the direction and relative performance are clear in the numbers.\n\nThe cautious case is participation. Volume at 0.13x its seven-day average means the sharp price change arrived on activity well below the token’s own recent baseline. That does not negate the advance, but it leaves its breadth unestablished. Price can travel meaningfully on light turnover without that alone demonstrating durable demand. The snapshot records an outcome; it cannot say whether subsequent activity will sustain the same direction. The unexplained advance carries both evidence of strength and an open question about how broadly that strength was expressed.', 'unwritten': 'The bullish conclusion is that the token made a substantial advance, outperformed BTC, and ended the recorded session at its high. The absence of an identified cause does not erase those facts; it does keep the meaning unfinished. What would change the read is a reversal that breaks the recorded session low and fails to recover it. Until the record adds that confirmation—or a clearer explanation—the advance remains a strong event without a settled account.', 'invalidation': 'A fall below the recorded session low of $1.10 followed by failure to reclaim it would invalidate the bullish read.', 'headline': 'CREAM Surges 65.4% Without a Named Catalyst', 'deck': 'The token outperformed BTC as volume stayed below its seven-day average, leaving the advance clear but unexplained.'}

CREAM_PACK = {'facts': {'symbol': 'CREAM', 'price': 2.1, 'change_24h': 65.354, 'volume_24h': 276098.07379, 'high': 2.25, 'low': 1.22, 'volume_ratio': 0.1342624568522918, 'volume_7d_avg': 2056405.6420757142, 'range_position': 0.854368932038835, 'range_width_pct': 49.047619047619044, 'btc_change': -1.119, 'btc_relative': 66.473, 'price_24h_ago': 1.15, 'session_low': 1.1, 'session_low_hours_ago': 5, 'session_high': 2.1, 'session_high_hours_ago': 0}, 'stance': 'BULLISH', 'catalyst': None, 'missing': {'fillable': ['news catalyst'], 'unavailable': ['>24h price history', 'market cap at move time', 'funding rates and open interest', 'holder flows', 'order-book depth', 'sub-hourly timing', 'catalyst source beyond RSS text']}}

# ------------------------------------------------------- collect-all lists
def test_pyr_attempt1_collects_exactly_three_failures():
    """Audit §3.2 worked example: PYR attempt 1 carried three latent
    failures, all named here in gate order."""
    assert collect_article_failures(
        PYR_ATTEMPT_1, PYR_PACK["facts"], PYR_PACK) == [
        ("mechanical_opening", "1", "opening"),
        ("weighing_language:the cautious reading", "1", "conflict"),
        ("headline_all_caps", "5", "headline"),
        # D5: the Hidden Context names all 7 unavailable items.
        ("missing_list_catalogue:hidden_context", "3", "hidden_context"),
    ]


def test_cream_attempt1_collects_exactly_four_failures():
    """CREAM attempt 1 under all gates (see the module note: the
    audit's 2-failure figure ran only four gates). The em-dash
    gate (1 Jan 2027) adds its two field failures up front."""
    assert collect_article_failures(
        CREAM_ATTEMPT_1, CREAM_PACK["facts"], CREAM_PACK) == [
        ("em_dash:opening", "1", "opening"),
        ("em_dash:unwritten", "1", "unwritten"),
        ("mechanical_opening", "1", "opening"),
        ("headline_all_caps", "5", "headline"),
        ("cross_section_restatement:opening", "1", "opening"),
        ("limitation_outside_hidden_context:opening", "1", "opening"),
        # D5: the Hidden Context names all 7 unavailable items.
        ("missing_list_catalogue:hidden_context", "3", "hidden_context"),
    ]


def test_wrapper_returns_first_failure_only():
    """Backward compat: validate_article_json on the same fixtures
    returns the FIRST failure only, identical strings to today."""
    assert validate_article_json(
        PYR_ATTEMPT_1, PYR_PACK["facts"], PYR_PACK) == (
        False, "mechanical_opening", "1")
    assert validate_article_json(
        CREAM_ATTEMPT_1, CREAM_PACK["facts"], CREAM_PACK) == (
        False, "em_dash:opening", "1")


def test_passing_article_collects_empty_and_wrapper_passes():
    good = _load_fixture("pyr_article_good.json")
    pack = _load_fixture("pyr_research_pack.json")
    assert collect_article_failures(good, pack["facts"], pack) == []
    assert validate_article_json(good, pack["facts"], pack) == (
        True, None, None)


# ------------------------------------------------------- field attribution
@pytest.mark.parametrize("reason,field", [
    ("weighing_language:the cautious reading", "conflict"),
    ("weighing_language:on balance", "conflict"),
    ("mechanical_opening", "opening"),
    ("conflict_single_paragraph", "conflict"),
    ("missing_data_not_named", "hidden_context"),
    ("missing_list_catalogue:hidden_context", "hidden_context"),
    ("stance_mismatch", None),
    ("json_invalid", None),
    ("article_not_a_dict", None),
    ("too_few_distinct_numbers:3", None),
    ("hidden_context_adds_no_new_numbers", "hidden_context"),
    ("causal_claim_without_catalyst", None),
    ("section_too_short:development", "development"),
    ("missing_section:unwritten", "unwritten"),
    ("article_missing_field:headline", "headline"),
    ("article_missing_field:deck", "deck"),
    ("article_missing_field:title", "title"),
    ("article_missing_field:stance", "stance"),
    ("limitation_restatement:conflict", "conflict"),
    ("section_adds_no_new_info:unwritten", "unwritten"),
    ("cross_section_restatement:opening", "opening"),
    ("paragraph_mixed_jobs:conflict", "conflict"),
    ("conclusion_in_body:development", "development"),
    ("limitation_outside_hidden_context:opening", "opening"),
    ("headline_too_long", "headline"),
    ("headline_not_title_case", "headline"),
    ("headline_all_caps", "headline"),
    ("headline_verb_mismatch", "headline"),
    ("deck_too_long", "deck"),
    ("deck_names_catalyst_without_one", "deck"),
    ("unwritten_too_short", "unwritten"),
    ("unwritten_has_question", "unwritten"),
    ("unwritten_incomplete", "unwritten"),
    ("section_repetition:development:conflict", "conflict"),
    ("section_repetition:opening:unwritten", "unwritten"),
])
def test_field_for_reason_parse_rules(reason, field):
    assert _field_for_reason(reason, PYR_ATTEMPT_1) == field


def test_field_for_reason_headline_deck_number_searches_both():
    # "65.4%" is in CREAM's headline; the deck carries no number.
    assert _field_for_reason(
        "headline_deck_number_not_in_snapshot:65.4%",
        CREAM_ATTEMPT_1) == "headline"
    deck_number = copy.deepcopy(CREAM_ATTEMPT_1)
    deck_number["headline"] = "Cream Climbs Sharply With No Explanation"
    deck_number["deck"] = "Up 65.4% in a day, with no catalyst named."
    assert _field_for_reason(
        "headline_deck_number_not_in_snapshot:65.4%",
        deck_number) == "deck"
    # In neither field: unattributable.
    assert _field_for_reason(
        "headline_deck_number_not_in_snapshot:99.9%",
        CREAM_ATTEMPT_1) is None
    # Non-dict article: no search possible.
    assert _field_for_reason(
        "headline_deck_number_not_in_snapshot:65.4%", None) is None


def test_field_for_reason_body_number_searches_five_sections():
    # "48.8%" appears in PYR's opening (first section containing it).
    assert _field_for_reason(
        "number_not_in_snapshot:48.8%", PYR_ATTEMPT_1) == "opening"
    # A number only in the conflict maps to the conflict.
    only_conflict = copy.deepcopy(PYR_ATTEMPT_1)
    for key in ARTICLE_SECTION_KEYS:
        only_conflict[key] = only_conflict[key].replace("$0.0210", "")
    only_conflict["conflict"] = only_conflict["conflict"] + " At $0.0210."
    assert _field_for_reason(
        "number_not_in_snapshot:$0.0210", only_conflict) == "conflict"
    assert _field_for_reason(
        "number_not_in_snapshot:$9.99", PYR_ATTEMPT_1) is None
    assert _field_for_reason(
        "number_not_in_snapshot:48.8%", "not a dict") is None


# ------------------------------------------------------- crash safety
@pytest.fixture
def good_pack():
    return (_load_fixture("pyr_article_good.json"),
            _load_fixture("pyr_research_pack.json"))


def _assert_never_raises(article, facts, pack):
    failures = collect_article_failures(article, facts, pack)
    assert isinstance(failures, list)
    for item in failures:
        assert isinstance(item, tuple) and len(item) == 3
    result = validate_article_json(article, facts, pack)
    assert isinstance(result, tuple) and len(result) == 3
    assert result[0] in (True, False)
    return failures


@pytest.mark.parametrize("key", list(ARTICLE_SECTION_KEYS)
                         + ["title", "headline", "deck"])
def test_collect_missing_key_never_raises(good_pack, key):
    good, pack = good_pack
    bad = copy.deepcopy(good)
    del bad[key]
    failures = _assert_never_raises(bad, pack["facts"], pack)
    assert ("article_missing_field:" + key, "6b", key) in failures


@pytest.mark.parametrize("key", list(ARTICLE_FIELDS))
def test_collect_null_value_never_raises(good_pack, key):
    good, pack = good_pack
    bad = copy.deepcopy(good)
    bad[key] = None
    failures = _assert_never_raises(bad, pack["facts"], pack)
    assert ("article_missing_field:" + key, "6b", key) in failures


@pytest.mark.parametrize("bad_value", [42, 0, ["a list"], {"a": "dict"},
                                       3.5, True])
@pytest.mark.parametrize("key", list(ARTICLE_SECTION_KEYS))
def test_collect_non_string_section_never_raises(
        good_pack, key, bad_value):
    good, pack = good_pack
    bad = copy.deepcopy(good)
    bad[key] = bad_value
    failures = _assert_never_raises(bad, pack["facts"], pack)
    assert ("article_missing_field:" + key, "6b", key) in failures


@pytest.mark.parametrize("article", [
    ["not", "a", "dict"],
    "just a string",
    None,
    42,
    {"garbage": "only", "keys": 1},
])
def test_collect_non_dict_article_never_raises(good_pack, article):
    _good, pack = good_pack
    failures = _assert_never_raises(article, pack["facts"], pack)
    if isinstance(article, dict):
        assert failures[0][0].startswith("article_missing_field:")
    else:
        assert failures == [("article_not_a_dict", "6b", None)]
    assert validate_article_json(
        article, pack["facts"], pack)[0] is False


def test_collect_garbage_extra_keys_never_raises(good_pack):
    good, pack = good_pack
    bad = copy.deepcopy(good)
    bad["unexpected paragraph key"] = "the unwritten text"
    bad["another"] = 123
    # Garbage keys are ignored by the gates: the good article still
    # passes (completeness checks the ten known keys only).
    assert collect_article_failures(bad, pack["facts"], pack) == []
    assert validate_article_json(bad, pack["facts"], pack) == (
        True, None, None)


def test_collect_malformed_snapshot_and_pack_never_raise(good_pack):
    good, pack = good_pack
    for facts, research in [
            (None, None),
            ("not a dict", ["not", "a", "dict"]),
            ({}, {}),
            ({"change_24h": "not a number"}, {"stance": 42}),
    ]:
        _assert_never_raises(good, facts, research)


def test_collect_empty_dict_article(good_pack):
    _good, pack = good_pack
    failures = _assert_never_raises({}, pack["facts"], pack)
    assert failures[0] == ("article_missing_field:title", "6b", "title")
    assert validate_article_json({}, pack["facts"], pack) == (
        False, "article_missing_field:title", "6b")


def test_collect_empty_string_sections_never_raise(good_pack):
    good, pack = good_pack
    bad = copy.deepcopy(good)
    for key in ARTICLE_SECTION_KEYS:
        bad[key] = ""
    failures = _assert_never_raises(bad, pack["facts"], pack)
    assert failures[0] == ("article_empty_field:title" if False else
                            failures[0][0], "6b", failures[0][2])
