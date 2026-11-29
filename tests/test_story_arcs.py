# tests/test_story_arcs.py — Chronicles v2 story-arc classifier.
"""The arc is chosen by the data in code, never freely chosen by
the LLM: one fixture per archetype must classify to its arc, plus
a fallback case asserting "chronicle".

Fixture numbers (from tests/test_chronicles_fixtures.py and
tests/fixtures/pyr_research_pack.json — NOT guessed):
- VOLT: -12.0%, volume_ratio 2.83, range_position 0.0, BTC -1.0
  (btc_relative -11.0), catalyst present.
- FLAT: +0.4%, volume_ratio 0.30, range_position 0.8148, BTC +0.5
  (btc_relative -0.1), no catalyst.
- SSV: +51.6%, volume_ratio 2.76, range_position 0.9634, BTC +0.5
  (btc_relative +51.1), no catalyst.
- GALA: +5.1%, volume_ratio 1.09, range_position 0.85, BTC +0.5
  (btc_relative +4.6), no catalyst.
- PYR: -48.8%, volume_ratio 0.6, range_position 0.0714, BTC -1.7
  (btc_relative -47.1), no catalyst.
"""
import json
import os

from generators.post_generator import build_research_pack
from generators.story_arcs import classify_arc
from tests.test_chronicles_fixtures import FIXTURES, get_fixture

_FIXTURE_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


def _pack(name):
    """The research pack for a named fixture, built the same way
    generate_longform builds it."""
    fx = get_fixture(name)
    snapshot = fx["snapshot"]()
    return build_research_pack(fx["token"], snapshot, fx["category"],
                               fx["justification"])


def test_volt_classifies_unwelcome_arrival():
    arc, frame = classify_arc(_pack("VOLT"), FIXTURES["VOLT"]["token"])
    assert arc == "unwelcome-arrival"
    assert frame["about"] and frame["do_not_force"]


def test_flat_classifies_silence_and_forbids_manufactured_conflict():
    arc, frame = classify_arc(_pack("FLAT"), FIXTURES["FLAT"]["token"])
    assert arc == "silence"
    # The silence frame must explicitly forbid manufactured conflict.
    assert "manufactured conflict" in frame["do_not_force"].lower()
    assert "forced drama" in frame["do_not_force"].lower()


def test_ssv_classifies_weight_of_ascent():
    arc, frame = classify_arc(_pack("SSV"), FIXTURES["SSV"]["token"])
    assert arc == "weight-of-ascent"
    assert frame["about"] and frame["do_not_force"]


def test_gala_classifies_unexplained_advance():
    arc, frame = classify_arc(_pack("GALA"), FIXTURES["GALA"]["token"])
    assert arc == "unexplained-advance"
    assert frame["about"] and frame["do_not_force"]


def test_pyr_research_pack_fixture_classifies_fall_beyond_market():
    with open(os.path.join(_FIXTURE_DIR, "pyr_research_pack.json")) as f:
        pack = json.load(f)
    arc, frame = classify_arc(pack)
    assert arc == "fall-beyond-market"
    assert frame["about"] and frame["do_not_force"]


def test_fallback_pack_classifies_chronicle():
    # A modest, unremarkable tape matches no archetype: +2.0% on
    # average volume, mid-range, tracking BTC, no catalyst.
    pack = {
        "facts": {
            "symbol": "MID",
            "change_24h": 2.0,
            "volume_ratio": 1.0,
            "range_position": 0.5,
            "btc_change": 1.5,
            "btc_relative": 0.5,
        },
        "catalyst": None,
    }
    arc, frame = classify_arc(pack)
    assert arc == "chronicle"
    assert frame["about"] and frame["do_not_force"]


def test_flat_snapshot_dict_input_classifies_silence():
    """classify_arc also accepts a flat snapshot/facts dict (no
    "facts" wrapper) with the token carrying the catalyst field."""
    arc, _ = classify_arc({
        "change_24h": 0.4,
        "volume_ratio": 0.30,
        "range_position": 0.81,
        "btc_change": 0.5,
        "btc_relative": -0.1,
    }, {"symbol": "FLAT"})
    assert arc == "silence"


def test_ssv_precedence_over_unexplained_advance():
    """SSV matches both weight-of-ascent and unexplained-advance
    (+51.6%, btc_relative +51.1, no catalyst) — the tested-by-time
    reading wins by precedence."""
    arc, _ = classify_arc(_pack("SSV"), FIXTURES["SSV"]["token"])
    assert arc == "weight-of-ascent"


def test_missing_fields_fall_through_to_chronicle():
    arc, _ = classify_arc({"facts": {"symbol": "NODATA"}}, {})
    assert arc == "chronicle"


def test_frame_for_arc_matches_classify_arc():
    from generators.story_arcs import frame_for_arc

    for name in ("VOLT", "FLAT", "SSV", "GALA"):
        fx = get_fixture(name)
        arc, frame = classify_arc(_pack(name), fx["token"])
        assert frame_for_arc(arc) == frame
    assert frame_for_arc("no-such-arc")["about"].startswith(
        "No archetype matches")


def test_prompt_carries_the_classified_arc_and_frame():
    """Wiring: build_longform_prompt derives the arc from the pack
    and prints the arc id + frame (not just the classifier)."""
    from generators.post_generator import build_longform_prompt

    expected = {
        "VOLT": "unwelcome-arrival",
        "FLAT": "silence",
        "SSV": "weight-of-ascent",
        "GALA": "unexplained-advance",
    }
    for name, arc_id in expected.items():
        fx = get_fixture(name)
        pack = _pack(name)
        prompt = build_longform_prompt(fx["token"], fx["category"], {},
                                       research_pack=pack)
        assert f"Arc: {arc_id}" in prompt, name
        _, frame = classify_arc(pack, fx["token"])
        assert frame["about"] in prompt, name
        assert frame["do_not_force"] in prompt, name
