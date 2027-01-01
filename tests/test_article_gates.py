# tests/test_article_gates.py — article quality gates (spec §6, §8).
"""The PYR before-article MUST fail gates 1, 3, 4, 5, 6b (and the
literary gate — its opening is the killed skeleton); the fixed good
article MUST pass all gates. Number matcher, causal-claim scan,
HIDDEN CONTEXT-missing-list, mechanical-opening gate, and the
finish_reason=length retry (§6.6a)."""
import copy
import json
from pathlib import Path

import pytest

from generators.json_validate import (
    ARTICLE_SECTION_KEYS,
    _find_unmatched_article_numbers,
    _gate_differentiation,
    _gate_missing,
    _gate_repetition,
    _limitation_sentences,
    validate_article_json,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name):
    with open(FIXTURES / name) as f:
        return json.load(f)


@pytest.fixture
def good():
    return _load("pyr_article_good.json")


@pytest.fixture
def pack():
    return _load("pyr_research_pack.json")


# ------------------------------------------------------- the before-state
# RECONSTRUCTED, not verbatim: the verbatim PYR article text is not
# saved anywhere on disk (verified by grep — only the spec's quotes
# exist). Rebuilt from spec §0's measurements, re-keyed to the
# 5-part contract: OPENING is the old THESIS (122 words), DEVELOPMENT
# + HIDDEN CONTEXT split the old WHAT HAPPENED (79 + 68 = 147),
# CONFLICT the old BULL CASE (138), UNWRITTEN the cut 10-word
# CONCLUSION. The stance echo is BEARISH (the code-derived stance)
# so the fixture fails gates 1, 3, 4, 6b — and gate 5, since
# Chronicles r2 rejects its all-caps headline ("PYR COLLAPSES WITH
# NO EXPLANATION"); the old <post>-tag article never had a gate-5
# headline to pass — and the literary gate, since the opening is
# the killed skeleton.
PYR_BEFORE = {
    "title": "A Sharp Decline, With Too Little Context",
    "stance": "BEARISH",
    "opening": (
        "$PYR fell 48.8% to $0.0210 on $0.5M of volume. "
        "The decline is the dominant fact, and it cannot show whether the move reflects persistent selling or a single event. "
        "The volume figure does not, by itself, explain the move: there is no earlier volume figure, no measurement period, and no baseline against which volume can be called unusually high or low. "
        "No catalyst has been named, no timeframe has been established, and no forecast follows from one session. "
        "The distinction matters. "
        "Size is not explanation, and a large move without a baseline, without a timeframe, and without a catalyst leaves the cause and persistence of the decline unproven. "
        "No bullish case follows from these data, and no bearish signal is proven either."),
    "development": (
        "The token fell 48.8% to $0.0210, with $0.5M of volume behind the whole move. "
        "There is no measurement period for the decline, and no earlier volume figure establishes a baseline for the volume, so the volume cannot be called unusually high or low. "
        "The data cannot establish whether selling accelerated, whether the move was orderly, or whether it came as a single event. "
        "No timeframe bounds the session, no history frames the low, and no catalyst names the cause."),
    "hidden_context": (
        "The move is very large, but size is not explanation, and the distinction matters here as well: the figures describe what happened, not why it happened or what must happen next at all. "
        "Without a baseline, without a timeframe, and without a catalyst, the session cannot be read as a trend. "
        "Every figure shows the same move, and every reading shows the same missing timeframe, baseline, and catalyst."),
    "conflict": (
        "There is no strong bullish case in these data here. "
        "A bullish reading would need new evidence, and neither the volume figure nor the price level supplies it at all. "
        "The $0.5M volume gives no support, the price level gives no floor, and the 48.8% decline gives no completed move. "
        "No catalyst points upward, no baseline shows the selling spent, and no timeframe bounds the fall. "
        "The possibility of a bounce is a logical possibility rather than a bullish signal: it is neither present in the data nor supported by any figure here today. "
        "Without a catalyst, without a baseline, and without a history of recovery, the bull case stays a possibility, not a signal. "
        "A bounce would need a named catalyst, a visible baseline, and a measured timeframe, and none of those is present in the session."),
    "unwritten": "The available evidence is blunt but narrow: the token is",
    "invalidation": ("The read fails if price reclaims the session high "
                     "on volume above the session average."),
    "headline": "PYR COLLAPSES WITH NO EXPLANATION",
    "deck": "Half the value gone in a day, and the data cannot say why.",
}


def _body(article):
    return " ".join(article[k] for k in ARTICLE_SECTION_KEYS)


def test_pyr_before_measured_properties():
    """The reconstruction reproduces spec §0's measurements, re-keyed
    to the 5 parts (OPENING 122 / DEVELOPMENT 79 / HIDDEN CONTEXT 68
    / CONFLICT 138 / UNWRITTEN 10 words; 417 total)."""
    counts = {k: len(PYR_BEFORE[k].split()) for k in ARTICLE_SECTION_KEYS}
    assert counts == {
        "opening": 122, "development": 79, "hidden_context": 68,
        "conflict": 138, "unwritten": 10,
    }
    assert sum(counts.values()) == 417
    body = _body(PYR_BEFORE)
    assert body.count("$0.0210") == 2
    assert body.count("48.8%") == 3
    assert body.count("$0.5M") == 3
    assert body.lower().count("cannot") == 4
    assert "The distinction matters." in PYR_BEFORE["opening"]
    assert PYR_BEFORE["unwritten"] == (
        "The available evidence is blunt but narrow: the token is")
    # Limitation restatements, spec §0's theme in kind: the gate's
    # limitation-sentence detector finds 10 such sentences (7 outside
    # HIDDEN CONTEXT, far above the one-disclosure budget), and
    # OPENING alone carries 4.
    total_lim = sum(len(_limitation_sentences(PYR_BEFORE[k]))
                    for k in ARTICLE_SECTION_KEYS)
    assert total_lim == 10
    assert len(_limitation_sentences(PYR_BEFORE["opening"])) == 4
    assert len(_limitation_sentences(PYR_BEFORE["development"])) == 2
    assert len(_limitation_sentences(PYR_BEFORE["hidden_context"])) == 1


def test_pyr_before_fails_gates_1_3_4_5_6b(pack):
    ok, reason, gate = validate_article_json(
        PYR_BEFORE, pack["facts"], pack)
    assert ok is False
    assert gate == "6b"  # first failure: UNWRITTEN cut mid-sentence
    assert reason == "unwritten_too_short"
    assert _gate_repetition(PYR_BEFORE) is not None  # gate 1
    assert _gate_missing(PYR_BEFORE, pack) is not None  # gate 3
    assert _gate_differentiation(PYR_BEFORE) is not None  # gate 4
    # The literary gate also fails: the OPENING is the killed
    # skeleton ($SYMBOL + move + price/volume summary).
    from generators.json_validate import _gate_literary

    assert _gate_literary(PYR_BEFORE, pack["facts"]) == \
        "mechanical_opening"
    # Gate 2 passes: every number is real, no causal claim. Gate 5
    # fails on the all-caps headline alone (Chronicles r2:
    # headline_all_caps) — the stance echo and headline verb are
    # otherwise correct.
    from generators.json_validate import _gate_banner_text, _gate_unsupported

    assert _gate_unsupported(PYR_BEFORE, pack["facts"], pack) is None
    assert _gate_banner_text(PYR_BEFORE, pack["facts"], pack) == \
        "headline_all_caps"


# ------------------------------------------------------- the fixed article
def test_good_article_passes_all_gates(good, pack):
    ok, reason, gate = validate_article_json(good, pack["facts"], pack)
    assert (ok, reason, gate) == (True, None, None)


def test_good_article_section_bands_and_total(good):
    counts = {k: len(good[k].split()) for k in ARTICLE_SECTION_KEYS}
    # The prompt's part bands (Chronicles, 5-part contract): OPENING
    # 60-100, DEVELOPMENT 120-180, HIDDEN CONTEXT 100-160, CONFLICT
    # 120-180, UNWRITTEN 50-80.
    bands = {
        "opening": (60, 100), "development": (120, 180),
        "hidden_context": (100, 160), "conflict": (120, 180),
        "unwritten": (50, 80),
    }
    for key, (lo, hi) in bands.items():
        assert lo <= counts[key] <= hi, (key, counts[key])
    assert 450 <= sum(counts.values()) <= 700
    assert good["unwritten"].rstrip().endswith(".")
    assert "?" not in good["unwritten"]
    assert good["stance"] == "BEARISH"
    assert "BEARISH" in good["opening"] or "bearish" in good["opening"]
    assert len(good["headline"]) <= 90
    assert len(good["deck"]) <= 140


def test_good_article_numbers_capped_at_three_mentions(good):
    """Spec §9: each number appears at most 3x in the body."""
    body = _body(good)
    for num in ("$0.0210", "48.8%", "$0.5M", "$0.0190", "$0.0470",
                "$0.0408", "0.6x", "$833K", "133.3%", "1.7%"):
        assert body.count(num) <= 3, (num, body.count(num))
    # And the volume baseline, range position context, and
    # BTC-relative all appear (they are now in the research pack).
    assert "0.6x" in body
    assert "133.3%" in body
    assert "47.1 points" in body


def test_good_article_passes_validate_longform(good):
    """The text gate still validates the LABELLED form of the parts;
    the published (assembled) body carries no labels (v2)."""
    from generators.post_generator import (
        _assemble_article_body, _assemble_labelled_body)
    from generators.quality_gate import validate_longform

    body = _assemble_article_body(good)
    for label in ("THE OPENING", "THE DEVELOPMENT",
                  "THE HIDDEN CONTEXT", "THE UNWRITTEN CONFLICT",
                  "THE UNWRITTEN"):
        assert label.lower() not in body.lower(), label
    valid, _ = validate_longform(
        good["title"], _assemble_labelled_body(good), symbol="PYR")
    assert valid is True


# ------------------------------------------------------- number matcher
def test_unmatched_dollar_figure_fails_gate_2(good, pack):
    bad = copy.deepcopy(good)
    bad["opening"] = bad["opening"].replace("$0.0210", "$9.99", 1)
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "2"
    assert reason.startswith("number_not_in_snapshot")


def test_number_matcher_tolerances(good, pack):
    # 48.9% vs 48.8% (0.1 <= 0.15 pct) and $0.0212 vs $0.0210
    # (0.95% <= 2% rel) and 0.7x vs 0.6x (0.1 <= 0.15) all pass.
    ok = copy.deepcopy(good)
    ok["opening"] = ok["opening"].replace("48.8%", "48.9%", 1)
    ok["opening"] = ok["opening"].replace("$0.0210", "$0.0212", 1)
    ok["opening"] = ok["opening"].replace("0.6x", "0.7x", 1)
    assert validate_article_json(ok, pack["facts"], pack)[0] is True
    # Outside tolerance: 49.5% vs 48.8% (0.7 > 0.15) fails.
    bad = copy.deepcopy(good)
    bad["opening"] = bad["opening"].replace("48.8%", "49.5%", 1)
    assert validate_article_json(bad, pack["facts"], pack)[2] == "2"


def test_unmatched_numbers_helper_direct(pack):
    from generators.json_validate import _article_numbers

    numbers = _article_numbers(pack["facts"])
    assert _find_unmatched_article_numbers(
        "price $0.0210, down 48.8% on $0.5M", numbers) == []
    assert "$9.99" in _find_unmatched_article_numbers(
        "price $9.99", numbers)
    # Sign-insensitive percent: "fell 48.8%" matches a -48.8% move.
    assert _find_unmatched_article_numbers(
        "fell 48.8%", numbers) == []


def test_gate2_matches_derived_percents_from_vps_failures():
    """Gate 2 must accept the derived percents the prompt invites.

    VPS 28-29 Nov, attempt-2 articles that passed 6b and died at
    gate 2 (verbatim shapes from the VPS LLM cache): SAGA "81.8%
    up the 24-hour range" (range_position 0.818), ANIME "44.1% up
    from the low" (0.441), RIF "a 16.0% premium to the seven-day
    average" (volume_ratio 1.16). Before the fix all three were
    number_not_in_snapshot; the snapshot has no such percent key.
    """
    from generators.json_validate import _article_numbers

    saga = _article_numbers({"range_position": 0.818, "change_24h": 8.645})
    assert _find_unmatched_article_numbers(
        "price sits 81.8% up the 24-hour range", saga) == []
    anime = _article_numbers({"range_position": 0.441, "change_24h": 4.96})
    assert _find_unmatched_article_numbers(
        "roughly 44.1% up from the low", anime) == []
    rif = _article_numbers({"volume_ratio": 1.16, "change_24h": -18.789})
    assert _find_unmatched_article_numbers(
        "a 16.0% premium to the seven-day average", rif) == []
    # A genuinely wrong derived percent still fails gate 2.
    wrong_pos = _article_numbers(
        {"range_position": 0.5, "change_24h": 8.645})
    assert "81.8%" in _find_unmatched_article_numbers(
        "price sits 81.8% up the range", wrong_pos)
    wrong_vol = _article_numbers(
        {"volume_ratio": 2.0, "change_24h": -18.789})
    assert "16.0%" in _find_unmatched_article_numbers(
        "a 16.0% premium to the seven-day average", wrong_vol)


def test_gate2_range_position_percent_in_full_article(good, pack):
    """End to end: the good article plus a range-position percent
    still passes all gates (PYR pack range_position 0.0714)."""
    ok = copy.deepcopy(good)
    ok["hidden_context"] = ok["hidden_context"] + (
        " The token sits 7.1% up its 24-hour range.")
    assert validate_article_json(ok, pack["facts"], pack) == (True, None, None)


def test_gate2_matches_volume_ratio_percent():
    """Gate 2 must accept the volume ratio stated as a percent.

    FLAT v1 (first attempt) failed gate 2 on "30%" — volume ratio
    0.30 stated as a percent — because the validator knew
    range_position_pct + volume_premium_pct but not the volume-ratio
    percent. volume_ratio_pct (ratio * 100) is now matchable, like
    the other derived percents.
    """
    from generators.json_validate import _article_numbers

    flat = _article_numbers({"volume_ratio": 0.30, "change_24h": 0.4})
    assert flat["volume_ratio_pct"] == pytest.approx(30.0)
    assert _find_unmatched_article_numbers(
        "volume ran at 30% of its seven-day average", flat) == []
    # A genuinely wrong ratio percent still fails gate 2.
    assert "40%" in _find_unmatched_article_numbers(
        "volume ran at 40% of its seven-day average", flat)
    # The premium form still matches its own key (ratio 0.30 is a
    # 70% discount to the average).
    assert _find_unmatched_article_numbers(
        "volume ran 70.0% below its seven-day average", flat) == []


# ------------------------------------------------------- derived arithmetic
# Iter1 (zyel decision (b), 8 Dec 2026): a figure the model computed
# from pack numbers is accepted when it recomputes from the snapshot
# — difference of two pack figures, or one pack figure divided by
# another stated as a percent. The three concrete cases from the
# D1-D7 fixture run: BTC $2,335.24, CREAM 13%, COMP $16.76 million.
def test_gate2_accepts_derived_arithmetic_from_pack_numbers():
    """Positive cases: each of the three fixture figures passes
    gate 2 — a difference, a ratio as a percent, and a pack figure
    rounded and spelled out with its unit word."""
    from generators.json_validate import _article_numbers

    btc = _article_numbers({"price": 43663.35, "session_low": 41328.11,
                            "price_24h_ago": 51145.5,
                            "change_24h": -16.012})
    assert _find_unmatched_article_numbers(
        "From that low, the token recovered $2,335.24.", btc) == []
    assert _find_unmatched_article_numbers(
        "The last quote remained $7,482.15 below the opening "
        "reference.", btc) == []
    cream = _article_numbers({"volume_24h": 276098.07,
                              "volume_7d_avg": 2056405.64,
                              "change_24h": 65.354})
    assert _find_unmatched_article_numbers(
        "Turnover ran at 13% of its seven-day average.", cream) == []
    comp = _article_numbers({"volume_24h": 16762895.57,
                             "volume_7d_avg": 2626068.43,
                             "change_24h": -26.427})
    assert _find_unmatched_article_numbers(
        "Turnover reached $16.76 million, against a seven-day "
        "average of $2.63 million.", comp) == []


def test_gate2_accepts_btc_attempt2_development_verbatim():
    """The after-leg BTC attempt-2 Development — the draft that died
    on number_not_in_snapshot:$2,335.24 — passes gate 2 verbatim
    under the derived-arithmetic rule: both computed figures
    recompute (price minus session low; 24h-ago price minus price),
    and the spelled-out billions match the volumes."""
    from generators.json_validate import _article_numbers

    btc = _article_numbers(
        {"price": 43663.35, "change_24h": -16.012,
         "volume_24h": 7874495064.62, "high": 52194.0, "low": 40832.87,
         "volume_7d_avg": 3233742732.48, "range_position": 0.2491,
         "range_width_pct": 26.02, "btc_relative": 0.0,
         "price_24h_ago": 51145.5, "session_low": 41328.11,
         "session_high": 51145.5})
    development = (
        "Twenty-four hours before the snapshot, the token stood at "
        "$51,145.50. The session high was also $51,145.50, recorded "
        "23 hours ago, so the day offered no later rise above its "
        "starting mark. Price then moved lower; the session low "
        "arrived two hours ago at $41,328.11. From that low, the "
        "token recovered $2,335.24 and stood at $43,663.35 at the "
        "snapshot. That lift changed the immediate direction, but "
        "not the day's larger sequence: the last quote remained "
        "$7,482.15 below the opening reference, a 16.0% decline "
        "across the period. The low was recorded only two hours "
        "before the snapshot, leaving that late recovery as the "
        "final event in the path. The session ended off its bottom, "
        "though the climb had not restored even the level from "
        "which the day began.")
    assert _find_unmatched_article_numbers(development, btc) == []


def test_gate2_rejects_derived_looking_numbers_that_do_not_recompute():
    """Negative cases: a derived-looking number that matches no
    recomputation still fails; a number close to a recomputation
    but outside tolerance fails; a figure built from a number that
    is not in the pack (wrong operands) fails."""
    from generators.json_validate import _article_numbers

    btc = _article_numbers({"price": 43663.35, "session_low": 41328.11,
                            "price_24h_ago": 51145.5, "high": 52194.0,
                            "low": 40832.87, "change_24h": -16.012})
    # No pair of BTC pack figures differs by $5,000.00.
    assert "$5,000.00" in _find_unmatched_article_numbers(
        "The token recovered $5,000.00 from the low.", btc)
    # $2,400.00 is near the $2,335.24 recovery but 2.8% off —
    # outside the 1% derived tolerance.
    assert "$2,400.00" in _find_unmatched_article_numbers(
        "The token recovered $2,400.00 from the low.", btc)
    # $3,663.35 is 43,663.35 minus 40,000 — and 40,000 is not a
    # pack figure, so no recomputation matches it.
    assert "$3,663.35" in _find_unmatched_article_numbers(
        "The token recovered $3,663.35 from the low.", btc)
    cream = _article_numbers({"volume_24h": 276098.07,
                              "volume_7d_avg": 2056405.64,
                              "change_24h": 65.354})
    # 37% matches no volume ratio in the CREAM pack.
    assert "37%" in _find_unmatched_article_numbers(
        "Turnover ran at 37% of its seven-day average.", cream)
    # 14.5% is near the 13.43% ratio but 1.07pp off — outside the
    # 0.5pp derived tolerance.
    assert "14.5%" in _find_unmatched_article_numbers(
        "Turnover ran at 14.5% of its seven-day average.", cream)


def test_derived_figures_record_their_operands_as_cited():
    """The progression gate credits a derived citation to the two
    pack numbers it was computed from (a difference cites its
    minuend and subtrahend; a ratio cites its numerator and
    denominator); a non-recomputing figure cites nothing."""
    from generators.json_validate import (
        _article_numbers, _cited_number_keys)

    btc = _article_numbers({"price": 43663.35, "session_low": 41328.11,
                            "price_24h_ago": 51145.5,
                            "change_24h": -16.012})
    assert _cited_number_keys(
        "The token recovered $2,335.24.", btc) == {
        "price", "session_low"}
    cream = _article_numbers({"volume_24h": 276098.07,
                              "volume_7d_avg": 2056405.64,
                              "change_24h": 65.354})
    assert _cited_number_keys(
        "Turnover ran at 13% of its seven-day average.", cream) == {
        "volume", "volume_7d_avg"}
    assert _cited_number_keys(
        "Turnover ran at 37% of its seven-day average.", cream) == set()
    # Direct-first: $0.47M matches the PYR volume directly, so it
    # cites ONLY volume — not the operand keys of the coincidental
    # recomputation volume-minus-price, which is the same number
    # within 1% (the $0.021 subtrahend is negligible). Without this
    # rule the phantom 'price' citation tripped the cross-section
    # restatement check on the PYR fixed conflict.
    pyr = _article_numbers({"price": 0.021, "low": 0.019,
                            "volume_24h": 467346.74,
                            "volume_7d_avg": 562831.61,
                            "change_24h": -48.78})
    assert _cited_number_keys(
        "The $0.47M of volume shows the move was widely traded.",
        pyr) == {"volume"}


def test_longform_prompt_allows_derived_arithmetic_narrowly():
    """The prompt states the derived-arithmetic boundary the same
    way the validator enforces it: difference or ratio-as-percent
    only, recomputing from the pack — anything else computed is
    invented."""
    from generators.post_generator import build_longform_prompt

    token = {"symbol": "BTC", "price": 43663.35,
             "price_change_percent": -16.012}
    pack = {"symbol": "BTC", "facts": {"price": 43663.35},
            "stance": "BEARISH", "angle": "test",
            "missing": {"fillable": [], "unavailable": []}}
    prompt = build_longform_prompt(token, "LOSERS", {}, pack)
    assert ("exact arithmetic on pack numbers" in prompt
            and "difference of two pack figures" in prompt
            and "divided by another and stated as a percent" in prompt
            and "never compute from a number that is not in the pack"
            in prompt)


def test_number_repair_line_names_the_recomputation_rule():
    """The gate-2 repair line tells the model a rejected number must
    either be in the snapshot or recompute from it — the old line
    ("must come from the snapshot") would have told it to delete a
    correct derived figure."""
    from generators.post_generator import _field_block_instruction

    line = _field_block_instruction(
        "hidden_context", ["number_not_in_snapshot:$9.99"], {},
        {"symbol": "X"}, {"facts": {}})
    assert "does not recompute from snapshot numbers" in line
    assert "exact arithmetic on snapshot numbers" in line


# ------------------------------------------------------- causal claims
def test_causal_claim_without_catalyst_fails(good, pack):
    bad = copy.deepcopy(good)
    bad["conflict"] = bad["conflict"] + (
        " The slide was driven by a hack nobody reported.")
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "2"
    assert reason == "causal_claim_without_catalyst"


def test_causal_claim_with_named_catalyst_passes(good, pack):
    with_catalyst = copy.deepcopy(pack)
    with_catalyst["catalyst"] = {"text": "exchange hack reported"}
    ok = copy.deepcopy(good)
    ok["conflict"] = ok["conflict"] + (
        " The slide was triggered by the exchange hack reported.")
    assert validate_article_json(
        ok, with_catalyst["facts"], with_catalyst)[0] is True


# ------------------------------------------------------- deck catalyst
# reword (8 Dec 2026, zyel): the deck names the catalyst's claim in
# words, without any figure from it — the old
# deck_catalyst_not_verbatim branch is gone, so a paraphrase passes
# the banner gate. The kept half still fails: causal language with
# no catalyst in the pack. And gate 1 (headline/deck numbers) still
# blocks a deck that quotes catalyst figures.
def test_deck_paraphrased_catalyst_passes_banner_gate(good, pack):
    with_catalyst = copy.deepcopy(pack)
    with_catalyst["catalyst"] = {
        "text": "I called a $49,000 Bitcoin bottom. "
                "It fell below $42,000 (cryptoslate)"}
    paraphrase = copy.deepcopy(good)
    paraphrase["deck"] = (
        "The token fell sharply, driven by a bottom call that "
        "never held.")
    assert validate_article_json(
        paraphrase, with_catalyst["facts"], with_catalyst)[0] is True


def test_deck_causal_language_without_catalyst_still_fails(good, pack):
    bad = copy.deepcopy(good)
    bad["deck"] = (
        "The token fell sharply, driven by selling with no named "
        "cause.")
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "5"
    assert reason == "deck_names_catalyst_without_one"


def test_deck_quoting_catalyst_figure_still_fails(good, pack):
    with_catalyst = copy.deepcopy(pack)
    with_catalyst["catalyst"] = {
        "text": "I called a $49,000 Bitcoin bottom."}
    bad = copy.deepcopy(good)
    bad["deck"] = "The token fell after a $49,000 bottom call."
    ok, reason, gate = validate_article_json(
        bad, with_catalyst["facts"], with_catalyst)
    assert ok is False
    assert gate == "5"
    assert reason.startswith("headline_deck_number_not_in_snapshot")


# ------------------------------------------------------- missing data
def test_conflict_generic_fails_gate_3(good, pack):
    # HIDDEN CONTEXT + CONFLICT + UNWRITTEN name no missing item at
    # all (the good fixture's verbatim naming stripped from all
    # three — gate 3 reads Hidden Context only now).
    bad = copy.deepcopy(good)
    bad["hidden_context"] = (
        "Volume ran at 0.6x its seven-day average of $833K, a thin "
        "session by that measure. The range spans $0.0190 to $0.0470, "
        "a width of 133.3% of the current price, and the token sits "
        "7.1% up its 24-hour range.")
    bad["conflict"] = (
        "More data is needed before any view can be settled, and the "
        "read stays early without it. The evidence is thin and the "
        "picture is incomplete, so any view here is early.\n\nBoth readings "
        "stay possible until the tape gives a clearer signal, and the "
        "next session will show which side the buyers and sellers take. "
        "Until then the read is a description of damage, not a forecast, "
        "and the levels named above are the ones to watch.")
    bad["unwritten"] = (
        "The stance stays bearish: the token fell hard on below-average "
        "volume, far behind BTC and pinned near its session low, with no "
        "trigger explaining the selling. Watch the session-open level: a "
        "reclaim there on heavier volume would end the read, showing "
        "buyers absorbing the supply that pushed the token down. A market "
        "that falls this far without a reason is still waiting for one.")
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "3"
    assert reason == "missing_data_not_named"


def test_missing_named_in_hidden_context_passes(good, pack):
    from generators.json_validate import _gate_missing

    assert _gate_missing(good, pack) is None
    assert _gate_missing(PYR_BEFORE, pack) == "missing_data_not_named"
    # Naming only in CONFLICT fails now: gate 3 reads Hidden
    # Context only (the old gate checked conflict/last-word).
    conflict_only = copy.deepcopy(good)
    conflict_only["hidden_context"] = (
        "Volume ran at 0.6x its seven-day average of $833K, a thin "
        "session by that measure. The range spans $0.0190 to $0.0470, "
        "a width of 133.3% of the current price, and the token sits "
        "7.1% up its 24-hour range.")
    conflict_only["conflict"] = (
        "The bull reading starts at the low: price touched $0.0190 and "
        "closed above the session floor into the end of the day. Volume "
        "at 0.6x the average shows the decline came without a rush for "
        "the exits, so the selling may be exhausted rather than gathering "
        "pace. A slide this sharp often invites dip buyers once the tape "
        "steadies, and the first sign would be a higher hourly close "
        "after the steady slide.\n\nThe bear reading is the tape itself: a "
        "48.8% fall with the close near the session low puts sellers in "
        "charge, and few buyers stepped in to slow the slide, so the "
        "path of least resistance still points down. The range works "
        "against a quick recovery: price must climb back through "
        "$0.0408, the level where the session began, to undo even half "
        "the damage. The pack also lacks >24h price history, so the slide "
        "cannot be set against a longer trend.")
    assert _gate_missing(conflict_only, pack) == "missing_data_not_named"
    # Naming only in UNWRITTEN fails the same way.
    unwritten_only = copy.deepcopy(good)
    unwritten_only["hidden_context"] = conflict_only["hidden_context"]
    unwritten_only["unwritten"] = unwritten_only["unwritten"] + (
        " The pack still lacks >24h price history, so the slide sits "
        "alone in its session.")
    assert _gate_missing(unwritten_only, pack) == "missing_data_not_named"
    # And the full chain reports gate 3 for it.
    ok, reason, gate = validate_article_json(
        unwritten_only, pack["facts"], pack)
    assert (ok, gate) == (False, "3")
    assert reason == "missing_data_not_named"


# ------------------------------------------------------- ENA live regression
# The first published Chronicles article ($ENA, 2 Dec 08:33:25 WIB)
# read like "a repetitive market audit in literary costume": the
# +0.1% headline clashed with $0.1003 vs $0.1034 (-3.0%), and the
# discrepancy was restated in all six paragraphs. Its pack and
# published text were RECOVERED (not reconstructed) from Coarena's
# request records — tests/fixtures/ena_pack.json +
# ena_article_published.json (verbatim copies; provenance in
# test_chronicles_fixtures.py). The published article validates
# TRUE under the old gates and MUST fail the new ones.
def test_ena_published_article_fails_new_gates():
    from tests.test_chronicles_fixtures import (
        ena_pack, ena_published_article)
    from generators.json_validate import (
        _gate_repetition, _gate_weighing)

    pack = ena_pack()
    old = ena_published_article()
    # Structural first: the 4-part shape has no development key.
    ok, reason, gate = validate_article_json(old, pack["facts"], pack)
    assert (ok, gate) == (False, "6b")
    assert reason == "article_missing_field:development"
    # The weighing language the refactor bans is all over it.
    assert _gate_weighing(old) == "weighing_language:taken at face value"
    # And the discrepancy is disclosed outside Hidden Context —
    # the opening restates it first, so the budget fires there.
    assert _gate_repetition(old, pack["facts"]) == (
        "limitation_restatement:opening")


def test_weighing_gate_allows_the_same_evidence_hinge():
    """D4: the hinge — the same evidence supporting two readings,
    without ranking them — is the Conflict's argument, not weighing.
    All three allowed verb frames pass; a ranking still fails, and
    a ranking smuggled into the same sentence as a hinge is still
    caught (only the hinge clause is stripped, not the sentence)."""
    from generators.json_validate import _gate_weighing

    def article_with(conflict):
        return {
            "opening": "The token moved.",
            "development": "The token moved.",
            "hidden_context": "The token moved.",
            "conflict": conflict,
            "unwritten": "The token moved.",
        }

    assert _gate_weighing(article_with(
        "Both readings stop at the same thin volume, and neither "
        "can claim it.")) is None
    assert _gate_weighing(article_with(
        "The same thin volume supports two readings.")) is None
    assert _gate_weighing(article_with(
        "The same thin volume leaves both readings open.")) is None
    assert _gate_weighing(article_with(
        "The same thin volume leaves the two readings open.")) is None
    assert _gate_weighing(article_with(
        "Both readings turn on the same thin volume.")) is None
    # Rankings still fail.
    assert _gate_weighing(article_with(
        "On balance, the cautious reading is stronger.")).startswith(
        "weighing_language:")
    assert _gate_weighing(article_with(
        "The evidence supports a neutral reading.")) == (
        "weighing_language:the evidence supports a neutral reading")
    assert _gate_weighing(article_with(
        "The cautious reading is stronger.")) == (
        "weighing_language:reading is stronger")
    # A hinge sentence carrying a ranking is still caught.
    assert _gate_weighing(article_with(
        "Both readings stop at the same thin volume, and on balance "
        "the cautious reading is stronger.")).startswith(
        "weighing_language:")


def test_weighing_gate_catches_hyphenated_rankings():
    """Iter1: the COMP after-leg Conflict ranked with 'the
    better-supported account' and no gate caught it — the markers
    use spaces, the model used a hyphen. Hyphens are normalized
    before matching, so the hyphenated and spaced forms are caught
    alike, by the weighing gate and by the paragraph gate; the
    hinge still passes."""
    from generators.json_validate import (
        _gate_paragraph_jobs, _gate_weighing)

    def article_with(conflict):
        return {
            "opening": "The token moved.",
            "development": "The token moved.",
            "hidden_context": "The token moved.",
            "conflict": conflict,
            "unwritten": "The token moved.",
        }

    # The verbatim COMP sentence.
    comp = ("That combination makes the bearish stance the "
            "better-supported account of this session.")
    assert _gate_weighing(article_with(comp)) == (
        "weighing_language:better supported")
    # Two paragraphs, so the paragraph gate judges the marker
    # itself rather than the paragraph count.
    two_para = comp + "\n\nThe cautious case rests on the same figures."
    assert _gate_paragraph_jobs(article_with(two_para)) == (
        "conclusion_in_body:conflict")
    # Spaced form caught identically.
    assert _gate_weighing(article_with(comp.replace(
        "better-supported", "better supported"))) == (
        "weighing_language:better supported")
    # Other hyphenated ranking markers.
    assert _gate_weighing(article_with(
        "On-balance, the cautious reading is stronger.")).startswith(
        "weighing_language:")
    assert _gate_weighing(article_with(
        "The best-supported account is the bearish one.")) == (
        "weighing_language:best supported")
    assert _gate_weighing(article_with(
        "That is the more-defensible reading.")) == (
        "weighing_language:the more defensible reading")


def test_ena_new_article_passes_new_gates():
    """The re-test article (gpt-6-luna, 2 Dec 2026, attempt 1)
    passes every new gate from the same recovered pack — EXCEPT the
    D5 missing-list cap: its Hidden Context names all 7 unavailable
    items, so gate 3 now reports missing_list_catalogue. The
    article is a recovered verbatim record, so the text is NOT
    trimmed to fit the new rule; the test records the one failure
    instead. The discrepancy is disclosed in exactly one sentence,
    in Hidden Context; the only other disclosure sentence there
    names the missing catalyst."""
    import re

    from tests.test_chronicles_fixtures import ena_new_article, ena_pack
    from generators.json_validate import _disclosure_sentences
    from generators.post_generator import _assemble_labelled_body
    from generators.quality_gate import validate_longform

    pack = ena_pack()
    new = ena_new_article()
    # Em-dash gate (1 Jan 2027) also reports this verbatim
    # article: its opening carries an em dash, first in gate
    # order, ahead of the D5 catalogue failure.
    assert validate_article_json(new, pack["facts"], pack) == (
        False, "em_dash:opening", "1")
    title = re.sub(r"\$([A-Z]+)", r"\1", new["title"]).strip()
    ok, reason = validate_longform(
        title, _assemble_labelled_body(new), symbol="ENA")
    assert not ok and reason.startswith("em_dash")
    counts = {k: len(_disclosure_sentences(new[k]))
              for k in ARTICLE_SECTION_KEYS}
    assert counts == {"opening": 0, "development": 0,
                      "hidden_context": 2, "conflict": 0,
                      "unwritten": 0}
    assert "do not reconcile" in _disclosure_sentences(
        new["hidden_context"])[0]
    total = sum(len(new[k].split()) for k in ARTICLE_SECTION_KEYS)
    assert 450 <= total <= 700


def test_missing_gate_passes_vacuously_for_empty_list(good, pack):
    """An empty missing list passes vacuously (nothing to name).
    NOTE: the old gate FAILED an empty list — the loop never
    matched and it returned missing_data_not_named. The vacuous
    pass is the 5-part fix, recorded here."""
    from generators.json_validate import _gate_missing

    empty_pack = copy.deepcopy(pack)
    empty_pack["missing"] = {"fillable": [], "unavailable": []}
    assert _gate_missing(good, empty_pack) is None


def test_missing_list_catalogue_cap(good, pack):
    """D5: Hidden Context names at most 2 UNAVAILABLE missing
    items — more is a catalogue. Fillable items are exempt: the
    good fixture names 2 unavailable + the fillable news catalyst
    and passes. The catalogue failure attributes to Hidden Context
    so a repair round can fix it."""
    from generators.json_validate import _field_for_reason, _gate_missing

    assert _gate_missing(good, pack) is None
    three = copy.deepcopy(good)
    three["hidden_context"] = three["hidden_context"] + (
        " Order-book depth is also unavailable.")
    assert _gate_missing(three, pack) == (
        "missing_list_catalogue:hidden_context")
    assert _field_for_reason(
        "missing_list_catalogue:hidden_context", three) == "hidden_context"
    # Exactly 2 unavailable + the fillable catalyst passes (the
    # good fixture itself); 0 named still fails the >= 1 rule.
    none_named = copy.deepcopy(good)
    none_named["hidden_context"] = (
        "Volume totaled half a million dollars against a 7-day "
        "daily average of $833K, a ratio of 0.6x.")
    assert _gate_missing(none_named, pack) == "missing_data_not_named"
    # A flat-list pack (no fillable/unavailable split) keeps the
    # old >= 1 behaviour with no cap applied.
    flat_pack = copy.deepcopy(pack)
    flat_pack["missing"] = ["news catalyst", ">24h price history",
                            "market cap at move time",
                            "funding rates and open interest"]
    assert _gate_missing(three, flat_pack) is None


# ------------------------------------------------------- headline / stance
def test_headline_verb_wrong_band_fails_gate_5(good, pack):
    bad = copy.deepcopy(good)
    # Title Case on purpose: an all-caps headline would fail the
    # caps check first (headline_all_caps) and never reach the verb
    # band this test pins.
    bad["headline"] = "Pyr Dips 48.8% With No Explanation"
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "5"
    assert reason == "headline_verb_mismatch"


def test_stance_mismatch_fails_gate_5(good, pack):
    bad = copy.deepcopy(good)
    bad["stance"] = "BULLISH"
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "5"
    assert reason == "stance_mismatch"


def test_headline_too_long_fails_gate_5(good, pack):
    bad = copy.deepcopy(good)
    bad["headline"] = "PYR COLLAPSES 48.8% " + "AND KEEPS FALLING " * 6
    assert len(bad["headline"]) > 90
    assert validate_article_json(bad, pack["facts"], pack)[2] == "5"


def test_headline_title_case_gate():
    """Chronicles v2 (Worker C): the v1 SSV banner headline rendered
    lowercase ("surges at the range edge"). A headline must be Title
    Case (or ALL CAPS, the existing fixture style) — gate 5 rejects
    a lowercase one so it can never render. NOTE (Chronicles r2):
    ALL CAPS still passes THIS case check; the shouting itself is
    rejected by the separate all-caps check (headline_all_caps),
    so a Title Case headline with an all-caps verb fails gate 5
    even though _is_title_case_headline returns True for it."""
    from generators.json_validate import _is_title_case_headline

    # The v1 SSV headline, verbatim.
    assert _is_title_case_headline("surges at the range edge") is False
    assert _is_title_case_headline("The Token Collapses Far Beyond "
                                   "Bitcoin\u2019s Decline") is True
    assert _is_title_case_headline(
        "PYR COLLAPSES 48.8% WITH NO EXPLANATION") is True
    # Minor words may stay lowercase mid-headline; the first word
    # must still be capitalized.
    assert _is_title_case_headline("Surges at the Range Edge") is True
    assert _is_title_case_headline("At the Range Edge") is True
    # Sentence case fails: non-minor words must be capitalized.
    assert _is_title_case_headline(
        "PYR collapses 48.8% with no explanation") is False
    assert _is_title_case_headline("the token collapses") is False


def test_headline_lowercase_fails_gate_5(good, pack):
    from generators.json_validate import _gate_banner_text

    bad = copy.deepcopy(good)
    bad["headline"] = "surges at the range edge"
    assert _gate_banner_text(bad, pack["facts"], pack) == (
        "headline_not_title_case")
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "5")
    assert reason == "headline_not_title_case"


# ------------------------------------------------------- part minimums
def test_missing_part_rejected(good, pack):
    bad = copy.deepcopy(good)
    del bad["conflict"]
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "6b"
    assert reason == "article_missing_field:conflict"


def test_unwritten_minimums(good, pack):
    # 24 words: too short (gate 6b, the 25-word floor).
    bad = copy.deepcopy(good)
    bad["unwritten"] = (
        "The stance stays bearish: the token fell hard on thin volume, "
        "far behind BTC and pinned near its low. Watch the open level "
        "now.")
    assert len(bad["unwritten"].split()) == 24
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "6b")
    assert reason == "unwritten_too_short"
    # 25 words, ending without terminal punctuation: incomplete.
    bad["unwritten"] = (
        "The stance stays bearish: the token fell on thin volume, far "
        "behind BTC and pinned near its low, with no trigger named so "
        "watch now")
    assert len(bad["unwritten"].split()) == 25
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "6b")
    assert reason == "unwritten_incomplete"


def test_opening_below_30_words_fails_gate_4(good, pack):
    bad = copy.deepcopy(good)
    bad["opening"] = (
        "Some sessions end with a story. This one ends with a hole "
        "where the story should be. The stance is bearish here.")
    assert len(bad["opening"].split()) == 22
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "4")
    assert reason == "section_too_short:opening"


# ------------------------------------------------------- literary gate
def test_mechanical_opening_cases():
    from generators.quality_gate import is_mechanical_opening

    killed = ("$PYR collapsed 48.8% to $0.0210, a bearish session that "
              "erased nearly half the token's value in a single day. "
              "Volume of $0.5M ran at 0.6x the 7-day average.")
    assert is_mechanical_opening(killed, "PYR") is True
    # Price-first sentence, no cashtag lead.
    price_first = ("Price fell 48.8% to $0.0210 in a single session, "
                   "with volume of $0.5M behind the move.")
    assert is_mechanical_opening(price_first, "PYR") is True
    # Volume-first sentence.
    volume_first = ("Volume of $0.5M pushed the token down 48.8% in "
                    "a day of steady selling.")
    assert is_mechanical_opening(volume_first, "PYR") is True
    # A move with no figure is not a summary.
    assert is_mechanical_opening(
        "A token that halved in a day usually has a story; this one "
        "does not yet.", "PYR") is False
    # A literary opening passes.
    literary = ("Some sessions end with a story the tape can tell on "
                "its own. This one ends with a hole where the story "
                "should be.")
    assert is_mechanical_opening(literary, "PYR") is False


def test_mechanical_opening_fails_literary_gate(good, pack):
    bad = copy.deepcopy(good)
    bad["opening"] = (
        "$PYR collapsed 48.8% to $0.0210, a bearish session that erased "
        "nearly half the token's value in a single day. Volume of $0.5M "
        "ran at 0.6x the 7-day average, so the selling arrived on "
        "below-normal participation rather than a panic rush. The token "
        "now trades near its session low of $0.0190, 47.1 points behind "
        "BTC, and the tape gives buyers no foothold yet. The stance is "
        "bearish until price reclaims the levels it lost.")
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "1"
    assert reason == "mechanical_opening"


# ------------------------------------------------------- repetition (5 parts)
def test_repetition_across_five_parts(good, pack):
    # CONFLICT that only restates DEVELOPMENT trips gate 1.
    bad = copy.deepcopy(good)
    bad["conflict"] = bad["development"]
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "1"
    assert reason == "section_repetition:development:conflict"


def test_limitation_home_is_hidden_context(good, pack):
    # Four limitation sentences in OPENING alone trip gate 1: the
    # disclosure budget allows limitation sentences in Hidden
    # Context only.
    from generators.json_validate import _gate_repetition

    bad = copy.deepcopy(good)
    bad["opening"] = (
        "Some sessions end with a story the tape can tell on its own. "
        "There is no timeframe for the move, no price history beyond one "
        "session, and no catalyst to name the cause. No baseline shows "
        "the selling spent, and no forecast follows from one session. "
        "Without a baseline, without a timeframe, and without a catalyst, "
        "the session cannot be read as a trend. The stance is bearish: "
        "the tape shows sellers in control and buyers absent, and nothing "
        "in the pack gives the decline a floor. What follows is the tape "
        "as it printed, both readings it supports, and the one condition "
        "that would change the read.")
    assert len(_limitation_sentences(bad["opening"])) >= 3
    assert _gate_repetition(bad) == "limitation_restatement:opening"


def test_one_disclosure_rule(good, pack):
    """The one-disclosure rule (5-part refactor): a disclosure in
    Hidden Context passes; the same disclosure repeated in Conflict
    or Unwritten fails."""
    from generators.json_validate import _gate_repetition

    # Baseline: the good fixture discloses once, in Hidden Context.
    assert _gate_repetition(good, pack["facts"]) is None
    disclosure = (" No news catalyst was identified in the feeds, and "
                  "the pack also lacks >24h price history.")
    # Repeated in CONFLICT fails — even though the words differ
    # from the Hidden Context sentence, the disclosure budget
    # allows exactly one home section.
    in_conflict = copy.deepcopy(good)
    in_conflict["conflict"] = (
        in_conflict["conflict"] + disclosure)
    assert _gate_repetition(in_conflict, pack["facts"]) == (
        "limitation_restatement:conflict")
    # Repeated in UNWRITTEN fails the same way.
    in_unwritten = copy.deepcopy(good)
    in_unwritten["unwritten"] = (
        in_unwritten["unwritten"] + disclosure)
    assert _gate_repetition(in_unwritten, pack["facts"]) == (
        "limitation_restatement:unwritten")


def test_cross_section_restatement_reworded(good, pack):
    """A reworded restatement still cites the same snapshot keys:
    a negated sentence in Conflict re-citing >= 2 keys the Hidden
    Context disclosure cites fails, even though the sentence
    detector does not flag it as a disclosure sentence."""
    from generators.json_validate import _gate_repetition

    # Hidden Context disclosure cites price + price_24h_ago: add a
    # numbered disclosure sentence there, then restate it in
    # Conflict with different words and no topic word.
    art = copy.deepcopy(good)
    art["hidden_context"] = art["hidden_context"] + (
        " The listed $0.0408 from a day ago sits above the current "
        "$0.0210, and the two do not reconcile.")
    assert _gate_repetition(art, pack["facts"]) is None
    art["conflict"] = art["conflict"] + (
        " The $0.0210 close did not match the $0.0408 level from the "
        "day before, and the gap was not small.")
    assert _gate_repetition(art, pack["facts"]) == (
        "cross_section_restatement:conflict")


def test_disclosure_budget_caps_hidden_context(good, pack):
    """Three disclosure sentences in Hidden Context itself fail:
    the disclosure is stated once, proportionally."""
    from generators.json_validate import _gate_repetition

    bad = copy.deepcopy(good)
    bad["hidden_context"] = bad["hidden_context"] + (
        " No catalyst was named for the move, and no timeframe bounds "
        "the session. No baseline shows the selling spent, and no "
        "forecast follows from one session.")
    assert _gate_repetition(bad, pack["facts"]) == (
        "limitation_restatement:hidden_context")


def test_differentiation_new_words(good, pack):
    # UNWRITTEN that only repeats earlier parts adds no new words.
    bad = copy.deepcopy(good)
    bad["unwritten"] = (
        "The stance stays bearish: the token fell 48.8% to $0.0210 on "
        "below-average volume, far behind BTC and pinned near its "
        "session low, with sellers in control and buyers absent and "
        "the decline printed hour after hour.")
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "4"
    assert reason == "section_adds_no_new_info:unwritten"


# ------------------------------------------------------- progression (v2)
# The progression gate (gate 1 family): numbers must move forward,
# not circle. Calibration fixtures — the v1 PYR Chronicles article
# (version B, verbatim from
# ~/workspace/your_files/sq-alpha-chronicles-test-pyr.md, re-keyed
# to the 5-part contract: the chronicle split into DEVELOPMENT
# (chronological path) + HIDDEN CONTEXT (volume / BTC-relative /
# missing data), the conflict split into bullish + bearish
# paragraphs, LAST WORD renamed UNWRITTEN) MUST pass; a
# deliberately repetitive article that rides the same three
# numbers through all five parts MUST fail, even though synonym
# swaps keep its word-overlap Jaccard below the old gate's cap.
PYR_B = {
    "title": "An Idiosyncratic Collapse With Little Confirmation",
    "stance": "BEARISH",
    "opening": (
        "$PYR\u2019s collapse presents an anomaly: the token\u2019s damage "
        "is far more severe than the broader market\u2019s decline can "
        "readily explain. That divergence puts the focus on a "
        "token-specific repricing, not merely a rough session shared "
        "across crypto. Yet an unusually sharp move does not explain "
        "itself. The evidence establishes that the token has been hit "
        "hard and is sitting near the bottom of its observed range; it "
        "does not establish why the selling began or whether it has run "
        "its course. The central tension is between obvious relative "
        "weakness and an incomplete account of its cause."),
    "development": (
        "Twenty-four hours earlier, the token was at $0.0408. Its "
        "session high of $0.047 came 20 hours ago; its session low of "
        "$0.019 followed 17 hours later, three hours ago. The current "
        "price is $0.021, placing it just 7.1% of the way up from the "
        "low across the observed $0.019\u2013$0.047 range. The path "
        "therefore records a steep retreat from the high, with little "
        "distance recovered from the low so far. The snapshot closes "
        "the session near the low, though volume below its recent "
        "average does not, by itself, tell whether selling pressure "
        "is continuing or fading."),
    "hidden_context": (
        "Reported 24-hour volume was 500,000, compared with a "
        "seven-day average of 833,333, or 0.60 times that average. "
        "The token fell 48.8% over the period while Bitcoin declined "
        "1.7%, leaving the token behind by 47.1 percentage points. "
        "That is not a close tandem move: the token\u2019s weakness was "
        "distinctly more pronounced.\n\n"
        "A token-specific event is one possible explanation, but the "
        "research names no news catalyst; the catalyst source beyond "
        "RSS text and market cap at move time are unavailable. Those "
        "details could help distinguish a brief dislocation from "
        "persistent pressure, but their absence is not evidence for "
        "either outcome."),
    "conflict": (
        "The token\u2019s current price is above its session low and "
        "reported volume was below its seven-day average. Those facts "
        "leave open the possibility of a sharp repricing without "
        "evidence here of expanding participation. They do not "
        "demonstrate a recovery, but they argue against treating the "
        "observed decline alone as proof that pressure is still "
        "accelerating.\n\n"
        "Against that, the token\u2019s fall dwarfed Bitcoin\u2019s, and "
        "its position remains close to the bottom of the session "
        "range. The divergence is a concrete sign of relative "
        "weakness, while sub-average volume does not erase the scale "
        "of the repricing."),
    "unwritten": (
        "The bearish read remains in place unless a verified news "
        "catalyst, sourced beyond the RSS text, shows that the "
        "repricing was temporary and event-specific. That is the single "
        "missing trigger that would overturn this interpretation; a "
        "dramatic chart alone cannot supply it. Markets often move "
        "before explanations arrive, but the distance between movement "
        "and conviction is where a careful reading has to pause."),
    "invalidation": (
        "The read fails if a verified news catalyst, sourced beyond "
        "the RSS text, shows the repricing was temporary and "
        "event-specific."),
    "headline": "The Token Collapses Far Beyond Bitcoin\u2019s Decline",
    "deck": ("A near-bottom range position and a sharp divergence from "
             "Bitcoin frame the bearish read."),
}

# Same three numbers (48.8%, $0.0210, $0.5M) as the main material
# of all five parts, reworded per part (synonym swaps keep the
# word-overlap Jaccard below the old gate's cap), no new facts.
# The missing-data sentence lives in Hidden Context now (its old
# home, the conflict, would trip the one-disclosure rule).
PYR_REPETITIVE = {
    "title": "A Collapse Told Four Times",
    "stance": "BEARISH",
    "opening": (
        "Some sessions end with a story the tape can tell on its own. "
        "This one ends with a hole where the story should be, and the "
        "hole is the story. The tape shows a token that lost 48.8% of "
        "its value in a day, closing at $0.0210 after $0.5M changed "
        "hands. A collapse of that size, to that price, on that "
        "turnover, is the session in miniature. The stance is bearish: "
        "sellers controlled the tape from the open, buyers never "
        "appeared, and the close at $0.0210 confirms the damage the "
        "48.8% figure already described."),
    "development": (
        "The session began with the token holding value, then the "
        "selling arrived and did not let up. By the close the token had "
        "surrendered 48.8%, printing $0.0210 as the session's final "
        "mark on $0.5M of volume. Hour after hour the same picture "
        "repeated: a price sliding toward $0.0210, a decline deepening "
        "toward 48.8%, and turnover of $0.5M recording each step down. "
        "The day's arc is a straight line from the open to $0.0210, a "
        "48.8% descent measured in $0.5M of trading, with no hour that "
        "broke the pattern or hinted at a turn."),
    "hidden_context": (
        "The pack also lacks >24h price history, so the slide cannot "
        "be set against a longer trend. The three numbers are the "
        "whole context here: a 48.8% move, a $0.0210 close, and $0.5M "
        "of turnover behind them, with nothing else in the record to "
        "set them against."),
    "conflict": (
        "The constructive case looks at the same tape and finds a "
        "possible floor: a token down 48.8% to $0.0210 on $0.5M of "
        "volume has already absorbed a severe repricing, and severe "
        "repricings sometimes exhaust themselves. The cautious case "
        "answers with the same figures: 48.8% lower at $0.0210, on "
        "$0.5M of turnover, is damage, not a bottom, and a market that "
        "falls that far on that volume has shown sellers in command. "
        "Both readings argue from the identical three numbers, and "
        "neither can add a fourth: the 48.8% move, the $0.0210 close, "
        "and the $0.5M behind them are the whole case, for and against."),
    "unwritten": (
        "The bearish read stands: the token fell 48.8% to $0.0210 on "
        "$0.5M of volume, and nothing in the session argues against that "
        "damage. Watch the $0.0210 level: a reclaim of it on heavier "
        "volume would end the read. Until then the 48.8% decline and "
        "the $0.5M behind it are the story, and the story has not "
        "changed."),
    "invalidation": (
        "The read fails if the token reclaims its session high on "
        "expanding participation."),
    "headline": "Pyr Collapses 48.8% With No Explanation",
    "deck": ("Half the value gone in a day, on below-average volume, "
            "with sellers in control into the close."),
}


def test_progression_gate_pyr_b_passes(pack):
    """Calibration (pass side): the v1 PYR Chronicles article
    (version B) cites 9 distinct snapshot numbers — its
    development introduces 7 the opening did not cite, its hidden
    context adds 2 more (change, BTC change; "47.1 percentage
    points" cites no key — the percent matcher needs a "%") — and
    the full validation with it."""
    from generators.json_validate import (
        _article_numbers, _cited_number_keys, _gate_progression)

    numbers = _article_numbers(pack["facts"])
    assert _cited_number_keys(PYR_B["development"], numbers) == {
        "high", "low", "price", "price_24h_ago", "range_position_pct",
        "session_high", "session_low"}
    assert _cited_number_keys(PYR_B["hidden_context"], numbers) == {
        "btc_change", "change"}
    assert _cited_number_keys(PYR_B["opening"], numbers) == set()
    assert _gate_progression(PYR_B, pack["facts"]) is None
    assert validate_article_json(PYR_B, pack["facts"], pack) == (
        True, None, None)


def test_progression_gate_repetitive_fails(pack):
    """Calibration (fail side): the same three numbers in all five
    parts, no new facts. The old Jaccard gate does NOT catch it
    (synonym swaps keep every pair below 0.45); the progression gate
    must fail it at full validation, gate 1, on the distinct floor
    (3 cited, 5 required)."""
    from generators.json_validate import _gate_progression

    assert _gate_repetition(PYR_REPETITIVE) is None
    assert _gate_progression(PYR_REPETITIVE, pack["facts"]) == (
        "too_few_distinct_numbers:3")
    ok, reason, gate = validate_article_json(
        PYR_REPETITIVE, pack["facts"], pack)
    assert (ok, gate) == (False, "1")
    assert reason == "too_few_distinct_numbers:3"


def test_progression_gate_anchor_number_in_all_parts_passes(pack):
    """Regression: the pyr_chronicle_good fixture cites its session
    low in all five parts (a legitimate anchor: opening mentions it,
    development charts it, hidden context positions it, conflict
    argues from it, unwritten watches it) while citing 13 distinct
    numbers overall. A per-number spread cap would false-positive
    on it, so the gate judges thinness, not recurrence."""
    from generators.json_validate import (
        _article_numbers, _cited_number_keys, _gate_progression)

    good = _load("pyr_chronicle_good.json")
    numbers = _article_numbers(pack["facts"])
    cited = {k: _cited_number_keys(good[k], numbers)
             for k in ARTICLE_SECTION_KEYS}
    assert "low" in cited["opening"] and "low" in cited["development"]
    assert "low" in cited["hidden_context"]
    assert "low" in cited["conflict"] and "low" in cited["unwritten"]
    assert len(set().union(*cited.values())) == 13
    assert _gate_progression(good, pack["facts"]) is None


def test_progression_gate_distinct_count_and_hidden_context(pack):
    """The other two sub-rules, pinned directly: (a) an article
    citing only 4 distinct numbers fails the distinct floor even
    when no number spans all five parts; (b) an article that clears
    the floor but whose hidden context adds nothing new fails the
    hidden-context rule."""
    from generators.json_validate import _gate_progression

    thin = {
        "opening": "The token fell 48.8% to $0.0210 on $0.5M of volume.",
        "development": ("The token opened at $0.0408, then fell 48.8% to "
                        "$0.0210 on $0.5M of volume."),
        "hidden_context": "Volume was $0.5M.",
        "conflict": "The 48.8% fall is the whole story here.",
        "unwritten": "The token closed at $0.0210.",
    }
    assert _gate_progression(thin, pack["facts"]) == (
        "too_few_distinct_numbers:4")
    restated_hidden_context = {
        "opening": ("The token fell 48.8% to $0.0210 on $0.5M of volume, "
                    "low $0.0190 high $0.0470."),
        "development": ("The token fell 48.8% to $0.0210 on $0.5M of "
                        "volume, low $0.0190 high $0.0470, hour after "
                        "hour."),
        "hidden_context": ("The token fell 48.8% to $0.0210 on $0.5M of "
                           "volume, low $0.0190 high $0.0470, and the "
                           "range stayed wide."),
        "conflict": "The 48.8% fall is the whole story here.",
        "unwritten": "The token closed at $0.0210.",
    }
    assert _gate_progression(restated_hidden_context, pack["facts"]) == (
        "hidden_context_adds_no_new_numbers")


def test_progression_gate_scales_down_for_thin_snapshot():
    """A snapshot carrying only two numbers can never demand five:
    the floors scale to what the pack makes citable."""
    from generators.json_validate import _gate_progression

    thin_facts = {"price": 0.021, "change_24h": -48.8}
    article = {
        "opening": "The token fell 48.8% to $0.0210.",
        "development": "The token fell 48.8% to $0.0210.",
        "hidden_context": "The token fell 48.8% to $0.0210.",
        "conflict": "The 48.8% fall is the whole story here.",
        "unwritten": "The token closed at $0.0210.",
    }
    assert _gate_progression(article, thin_facts) is None
    one_number = dict(article)
    one_number["opening"] = "The token fell 48.8%."
    one_number["development"] = "The token fell hard all session."
    one_number["hidden_context"] = "The token fell hard all session."
    one_number["conflict"] = "The fall is the whole story here."
    one_number["unwritten"] = "The token closed lower."
    assert _gate_progression(one_number, thin_facts) == (
        "too_few_distinct_numbers:1")


# ------------------------------------------------------- §6.6a length retry
# NOTE (Chronicles): these two tests exercise generate_longform's
# retry mechanics with a 5-part article. The §6 gates are stubbed
# here — the tests verify the retry prompts and the retry budget,
# not the gates.
def _chronicle_good():
    return _load("pyr_chronicle_good.json")


def _stub_chronicle_gates(monkeypatch, pg):
    monkeypatch.setattr(
        pg, "validate_longform",
        lambda title, content, symbol=None: (
            (True, content) if content else (False, "Empty content")))
    monkeypatch.setattr(pg, "collect_article_failures",
                        lambda a, f, p: [])
    monkeypatch.setattr(pg, "lead_is_unique",
                        lambda t, s, path=None: (True, None))
    monkeypatch.setattr(pg, "record_article_lead",
                        lambda t, s, path=None: None)


def test_generate_longform_retries_on_finish_reason_length(monkeypatch):
    import json

    import generators.post_generator as pg

    good = _chronicle_good()
    token = {"symbol": "PYR", "price": 0.0210, "price_change_percent": -48.8,
             "high_24h": 0.0470, "low_24h": 0.0190,
             "volume_24h": 500_000, "range_position": 0.07}
    # The good fixture cites volume_ratio / BTC-relative / path facts,
    # so the pack needs a real snapshot, not token-only facts.
    from schedulers.snapshot import CardSnapshot

    closes = [
        0.0408, 0.0420, 0.0445, 0.0470, 0.0455, 0.0430, 0.0410, 0.0390,
        0.0375, 0.0360, 0.0340, 0.0325, 0.0310, 0.0295, 0.0280, 0.0265,
        0.0250, 0.0235, 0.0220, 0.0215, 0.0190, 0.0195, 0.0205, 0.0210,
    ]
    snapshot = CardSnapshot(
        token=dict(token, btc_change_24h=-1.7), closes=closes,
        volume_7d_avg=833333.33, btc_change=-1.7)
    calls = {"n": 0, "prompts": [], "max_tokens": []}

    def fake_generate(prompt, system_prompt=None, category=None,
                      max_tokens=None, **kw):
        calls["n"] += 1
        calls["prompts"].append(prompt)
        calls["max_tokens"].append(max_tokens)
        # First reply is cut by length even though it parses; the
        # second completes.
        pg.llm.last_call_meta = {
            "provider": "test", "model": "test-model",
            "finish_reason": "length" if calls["n"] == 1 else "stop"}
        return json.dumps(good)

    monkeypatch.setattr(pg, "generate", fake_generate)
    monkeypatch.setattr(pg, "is_similar_to_recent", lambda c: False)
    monkeypatch.setattr(pg, "add_to_recent", lambda c: None)
    _stub_chronicle_gates(monkeypatch, pg)

    result = pg.generate_longform(token, "LOSERS", {}, snapshot=snapshot)
    assert result is not None
    assert calls["n"] == 2
    assert "500 words max" in calls["prompts"][1]
    assert "keeping all 10 JSON keys" in calls["prompts"][1]
    # The long-form call carries the raised budget (3500 -> 6000,
    # 29 Nov: truncated VPS replies prove 3500 is just short).
    assert calls["max_tokens"] == [6000, 6000]


def test_generate_longform_retry_keeps_full_length(monkeypatch):
    """A DEVELOPMENT failure retries at the SAME length, naming the floor.

    VPS 28-29 Nov shape: attempt 1 is a SAGA-style article whose
    DEVELOPMENT runs 24 words (under the 30-word minimum); attempt 2
    is the full good article. The old "Fix ONLY that" retry shrank
    the whole article on LAYER/DODO/TFUEL (THESIS 44->25 words),
    failing a minimum attempt 1 had passed — so the retry must
    demand the full length and name the 30-word floor.
    """
    import json

    import generators.post_generator as pg

    from config import LONGFORM_TARGET_WORDS

    good = _chronicle_good()
    token = {"symbol": "PYR", "price": 0.0210, "price_change_percent": -48.8,
             "high_24h": 0.0470, "low_24h": 0.0190,
             "volume_24h": 500_000, "range_position": 0.07}
    from schedulers.snapshot import CardSnapshot

    closes = [
        0.0408, 0.0420, 0.0445, 0.0470, 0.0455, 0.0430, 0.0410, 0.0390,
        0.0375, 0.0360, 0.0340, 0.0325, 0.0310, 0.0295, 0.0280, 0.0265,
        0.0250, 0.0235, 0.0220, 0.0215, 0.0190, 0.0195, 0.0205, 0.0210,
    ]
    snapshot = CardSnapshot(
        token=dict(token, btc_change_24h=-1.7), closes=closes,
        volume_7d_avg=833333.33, btc_change=-1.7)
    short_chronicle = copy.deepcopy(good)
    short_chronicle["development"] = (
        "The volume ratio of 2.495 signals heightened interest that "
        "often precedes further upside, implying that current demand "
        "could sustain the recent price appreciation well.")
    assert len(short_chronicle["development"].split()) == 24
    calls = {"n": 0, "prompts": []}

    def fake_generate(prompt, system_prompt=None, category=None,
                      max_tokens=None, **kw):
        calls["n"] += 1
        calls["prompts"].append(prompt)
        pg.llm.last_call_meta = {
            "provider": "test", "model": "test-model",
            "finish_reason": "stop"}
        return json.dumps(short_chronicle if calls["n"] == 1 else good)

    def gate(title, content, symbol=None):
        if not content:
            return False, "Empty content"
        part = content.split("THE DEVELOPMENT\n\n")[1].split(
            "\n\nTHE HIDDEN CONTEXT")[0]
        if len(part.split()) < 30:
            return False, "THE DEVELOPMENT too short"
        return True, content

    monkeypatch.setattr(pg, "generate", fake_generate)
    monkeypatch.setattr(pg, "is_similar_to_recent", lambda c: False)
    monkeypatch.setattr(pg, "add_to_recent", lambda c: None)
    monkeypatch.setattr(pg, "validate_longform", gate)
    monkeypatch.setattr(pg, "collect_article_failures",
                        lambda a, f, p: [])
    monkeypatch.setattr(pg, "lead_is_unique",
                        lambda t, s, path=None: (True, None))
    monkeypatch.setattr(pg, "record_article_lead",
                        lambda t, s, path=None: None)

    result = pg.generate_longform(token, "LOSERS", {}, snapshot=snapshot)
    assert result is not None
    assert calls["n"] == 2
    retry = calls["prompts"][1]
    assert "THE DEVELOPMENT too short" in retry
    assert "SAME length" in retry
    assert "at least 30 words" in retry
    lo, hi = LONGFORM_TARGET_WORDS
    assert f"{lo}-{hi} words total" in retry
