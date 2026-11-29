# tests/test_metaphor_registry.py — Chronicles v2 metaphor registry.
"""Zyel's table, verbatim; arc -> the 2-3 fitting metaphors; the
four v1-overused phrases are nowhere in the registry; and two
consecutive articles with the same condition must not repeat the
same opening metaphor (rotation via the avoid-list store).
"""
from generators.metaphor_registry import (
    METAPHORS,
    allowed_metaphors,
    choose_metaphor,
    metaphors_for_arc,
    recent_metaphors,
    record_metaphor_use,
)
from prompts.styles import EDITORIAL_FORBIDDEN

BANNED_V1 = ("a passing wave", "the tide", "an unfinished chapter",
             "movement versus conviction")


def test_registry_matches_zyels_table_exactly():
    assert METAPHORS == {
        "sharp decline": ["ruin", "erosion", "retreat"],
        "strong rally": ["ascent", "momentum", "resistance"],
        "low activity": ["silence", "stillness", "absence"],
        "unexplained movement": ["mystery", "uncertainty",
                                 "unanswered events"],
        "high volatility": ["turbulence", "instability",
                            "shifting ground"],
    }


def test_metaphors_for_arc_returns_only_fitting_metaphors():
    assert metaphors_for_arc("silence") == ["silence", "stillness",
                                            "absence"]
    assert metaphors_for_arc("weight-of-ascent") == ["ascent", "momentum",
                                                     "resistance"]
    assert metaphors_for_arc("unexplained-advance") == [
        "mystery", "uncertainty", "unanswered events"]
    assert metaphors_for_arc("fall-beyond-market") == ["ruin", "erosion",
                                                       "retreat"]
    # unwelcome-arrival is a slide, not a ruin: only the
    # retreat/erosion half of "sharp decline".
    assert metaphors_for_arc("unwelcome-arrival") == ["retreat",
                                                      "erosion"]
    # The fallback arc forces no metaphor at all.
    assert metaphors_for_arc("chronicle") == []
    assert metaphors_for_arc("no-such-arc") == []


def test_v1_overused_phrases_not_in_registry():
    all_metaphors = [m for group in METAPHORS.values() for m in group]
    for phrase in BANNED_V1:
        assert phrase not in all_metaphors
        assert phrase not in metaphors_for_arc("silence")
        assert phrase not in metaphors_for_arc("fall-beyond-market")


def test_v1_overused_phrases_rejected_by_text_path_gate():
    """The four phrases are in EDITORIAL_FORBIDDEN, so
    validate_longform (via has_editorial_violation) rejects an
    article body that emits any of them."""
    for phrase in BANNED_V1:
        assert phrase in EDITORIAL_FORBIDDEN
    from generators.quality_gate import has_editorial_violation

    assert has_editorial_violation(
        "The move was a passing wave across the session.") \
        == "a passing wave"
    assert has_editorial_violation(
        "An unfinished chapter closes the day.") == "an unfinished chapter"
    assert has_editorial_violation(
        "The tide has turned for the token.") == "the tide"
    assert has_editorial_violation(
        "Movement versus conviction defined the tape.") \
        == "movement versus conviction"


def test_consecutive_same_arc_articles_do_not_repeat_metaphor(tmp_path):
    """Two consecutive articles with the same condition must not
    repeat the same opening metaphor (rotation at unit level)."""
    store = str(tmp_path / "metaphors.json")
    first = choose_metaphor("silence", path=store)
    second = choose_metaphor("silence", path=store)
    assert first == "silence"
    assert second == "stillness"
    assert first != second
    assert recent_metaphors(path=store) == ["silence", "stillness"]


def test_rotation_cycles_through_all_then_wraps(tmp_path):
    store = str(tmp_path / "metaphors.json")
    picks = [choose_metaphor("weight-of-ascent", path=store)
             for _ in range(4)]
    assert picks == ["ascent", "momentum", "resistance", "ascent"]


def test_allowed_metaphors_excludes_recently_used(tmp_path):
    store = str(tmp_path / "metaphors.json")
    record_metaphor_use("mystery", path=store)
    assert allowed_metaphors("unexplained-advance",
                             path=store) == ["uncertainty",
                                            "unanswered events"]
    # Chronicle has no metaphors to exclude.
    assert allowed_metaphors("chronicle", path=store) == []


def test_record_and_recent_round_trip(tmp_path):
    store = str(tmp_path / "metaphors.json")
    assert recent_metaphors(path=store) == []
    record_metaphor_use("ruin", path=store)
    record_metaphor_use("erosion", path=store)
    assert recent_metaphors(path=store) == ["ruin", "erosion"]


def test_prompt_receives_only_the_arcs_allowed_metaphors():
    """Wiring: the prompt gets ONLY the arc's allowed metaphors —
    never the full registry. Deterministic: the allowed list is
    passed explicitly (the default store would rotate it)."""
    from generators.post_generator import build_longform_prompt
    from generators.post_generator import build_research_pack
    from tests.test_chronicles_fixtures import get_fixture

    fx = get_fixture("FLAT")
    pack = build_research_pack(fx["token"], fx["snapshot"](),
                               fx["category"], fx["justification"])
    prompt = build_longform_prompt(
        fx["token"], fx["category"], {}, research_pack=pack,
        allowed_metaphors=["silence", "stillness"])
    assert "Arc: silence" in prompt
    assert "silence, stillness" in prompt
    for leaked in ("ruin", "ascent", "turbulence",
                   "unanswered events"):
        assert leaked not in prompt.lower()


def test_prompt_for_chronicle_arc_assigns_no_metaphor():
    """The fallback arc gets plain language, no guiding image."""
    from generators.post_generator import (
        build_longform_prompt,
        build_research_pack,
    )

    token = {
        "symbol": "MID",
        "price": 1.0,
        "price_change_percent": 2.0,
        "high_24h": 1.1,
        "low_24h": 0.9,
        "volume_24h": 1000,
        "volume_ratio_7d": 1.0,
        "volume_7d_avg": 1000,
        "btc_change_24h": 1.5,
    }
    pack = build_research_pack(token, None, "HOT", "anomaly")
    prompt = build_longform_prompt(token, "HOT", {}, research_pack=pack)
    assert "Arc: chronicle" in prompt
    assert "No metaphor is assigned to this arc" in prompt
