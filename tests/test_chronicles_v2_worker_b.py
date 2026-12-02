# tests/test_chronicles_v2_worker_b.py — Chronicles round 2,
# Worker B: one job per paragraph (point 2) + the Unwritten as an
# impression, never a question (point 3). Long-form ONLY; short-form
# prompts and gates are untouched.
import copy
import json
from pathlib import Path

from generators.json_validate import (
    _gate_paragraph_jobs, validate_article_json)

FIXTURES = Path(__file__).parent / "fixtures"


def _load_good():
    with open(FIXTURES / "pyr_article_good.json") as f:
        good = json.load(f)
    with open(FIXTURES / "pyr_research_pack.json") as f:
        pack = json.load(f)
    return good, pack



# ------------------------------------------------------- point 2 fixtures
# The real PYR v2 conflict paragraph (from the v2 test
# article): interpretation + missing data + a bearish
# conclusion in ONE ~184-word paragraph.
PYR_CONFLICT_REAL = """The most supportive reading is that the session low was not the snapshot price: the token was still above $0.019 when recorded. That leaves a narrow basis for saying the selloff had at least paused at its most extreme observed point. The lower-than-average volume also means the decline was not accompanied by unusually high reported activity relative to the seven-day baseline. Neither observation, however, demonstrates that demand returned or that the fall has stabilized. The cautious reading is stronger: the token ended near the bottom of its range after a decline far larger than Bitcoin’s, and the small rebound from the low does little to change that placement. The available record does not identify a cause. There is no catalyst source beyond RSS text, while funding rates and open interest, holder flows, and order-book depth are unavailable. A verified catalyst source, together with contemporaneous holder-flow and order-book data, could help distinguish an event-driven repricing from trading pressure; without those records, assigning a mechanism would be speculation. The bearish conclusion rests on the scale and relative performance of the decline, not on an assumed explanation."""


# The same material rewritten to the 5-part contract: the bullish
# case in its own paragraph, the bearish case in its own, the
# verdict sentence removed — a conclusion lives only in THE
# UNWRITTEN — and the missing-data material moved to Hidden
# Context, the single home for limitations.
PYR_CONFLICT_REWRITTEN = """The session low was not the snapshot price: the token was still above $0.019 when recorded. That leaves a narrow basis for saying the selloff had at least paused at its most extreme observed point. The lower-than-average volume also means the decline was not accompanied by unusually high reported activity relative to the seven-day baseline. Neither observation, however, demonstrates that demand returned or that the fall has stabilized.

Against that, the token ended near the bottom of its range after a decline far larger than Bitcoin’s, and the small rebound from the low does little to change that placement. The scale of the decline and its distance from the market’s move leave the cautious case intact, and the tape gives no sign of buyers stepping in at size."""


# The real GALA v2 conflict: the passing shape — one
# paragraph weighing the readings, a second naming what
# the record cannot establish.
GALA_CONFLICT_REAL = """The strongest positive interpretation is that this was an asset-specific advance rather than simple co-movement with the broader market: the token materially outperformed Bitcoin, and reported turnover was above its weekly norm. Those facts support the description of relative strength. They do not establish unusual conviction, however; the volume difference is modest, and no catalyst is identified in the record. The cautious reading is not that the move failed, but that its meaning remains unassigned. A price change and relative outperformance show what happened, not why it happened or whether the behavior has persistence.

The unresolved evidence is concrete. Price history beyond 24 hours would show whether this is exceptional or part of a longer pattern; market cap at move time would put its scale in context. Funding rates and open interest, holder flows, and order-book depth could distinguish positioning and participation effects. Sub-hourly timing and a catalyst source beyond RSS text could test whether an identifiable event preceded the advance. Until those records are available, claiming a cause would be speculation, while treating missing evidence as weakness would be equally unsupported. The neutral read fits because the advance is verified and its explanation is not."""


# The five real v2 chronicle paragraphs (opening and
# last word excluded): none may trip the paragraph gate.
CHRONICLES_REAL = {
    "PYR": """Twenty-four hours ago, the token was priced at $0.0408. Its session high, $0.047, came 20 hours ago; the session low, $0.019, arrived 3 hours ago. At the snapshot, the price stood at $0.021, only 7.1% of the way up from the low across the 24-hour range. The sequence records a steep drop from the starting price, a brief higher point, then a low late in the window, with the token still close to that low at the snapshot. Reported 24-hour volume was 500,000, against a seven-day average of 833,333, or 0.60 times that average. Bitcoin fell 1.7% over the same period while the token fell 48.8%. That comparison makes the token’s decline an outlier, rather than a move explained by the broad market’s direction. The path establishes severity and relative weakness, but not what initiated the drop or whether the low marks a turning point.""",
    "GALA": """At the start of the measured window, the token was at $0.001332. The session low was recorded 23 hours ago at the same price, so the low coincides with the reported 24-hour starting point. The sequence then reached a session high of $0.001412 five hours ago. At the snapshot, price was $0.0014, placing it 85.0% of the way from the 24-hour low to the high. This is a range-position measure, not a claim that price advanced in a straight line or held at the high. Reported 24-hour volume was 0.60M against a seven-day average of 0.55M, a modestly higher reading. Over the same period, Bitcoin gained 0.5%, while the token gained 5.1%, a 4.6 percentage-point outperformance. The sequence is clear at its endpoints: the token began at the low, later printed a higher high, and stood near the upper portion of the range at the snapshot. The listed high came before the snapshot.""",
    "SSV": """Twenty-four hours earlier, the token was at $1.53; the session low was also $1.53, recorded 23 hours ago. The next marked point was the $2.35 session high, reached two hours ago. At the snapshot, price stands at $2.32, up 51.6% from the $1.53 starting point. This sequence places the token at 96.3% of its 24-hour range, so most of the measured range lies beneath the current price rather than above it. The range spans $1.53 to $2.35, equivalent to 35.3% of the $2.32 current price. Trading volume over 24 hours was 5.8M, against a 7-day average of 2.1M, or 2.76 times that baseline. BTC gained 0.5% over the same 24-hour comparison; the token outperformed it by 51.1 percentage points. The high occurred only two hours before the snapshot, leaving little time for the near-high finish to establish persistence. Chronologically, this is a sharp rise from the session floor, a near-high snapshot, and activity notably above its recent average—not evidence of what happened before the available window or after this reading.""",
    "FLAT": """Twenty-four hours earlier, the token was at $0.04183. It reached the session low of $0.04178 twenty-two hours ago, then climbed to the session high of $0.04205 three hours ago; the snapshot price is $0.042. That places the token at 81.5% of its 24-hour range, closer to the high than the low, though still within a narrow observed interval. The token’s 24-hour change is 0.4%. Activity was $45,000 in volume, compared with a seven-day average of $150,000, or 0.30 of that baseline. Bitcoin rose 0.5% over the same period, leaving the token behind by 0.1 percentage point. The sequence shows a mild upward path inside the day, not a large displacement from its starting point.""",
    "VOLT": """Twenty-four hours ago, the token was $0.966, also the session high, recorded 23 hours ago. It then registered the session low of $0.85 at the current snapshot, a 12.0% decline from the 24-hour starting price. The current reading sits at 0.0% of the 24-hour range: no recovery from the low is reflected in this snapshot. The range width is 13.6% relative to the current price of $0.85. Over the same 24-hour window, volume was 3.4M, against a 7-day average of 1.2M, or 2.83 times that baseline. Bitcoin fell 1.0%, while the token fell 12.0%, an 11.0-percentage-point underperformance. The path therefore records elevated activity alongside a price that weakened to its lowest recorded point, rather than a stronger range position.""",
}



# ------------------------------------------------------- point 2: gate
def test_paragraph_gate_rejects_real_pyr_conflict():
    """The real PYR v2 conflict packs interpretation, missing-data
    material and a verdict into one paragraph: limitation markers
    ("does not identify", "unavailable") + a conclusion marker
    ("conclusion rests") in the same paragraph."""
    good, pack = _load_good()
    bad = copy.deepcopy(good)
    bad["conflict"] = PYR_CONFLICT_REAL
    # The paragraph gate itself, isolated: the real text also trips the
    # weighing gate first in the full chain (it contains "reading is
    # stronger"), so the full-chain reason is the weighing one.
    assert _gate_paragraph_jobs(bad) == "paragraph_mixed_jobs:conflict"
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "1")
    assert reason == "weighing_language:reading is stronger"


def test_paragraph_gate_rejects_single_paragraph_conflict():
    """A one-paragraph conflict cannot have split the missing-data
    material out, even when it carries no verdict marker: collapsing
    the good fixture's two paragraphs fails on the count rule."""
    good, pack = _load_good()
    bad = copy.deepcopy(good)
    bad["conflict"] = " ".join(
        p.strip() for p in good["conflict"].split("\n\n"))
    assert len(bad["conflict"].split()) == len(good["conflict"].split())
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "1")
    assert reason == "conflict_single_paragraph"


def test_paragraph_gate_rejects_verdict_in_conflict():
    """A verdict marker with no limitation marker in the same
    paragraph is still a failure: the conclusion lives only in THE
    UNWRITTEN, never inside the conflict."""
    good, pack = _load_good()
    bad = copy.deepcopy(good)
    first, second = bad["conflict"].split("\n\n")
    # NOTE: "On balance" would trip the weighing gate first; use a
    # conclusion marker that is not a weighing phrase, so the paragraph
    # gate is what rejects it.
    bad["conflict"] = (first + " The bearish conclusion rests on the "
                       "scale of the decline.\n\n" + second)
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "1")
    assert reason == "conclusion_in_body:conflict"


def test_paragraph_gate_rejects_verdict_in_development():
    """The same rule for the development: a verdict marker there fails
    even though the development carries no limitation marker."""
    good, pack = _load_good()
    bad = copy.deepcopy(good)
    bad["development"] += (" The bearish conclusion rests on the scale "
                           "of the decline.")
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert (ok, gate) == (False, "1")
    assert reason == "conclusion_in_body:development"


def test_paragraph_gate_passes_rewritten_pyr_conflict():
    """The rewritten PYR conflict — bullish case in one paragraph,
    bearish case in its own, no verdict in either, missing data
    moved to Hidden Context — passes the full gate chain, not just
    the paragraph gate."""
    good, pack = _load_good()
    fixed = copy.deepcopy(good)
    fixed["conflict"] = PYR_CONFLICT_REWRITTEN
    assert validate_article_json(
        fixed, pack["facts"], pack) == (True, None, None)


def test_paragraph_gate_passes_real_chronicles():
    """No false positives on the good material: every real v2
    chronicle paragraph passes the paragraph gate against a known
    good two-paragraph conflict."""
    good, _ = _load_good()
    for name, chronicle in CHRONICLES_REAL.items():
        article = {"development": chronicle, "conflict": good["conflict"]}
        assert _gate_paragraph_jobs(article) is None, name


def test_paragraph_gate_rejects_real_gala_conflict():
    """The real GALA v2 conflict — the old passing shape — fails
    the 5-part paragraph gate: its first paragraph names what the
    record cannot establish ("no catalyst is identified"), and
    limitation markers are confined to Hidden Context now. The
    GALA fixture itself was re-cut to the new contract (missing
    data moved to Hidden Context, conflict split bull/bear)."""
    good, _ = _load_good()
    article = {"development": good["development"],
               "conflict": GALA_CONFLICT_REAL}
    assert _gate_paragraph_jobs(article) == (
        "limitation_outside_hidden_context:conflict")


def test_good_fixtures_pass_paragraph_gate():
    """The three good fixtures were re-cut to the new contract (each
    conflict split into bullish + bearish paragraphs, missing data
    moved to Hidden Context); they all clear the paragraph gate."""
    for name in ("pyr_chronicle_good.json", "pyr_article_good.json",
                 "chronicles_gala_article_good.json"):
        with open(FIXTURES / name) as f:
            article = json.load(f)
        assert _gate_paragraph_jobs(article) is None, name
        assert len(article["conflict"].split("\n\n")) == 2, name


# ------------------------------------------------------- point 3 fixtures
# The five real v2 Unwritten closes: every one ends with a
# question, so every one fails the new close rule.
UNWRITTEN_REAL = {
    "PYR": """The central tension remains: the token’s collapse is clear in the record, while its cause and any durable response are not. A recovery above the 24-hour starting price, paired with sustained outperformance of Bitcoin, would challenge the bearish reading; a brief move above the session low does not yet do that. Which would count as stronger evidence of a changed record: reclaiming the starting price, or sustained outperformance of Bitcoin?""",
    "GALA": """The advance is meaningful precisely because its direction and relative performance are observable while its cause is not. That is enough to call the move an anomaly, but not enough to assign it a durable narrative. A verified catalyst directly linked to the move would overturn the unexplained part of this reading; absent that, the record stays neutral rather than becoming a forecast. Which would change the interpretation more: a verified cause, or continued relative strength?""",
    "SSV": """That leaves the central tension intact: the token has demonstrated force at the range edge, not durability beyond a single observed session. The bullish case would be weakened if the advance unwinds back to the session low; a near-high snapshot alone cannot certify acceptance. The next meaningful evidence is not another description of the surge, but whether price can remain elevated as time passes. Would a return to $1.53 be enough to call this read wrong?""",
    "FLAT": """The token’s session records a positive result without the activity that would make it persuasive as a larger change in direction. That is not a bearish verdict; it is a reason to keep the reading measured. A sustained move beyond the observed range, accompanied by volume above its seven-day average, would challenge that interpretation. Would that combination be enough to turn this quiet gain into evidence of a meaningful shift?""",
    "VOLT": """The listing left a record of activity, but not evidence that the activity supported price. With the token at its range floor, bearish is the more defensible reading, though the reason for the weakness remains unresolved. A sustained recovery above the reported listing-time price would challenge that view. Would holding above $0.95 as volume cools be enough to overturn the bearish read?""",
}


# The same closes rewritten as impressions: the question
# dropped, the rest kept (one impression sentence added
# where the drop left the close under 50 words).
UNWRITTEN_IMPRESSION = {
    "PYR": """The central tension remains: the token’s collapse is clear in the record, while its cause and any durable response are not. A recovery above the 24-hour starting price, paired with sustained outperformance of Bitcoin, would challenge the bearish reading; a brief move above the session low does not yet do that. The record, for now, reads as damage without an explanation.""",
    "GALA": """The advance is meaningful precisely because its direction and relative performance are observable while its cause is not. That is enough to call the move an anomaly, but not enough to assign it a durable narrative. A verified catalyst directly linked to the move would overturn the unexplained part of this reading; absent that, the record stays neutral rather than becoming a forecast.""",
    "SSV": """That leaves the central tension intact: the token has demonstrated force at the range edge, not durability beyond a single observed session. The bullish case would be weakened if the advance unwinds back to the session low; a near-high snapshot alone cannot certify acceptance. The next meaningful evidence is not another description of the surge, but whether price can remain elevated as time passes.""",
    "FLAT": """The token’s session records a positive result without the activity that would make it persuasive as a larger change in direction. That is not a bearish verdict; it is a reason to keep the reading measured. A sustained move beyond the observed range, accompanied by volume above its seven-day average, would challenge that interpretation. The tape stays quiet, and the reading stays measured.""",
    "VOLT": """The listing left a record of activity, but not evidence that the activity supported price. With the token at its range floor, bearish is the more defensible reading, though the reason for the weakness remains unresolved. A sustained recovery above the reported listing-time price would challenge that view. The listing changed the tape's plumbing, not its direction, and the close at the floor is the fact the reading rests on.""",
}



# ------------------------------------------------------- point 3: gate
def test_unwritten_questions_fail_completeness():
    """All five v2 Unwritten closes end with a question: each fails
    the tightened completeness gate with unwritten_has_question."""
    from generators.json_validate import _gate_completeness

    good, _ = _load_good()
    for name, unwritten in UNWRITTEN_REAL.items():
        assert unwritten.rstrip().endswith("?"), name
        bad = copy.deepcopy(good)
        bad["unwritten"] = unwritten
        assert _gate_completeness(bad) == "unwritten_has_question", name


def test_unwritten_impression_closes_pass_completeness():
    """The rewritten impression closes — period ending, no "?"
    anywhere — pass the completeness gate."""
    from generators.json_validate import _gate_completeness

    good, _ = _load_good()
    for name, unwritten in UNWRITTEN_IMPRESSION.items():
        assert unwritten.rstrip().endswith("."), name
        assert "?" not in unwritten, name
        fixed = copy.deepcopy(good)
        fixed["unwritten"] = unwritten
        assert _gate_completeness(fixed) is None, name


def test_unwritten_impression_close_passes_full_validation():
    """The rewritten PYR close passes the full gate chain in the
    good article — the close rule does not break a good article."""
    good, pack = _load_good()
    fixed = copy.deepcopy(good)
    fixed["unwritten"] = UNWRITTEN_IMPRESSION["PYR"]
    assert 50 <= len(fixed["unwritten"].split()) <= 80
    assert validate_article_json(
        fixed, pack["facts"], pack) == (True, None, None)


def test_unwritten_exclamation_and_mid_question_fail():
    """An "!" ending is not a period close, and a "?" anywhere in
    THE UNWRITTEN fails even when the close itself is a period."""
    from generators.json_validate import _gate_completeness

    good, _ = _load_good()
    bad = copy.deepcopy(good)
    bad["unwritten"] = bad["unwritten"].rstrip()[:-1] + "!"
    assert _gate_completeness(bad) == "unwritten_incomplete"
    bad = copy.deepcopy(good)
    bad["unwritten"] = ("Would this hold? " + bad["unwritten"])
    assert bad["unwritten"].rstrip().endswith(".")
    assert _gate_completeness(bad) == "unwritten_has_question"


def test_short_form_question_behavior_unchanged():
    """Long-form's retired question rule must not leak into
    short-form: a pulse post still ends with a closing question by
    prompt and by gate."""
    from generators.post_generator import build_prompt
    from generators.quality_gate import validate_mode_post

    token = {"symbol": "XYZ", "price": 1.50,
             "price_change_percent": 5.0, "volume_24h": 1_000_000,
             "range_position": 0.5}
    prompt = build_prompt(token, "GAINERS", mode="pulse")
    assert "ONE specific discussion question" in prompt
    good = ("$XYZ climbed +5.0% to $1.50 on $1.0M of volume.\n"
            "No catalyst in sight — so who is buying?\n\n"
            "The tape stayed firm after the move, buyers still active "
            "into the close. $XYZ at $1.50 — bounce or lower low first?")
    assert validate_mode_post(good, "XYZ", "pulse") == (True, "")
    no_q = good.rsplit("?", 1)[0] + "."
    assert validate_mode_post(no_q, "XYZ", "pulse") == (
        False, "mode_question_missing")
