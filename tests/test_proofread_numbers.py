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
                        lambda c, s: SOPH_CORRUPTED)
    result = post_generator.generate_post(
        _soph_token(), "GAINERS", {},
        opening_angle=("participation", OPENING_ANGLES["participation"]))
    assert result is None
