# tests/test_chronicles_r2_worker_a.py — Chronicles round 2, Worker A:
# banned weighing phrases (point 1) + headline all-caps ban
# (point 4). Long-form ONLY; short-form untouched.
"""Each banned weighing construction fails validation with the
distinct reason `weighing_language:<phrase>` (gate "1"); neutral
"reading" references still pass. Each v2 headline with an all-caps
verb fails gate 5 (`headline_all_caps`); the Title Case
equivalents pass."""
import copy
import json
from pathlib import Path

import pytest

from generators.json_validate import (
    _gate_banner_text,
    _gate_weighing,
    _has_all_caps_word,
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


# ------------------------------------------------------- weighing (point 1)
# One failing case per banned phrase: the sentence carries ONLY
# that construction, and the reason names it exactly.
WEIGHING_CASES = [
    ("reading is stronger",
     "The first reading is stronger, the second weaker."),
    ("the most supportive reading",
     "The most supportive reading is that the low held."),
    ("the cautious reading",
     "The cautious reading comes from the volume comparison."),
    ("on balance",
     "On balance, the range and volume point one way."),
    ("the stronger interpretation",
     "The stronger interpretation is that buyers stepped in."),
    ("the weaker reading",
     "The weaker reading is that sellers are spent."),
    ("the positive reading",
     "The positive reading is that volume backed the move."),
    ("the strongest positive",
     "The strongest positive interpretation is that this was "
     "asset-specific."),
    ("the strongest favorable",
     "The strongest favorable reading is that attention rose."),
    ("the more proportionate reading",
     "On the evidence, neutral is the more proportionate reading."),
    ("the more defensible reading",
     "With the token at its floor, bearish is the more defensible "
     "reading."),
    ("favor the bullish",
     "The range and volume favor the bullish stance."),
    ("favor the bearish",
     "The range and volume favor the bearish stance."),
    ("would count as stronger evidence",
     "Which would count as stronger evidence of a changed record: "
     "reclaiming the start, or sustained outperformance?"),
    ("stronger evidence of",
     "A recovery would be stronger evidence of demand returning."),
    # Owner's examples (published ENA article, 2 Dec — 5-part
    # refactor): hedging openers and balance framing.
    ("taken at face value",
     "Taken at face value, the stated change points one way."),
    ("the available data suggests",
     "The available data suggests the move was modest."),
    ("a restrained positive interpretation is therefore possible",
     "A restrained positive interpretation is therefore possible."),
    ("the evidence supports a neutral reading",
     "The evidence supports a neutral reading of the session."),
    ("this does not necessarily indicate",
     "This does not necessarily indicate a turn."),
    ("on one hand",
     "On one hand, volume was thin."),
    ("on the other hand",
     "On the other hand, price held its low."),
]


def _weighing_article(good, sentence):
    """`good` with a conflict that carries one weighing sentence
    (and nothing else weighing)."""
    article = copy.deepcopy(good)
    article["conflict"] = (
        "The token held above its session low into the close, and "
        "volume stayed below its seven-day average, so the selling "
        "may be exhausted rather than gathering pace. " + sentence +
        " The range works against a quick recovery: price must climb "
        "back through $0.0408 to undo even half the damage. No news "
        "catalyst was identified, and the pack also lacks >24h price "
        "history, funding rates and open interest, and holder flows.")
    return article


@pytest.mark.parametrize("phrase,sentence", WEIGHING_CASES)
def test_weighing_phrase_fails(good, pack, phrase, sentence):
    article = _weighing_article(good, sentence)
    assert _gate_weighing(article) == f"weighing_language:{phrase}"
    ok, reason, gate = validate_article_json(
        article, pack["facts"], pack)
    assert (ok, gate) == (False, "1")
    assert reason == f"weighing_language:{phrase}"


# The five v2 conflict paragraphs, verbatim from the v2 test
# articles — every one weighs the readings and must fail.
V2_CONFLICTS = {
    "pyr": (
        "The most supportive reading is that the session low was not "
        "the snapshot price: the token was still above $0.019 when "
        "recorded. That leaves a narrow basis for saying the selloff "
        "had at least paused at its most extreme observed point. The "
        "lower-than-average volume also means the decline was not "
        "accompanied by unusually high reported activity relative to "
        "the seven-day baseline. Neither observation, however, "
        "demonstrates that demand returned or that the fall has "
        "stabilized. The cautious reading is stronger: the token "
        "ended near the bottom of its range after a decline far "
        "larger than Bitcoin\u2019s, and the small rebound from the low "
        "does little to change that placement. The available record "
        "does not identify a cause. There is no catalyst source "
        "beyond RSS text, while funding rates and open interest, "
        "holder flows, and order-book depth are unavailable. A "
        "verified catalyst source, together with contemporaneous "
        "holder-flow and order-book data, could help distinguish an "
        "event-driven repricing from trading pressure; without those "
        "records, assigning a mechanism would be speculation. The "
        "bearish conclusion rests on the scale and relative "
        "performance of the decline, not on an assumed explanation."),
    "gala": (
        "The strongest positive interpretation is that this was an "
        "asset-specific advance rather than simple co-movement with "
        "the broader market: the token materially outperformed "
        "Bitcoin, and reported turnover was above its weekly norm. "
        "Those facts support the description of relative strength. "
        "They do not establish unusual conviction, however; the "
        "volume difference is modest, and no catalyst is identified "
        "in the record. The cautious reading is not that the move "
        "failed, but that its meaning remains unassigned. A price "
        "change and relative outperformance show what happened, not "
        "why it happened or whether the behavior has persistence."),
    "ssv": (
        "The positive reading is that the move has more support than "
        "price alone: 24-hour volume ran 2.76 times its 7-day "
        "average, and the token\u2019s 51.6% gain far exceeded BTC\u2019s "
        "0.5% advance. Those facts support a bullish interpretation "
        "of unusual strength and suggest the rise was accompanied by "
        "increased trading activity. Its position near the top of the "
        "range adds to that case. The counterweight is that this is "
        "still a short, sharp ascent with almost no time spent near "
        "the high in the available path. A strong endpoint is "
        "evidence of demand during the move, not confirmation that "
        "buyers will defend the new area or that a broader trend has "
        "formed. No news catalyst is named. The unavailable evidence "
        "includes price history beyond 24 hours, market cap at move "
        "time, funding rates and open interest, holder flows, "
        "order-book depth, sub-hourly timing, and a catalyst source "
        "beyond RSS text. Those specifics would help distinguish a "
        "durable repricing from a brief burst of activity; their "
        "absence is unresolved, not proof of weakness. On balance, "
        "the observed range and volume favor the bullish stance, "
        "while persistence remains the test."),
    "flat": (
        "The strongest positive reading is modest: the token is "
        "above its 24-hour starting price and sits near the upper "
        "portion of its observed range. Those facts support a small "
        "upward tilt in the session\u2019s path. They do not, by "
        "themselves, establish that the move has broader "
        "participation or staying power. The cautious reading comes "
        "from the volume comparison and the relative result against "
        "Bitcoin: activity was well below its seven-day average, and "
        "the token slightly lagged the broader reference move. "
        "Together, those details make a decisive repricing difficult "
        "to argue from this record. No news catalyst is identified, "
        "and a catalyst source beyond RSS text is unavailable. Also "
        "unavailable are price history beyond 24 hours, market cap "
        "at move time, funding rates and open interest, holder "
        "flows, order-book depth, and sub-hourly timing. Whether "
        "subdued volume reflects low broad participation or activity "
        "not captured by this summary remains unknown; order-book "
        "depth and holder flows would help distinguish those "
        "possibilities. On the evidence provided, neutral is the more "
        "proportionate reading: a small gain occurred, but its "
        "significance is not established."),
    "volt": (
        "The strongest favorable reading is that the listing "
        "coincided with a genuine increase in attention: reported "
        "volume at the news point was 1.8M. That establishes "
        "participation, not its direction; the listing is a plausible "
        "context for the activity, but the figures do not show that "
        "participants were accumulating the token. The reported price "
        "at the news point was $0.95, above the current snapshot, so "
        "it is not evidence of durable strength. The cautious "
        "reading is stronger because the token ended at the range "
        "floor while activity was elevated. One interpretation is "
        "that additional trading met enough selling pressure to leave "
        "price weak; it is not proof of the source or size of that "
        "pressure. The unresolved question is whether this reflected "
        "leveraged positioning or broader supply: funding rates and "
        "open interest, holder flows, and order-book depth would help "
        "distinguish those possibilities. Market cap at move time, "
        "sub-hourly timing, price history beyond 24 hours, and a "
        "catalyst source beyond RSS text are unavailable. The "
        "evidence supports a bearish outcome, not a confident causal "
        "account."),
}


@pytest.mark.parametrize("name", sorted(V2_CONFLICTS))
def test_v2_conflict_paragraph_fails(good, pack, name):
    """Each v2 test article's conflict, verbatim, fails the new
    gate — the weighing language is in the real articles, not just
    in synthetic sentences."""
    article = copy.deepcopy(good)
    article["conflict"] = V2_CONFLICTS[name]
    ok, reason, gate = validate_article_json(
        article, pack["facts"], pack)
    assert (ok, gate) == (False, "1")
    assert reason.startswith("weighing_language:")


# The bare word "reading" is NOT banned: neutral references to a
# read (including GALA's "this reading", which the gate must not
# false-positive on) still pass.
NEUTRAL_READING_SENTENCES = [
    "A verified catalyst directly linked to the move would overturn "
    "the unexplained part of this reading.",
    "The bearish reading stands on the scale of the decline.",
    "That is not a bearish verdict; it is a reason to keep the "
    "reading measured.",
    "Which would change the interpretation more: a verified cause, "
    "or continued relative strength?",
    "A recovery above the starting price would challenge the "
    "bearish reading.",
]


@pytest.mark.parametrize("sentence", NEUTRAL_READING_SENTENCES)
def test_neutral_reading_reference_passes(good, sentence):
    article = _weighing_article(good, sentence)
    assert _gate_weighing(article) is None


def test_rewritten_good_fixture_has_no_weighing_language(good):
    assert _gate_weighing(good) is None


# ------------------------------------------------------- headline (point 4)
@pytest.mark.parametrize("headline,expected", [
    # The three v2 shouting headlines fail.
    ("Token COLLAPSES Far Beyond Bitcoin\u2019s Move", True),
    ("The Token GAINS 5.1% Without an Identified Catalyst", True),
    ("The Token SLIDES Despite a Perpetual-Futures Listing", True),
    # The two clean v2 headlines pass.
    ("Surges at the Range Edge, but Durability Is Unproven", False),
    ("Edges Up on Quiet Volume", False),
    # The softened PYR headline passes.
    ("The Token Falls Far Beyond Bitcoin\u2019s Move", False),
    # Edge cases: spelled-out words, numbers and single letters
    # are fine; a ticker is an all-caps word too.
    ("Bitcoin Holds Its Range", False),
    ("A 5.1% Move With No Explanation", False),
    ("A Token Tests Its High", False),
    ("Token Falls, BTC Flat", True),
])
def test_headline_all_caps_word(headline, expected):
    assert _has_all_caps_word(headline) is expected


@pytest.mark.parametrize("headline", [
    "Token COLLAPSES Far Beyond Bitcoin\u2019s Move",
    "The Token GAINS 5.1% Without an Identified Catalyst",
    "The Token SLIDES Despite a Perpetual-Futures Listing",
])
def test_v2_shouting_headline_fails_gate_5(good, pack, headline):
    bad = copy.deepcopy(good)
    bad["headline"] = headline
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "5")
    assert reason == "headline_all_caps"


def test_softened_pyr_headline_passes_full_validation(good, pack):
    soft = copy.deepcopy(good)
    soft["headline"] = "The Token Falls Far Beyond Bitcoin\u2019s Move"
    assert validate_article_json(soft, pack["facts"], pack) == (
        True, None, None)


def test_clean_v2_headlines_pass_gate_5_with_matching_snapshot(good):
    """SSV/FLAT pass gate 5 outright when the snapshot matches
    their verb band (SURGES at +51.6%, EDGES UP at +0.4%) —
    the caps rule, not the verb band, is what they clear here."""
    ssv = copy.deepcopy(good)
    ssv["stance"] = "BULLISH"
    ssv["headline"] = "Surges at the Range Edge, but Durability Is Unproven"
    assert _gate_banner_text(ssv, {"change_24h": 51.6},
                             {"stance": "BULLISH"}) is None
    flat = copy.deepcopy(good)
    flat["stance"] = "NEUTRAL"
    flat["headline"] = "Edges Up on Quiet Volume"
    assert _gate_banner_text(flat, {"change_24h": 0.4},
                             {"stance": "NEUTRAL"}) is None


# ------------------------------------------------------- prompt (points 1+4)
def test_longform_prompt_forbids_weighing_language():
    from generators.post_generator import build_longform_prompt
    from tests.test_article_redesign import PYR_TOKEN

    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {})
    assert "let them stand" in prompt
    assert 'never label either side as "the X reading"' in prompt
    assert "never rank the interpretations against each other" in prompt
    assert 'never close with an "on balance" verdict' in prompt


def test_longform_prompt_headline_natural_title_case():
    from generators.post_generator import build_longform_prompt
    from tests.test_article_redesign import PYR_TOKEN

    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {})
    assert "natural Title Case" in prompt
    assert "never an ALL-CAPS word in the headline" in prompt
    assert "no sensational shouting" in prompt
    assert "ALL CAPS is also fine" not in prompt
    # The headline verb line (magnitude band) is unchanged: the
    # model still sees COLLAPSES, rendered in Title Case by the
    # rule above.
    assert "COLLAPSES" in prompt
