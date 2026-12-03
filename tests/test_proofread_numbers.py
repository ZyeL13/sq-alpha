# tests/test_proofread_numbers.py — Bug 1 (29 Nov): proofread_post
# mangled comma-thousands numbers, and nothing re-checked the text
# after it ran.
"""No network, no publishing: the LLM is mocked where generate_post
is exercised, and the angle state file is isolated per test."""
import json

import pytest

import prompts.styles as styles
from generators.quality_gate import proofread_post
from prompts.styles import OPENING_ANGLES, reset_opening_deck

# The accepted Day-2 $SOPH draft from the VPS log (29 Nov 08:53 WIB):
# validation passed on this text, then proofread_post corrupted the
# two comma-grouped numbers to "$1,292,$224.54" / "1,354,$127.49".
SOPH_POST = (
    "$SOPH +10.588% is hard to take at face value when 24-hour volume "
    "was $1,292,224.53505. The token's volume was below its 7-day "
    "average of 1,354,127.4927857143, despite the gain; the price at "
    "$0.00094 sits near the $0.00095 high. The move is notable, but "
    "participation did not expand beyond its recent norm. The tape "
    "has supplied a headline and a modest supporting cast."
)

# The exact corrupted text proofread_post used to produce.
SOPH_CORRUPTED = (
    "$SOPH +10.588% is hard to take at face value when 24-hour volume "
    "was $1,292,$224.54. The token's volume was below its 7-day "
    "average of 1,354,$127.49, despite the gain; the price at "
    "$0.00094 sits near the $0.00095 high. The move is notable, but "
    "participation did not expand beyond its recent norm. The tape "
    "has supplied a headline and a modest supporting cast."
)


def _soph_token():
    return {
        "symbol": "SOPH",
        "price": 0.00094,
        "high_24h": 0.00095,
        "price_change_percent": 10.588,
        "volume_24h": 1292224.53505,
        "range_position": 0.4,
    }


@pytest.fixture(autouse=True)
def _isolated_angle_state(tmp_path, monkeypatch):
    monkeypatch.setattr(styles, "ANGLE_STATE_FILE", str(tmp_path / "angles.json"))
    reset_opening_deck()
    yield
    reset_opening_deck()


# ------------------------------------------- proofread_post: Bug 1 fix
@pytest.fixture(autouse=True)
def _legacy_json_shortform_path(monkeypatch):
    """Pin the legacy JSON short-form path: this file's tests were
    written against generate_post's old JSON behavior. The dedicated
    short-post path (3 Dec 2026, SHORTPOST_ENABLED, default true)
    routes first; disable it here so these tests keep testing the
    path they pin. New-path behavior is covered in
    tests/test_shortpost.py."""
    import generators.post_generator as pg

    monkeypatch.setattr(pg, "SHORTPOST_ENABLED", False)


def test_proofread_leaves_soph_comma_numbers_untouched():
    out = proofread_post(SOPH_POST, "SOPH")
    # Fix (a): the comma-grouped numbers survive byte-identical —
    # no "$" inserted mid-number, no rounding, no truncation.
    assert "$1,292,224.53505" in out
    assert "1,354,127.4927857143" in out
    assert ",$" not in out
    # Everything else in the post is untouched too.
    assert "$0.00094" in out
    assert "$0.00095" in out
    assert "+10.588%" in out


def test_proofread_still_formats_bare_decimals():
    out = proofread_post(
        "bare 0.00094 and $0.00094 and 12.34567 and 0.12345 "
        "and 10M and +10.588% and +10.5885% and $1,292,224.53505",
        "XYZ")
    # Bare decimals still get $ + the existing precision rules:
    # <0.001 -> 7dp, <1 -> 4dp, else 2dp.
    assert "$0.0009400" in out
    assert "$12.35" in out
    assert "$0.1235" in out
    # Already-dollared, suffixed, percent, and comma-grouped numbers
    # are left alone.
    assert "$0.00094" in out
    assert "10M" in out
    assert "+10.588%" in out
    assert "+10.5885%" in out
    assert "$1,292,224.53505" in out
    assert ",$" not in out


# ------------------------------------------- generate_post end to end
def _stub_llm(monkeypatch, post_text):
    from generators import post_generator

    def fake_generate(prompt, **kwargs):
        return json.dumps({
            "event": "SOPH moved",
            "fact": "+10.588% on $1,292,224.53505 volume",
            "interpretation": "participation did not expand",
            "angle": "participation",
            "post": post_text,
        })

    monkeypatch.setattr(post_generator, "generate", fake_generate)
    monkeypatch.setattr(post_generator, "is_similar_to_recent", lambda c: False)
    monkeypatch.setattr(post_generator, "add_to_recent", lambda c: None)


def test_generate_post_soph_exact_text_survives_proofread(monkeypatch):
    from generators import post_generator

    _stub_llm(monkeypatch, SOPH_POST)
    result = post_generator.generate_post(
        _soph_token(), "GAINERS", {},
        opening_angle=("participation", OPENING_ANGLES["participation"]))
    assert result is not None
    post = result["post"]
    assert "$1,292,224.53505" in post
    assert "1,354,127.4927857143" in post
    assert ",$" not in post


def test_generate_post_rejects_corrupted_numbers_after_proofread(monkeypatch):
    """Safety net: if proofread ever mangles a number again, the
    draft is skipped — never published."""
    from generators import post_generator

    _stub_llm(monkeypatch, SOPH_POST)
    # Simulate the old Bug 1 corruption at the proofread step.
    monkeypatch.setattr(post_generator, "proofread_post",
                        lambda c, s, range_position=None: SOPH_CORRUPTED)
    result = post_generator.generate_post(
        _soph_token(), "GAINERS", {},
        opening_angle=("participation", OPENING_ANGLES["participation"]))
    assert result is None


# ------------------------------------------- proofread_post: Bug 2 fix
# (30 Nov, $ROBO contrarian re-test): the model cited the
# snapshot's range_position bare ("range position was 0.2146"),
# validation passed it (range_position is deliberately absent from
# _token_numbers), then proofread step 5 $'d it into "$0.2146"
# and the post-proofread safety net rejected the draft.
ROBO_RANGE_POSITION = 0.21463414634146338

ROBO_SNAPSHOT_DICT = {
    "symbol": "ROBO",
    "price": 0.00365,
    "change_24h": 12.308,
    "volume_24h": 11437983.0728,
    "high": 0.00526,
    "low": 0.00321,
    "volume_ratio": 4.290262657699487,
    "volume_7d_avg": 2666033.2910557142,
    "range_position": ROBO_RANGE_POSITION,
    "range_width_pct": 56.164383561643824,
    "btc_change": 1.551,
    "btc_relative": 10.757,
}

ROBO_POST = (
    "$ROBO is up +12.308% on volume 4.290262657699487x the weekly "
    "average, yet the range position was 0.2146, well off the "
    "$0.00526 high. The rally gave back most of the session high, "
    "but participation stayed heavy through the move. That read is "
    "wrong if the token reclaims the high on rising volume. Does "
    "the tape hold above $0.00321 or fade?"
)

ROBO_BARE_PRICE_POST = (
    "$ROBO is up +12.308% on volume 4.290262657699487x the weekly "
    "average, with the token at 0.00364, near the $0.00321 low. "
    "The move is real, but the tape does not yet support calling "
    "it a broad participation event. That read is wrong if volume "
    "fades while the price slips. Does the tape hold above "
    "$0.00321 or make a fresh low?"
)


def _robo_token():
    return {
        "symbol": "ROBO",
        "price": 0.00365,
        "high_24h": 0.00526,
        "low_24h": 0.00321,
        "price_change_percent": 12.308,
        "volume_24h": 11437983.0728,
        "volume_ratio_7d": 4.290262657699487,
        "range_position": ROBO_RANGE_POSITION,
    }


def test_proofread_leaves_range_position_bare():
    out = proofread_post(
        "range position was 0.2146, well off the high",
        "ROBO", range_position=ROBO_RANGE_POSITION)
    assert "0.2146" in out
    assert "$0.2146" not in out


def test_proofread_leaves_fuller_range_position_bare():
    # The model may cite range_position at fuller precision too.
    out = proofread_post(
        "range position was 0.2146341, well off the high",
        "ROBO", range_position=ROBO_RANGE_POSITION)
    assert "0.2146341" in out
    assert "$0.2146341" not in out


def test_proofread_without_range_position_still_formats_bare_decimal():
    # The exemption only applies when the caller passes the
    # snapshot value — without it, the old behaviour stands.
    out = proofread_post("range position was 0.2146", "ROBO")
    assert "$0.2146" in out


def test_proofread_still_dollars_nearby_bare_price():
    # Rounding-equality, not a tolerance band: 0.2147 merely sits
    # near range_position and still gets $, as does a real bare
    # sub-$1 price (0.00364 -> $0.0036 per the precision rules).
    out = proofread_post(
        "the token is at 0.00364 and range position was 0.2146, "
        "while 0.2147 printed on the tape",
        "ROBO", range_position=ROBO_RANGE_POSITION)
    assert "$0.0036" in out
    assert "$0.2147" in out
    assert "0.2146" in out
    assert "$0.2146" not in out


def _stub_llm_robo(monkeypatch, post_text):
    from generators import post_generator

    def fake_generate(prompt, **kwargs):
        return json.dumps({
            "event": "ROBO moved",
            "fact": "+12.308% on 4.290262657699487x volume",
            "interpretation": "participation stayed heavy",
            "angle": "participation",
            "post": post_text,
        })

    monkeypatch.setattr(post_generator, "generate", fake_generate)
    monkeypatch.setattr(post_generator, "is_similar_to_recent", lambda c: False)
    monkeypatch.setattr(post_generator, "add_to_recent", lambda c: None)


def test_generate_post_robo_range_position_survives_proofread(monkeypatch):
    """Bug 2 end to end, on the contrarian path as in the live
    re-test: the draft cites range_position bare, passes
    validation, and must come back intact — not rejected by the
    post-proofread safety net."""
    from generators import post_generator

    _stub_llm_robo(monkeypatch, ROBO_POST)
    result = post_generator.generate_post(
        _robo_token(), "GAINERS", {},
        opening_angle=("participation", OPENING_ANGLES["participation"]),
        closing_question=True, snapshot_dict=ROBO_SNAPSHOT_DICT,
        mode="contrarian")
    assert result is not None
    post = result["post"]
    assert "0.2146" in post
    assert "$0.2146" not in post


def test_generate_post_robo_range_position_via_token_fallback(monkeypatch):
    """Same draft, no snapshot_dict: generate_post falls back to
    the enriched token's range_position."""
    from generators import post_generator

    _stub_llm_robo(monkeypatch, ROBO_POST)
    result = post_generator.generate_post(
        _robo_token(), "GAINERS", {},
        opening_angle=("participation", OPENING_ANGLES["participation"]),
        closing_question=True, mode="contrarian")
    assert result is not None
    assert "0.2146" in result["post"]
    assert "$0.2146" not in result["post"]


def test_generate_post_robo_bare_price_still_dollared(monkeypatch):
    """A stubbed draft citing a bare sub-$1 price still gets $'d
    by proofread and passes the post-proofread safety net."""
    from generators import post_generator

    _stub_llm_robo(monkeypatch, ROBO_BARE_PRICE_POST)
    result = post_generator.generate_post(
        _robo_token(), "GAINERS", {},
        opening_angle=("participation", OPENING_ANGLES["participation"]),
        closing_question=True, snapshot_dict=ROBO_SNAPSHOT_DICT,
        mode="contrarian")
    assert result is not None
    assert "$0.0036" in result["post"]
