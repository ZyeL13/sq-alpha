"""Budget pin for generate_post: the long experiment formats
(contrarian / onchain) get a 2000-token budget; pulse and the
no-mode path stay at 1200. Day 3 (30 Nov): 1200 truncated the
5-field JSON mid-object (32 of 87 cached VPS responses cut ->
64x json_invalid, zero valid drafts in 138 attempts), because
Luna spends completion tokens on reasoning first and then needs
~500-700 content tokens for the 120-300-word post. No network,
no LLM — generate is stubbed; the stub records max_tokens."""
import json

import pytest


def _xyz_token():
    return {"symbol": "XYZ", "price": 1.50, "price_change_percent": 5.0,
            "volume_24h": 1_000_000, "range_position": 0.5}


def _reply(post, angle="smug"):
    return json.dumps({
        "event": "XYZ climbed",
        "fact": "+5.0% to $1.50 on $1.0M volume",
        "interpretation": "buyers are showing up steadily",
        "angle": angle,
        "post": post,
    })


def _stub_generate(monkeypatch, replies):
    import generators.post_generator as pg

    seen = {"max_tokens": []}

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        seen["max_tokens"].append(kwargs.get("max_tokens"))
        assert kwargs.get("output_format") == "json"
        return replies.pop(0) if replies else None

    monkeypatch.setattr(pg, "generate", fake)
    return seen


# Contrarian: ends with a question, names what would prove the
# author wrong ("wrong if"); numbers only from the snapshot.
_CONTRARIAN_POST = (
    "$XYZ climbed +5.0% to $1.50 on $1.0M of volume, and the crowd "
    "is already calling it the start of something bigger. The move "
    "came with no fresh catalyst and no shift in the wider market, "
    "just steady hands buying a familiar range while everyone else "
    "waited for a reason. That is exactly when a consensus gets "
    "comfortable, and comfort is when a story stops being tested. "
    "The prevailing read is that buyers have taken control, but "
    "control bought on thin news is rented, not owned, and the "
    "same hands that lifted the price can step back without "
    "warning. I would be wrong if the next session holds above "
    "$1.50 on volume clearly stronger than $1.0M, with buyers "
    "absorbing every dip instead of chasing the open. Until then "
    "the crowded long is the fragile side. $XYZ at $1.50 — is this "
    "a breakout, or just a crowded trade waiting for a reason to "
    "unwind?"
)

# Onchain: ends with a question, carries a unit number, and the
# last two sentences name what to watch ("Watch whether").
_ONCHAIN_POST = (
    "$XYZ climbed +5.0% to $1.50 on $1.0M of volume, and the "
    "onchain picture backs the move rather than contradicting it. "
    "Large transfers stayed quiet through the session while "
    "exchange balances barely moved, so the buying looks like spot "
    "accumulation instead of a leveraged push. The flow that "
    "matters is the one that has not shown up yet: no fresh supply "
    "hitting exchanges, no spike in deposits that usually precedes "
    "a top. Watch whether the next session brings a deposit spike "
    "above $1.0M in size or keeps the quiet flow intact — does the "
    "accumulation story hold?"
)

# Pulse fixture wording is deliberately distinct from the posts in
# test_experiment_modes.py (same numbers, different sentences):
# the similarity gate (is_similar_to_recent) skips a post that
# repeats one already accepted earlier in the same session, so a
# byte-identical fixture would break whichever test runs second.
_PULSE_POST = ("$XYZ jumped +5.0% to $1.50 on $1.0M of volume.\n"
               "Steady demand, no headline behind it.\n\n"
               "The bid stayed firm through the close and buyers kept "
               "lifting every offer near the highs. $XYZ at $1.50 — "
               "does the bid hold, or does the move fade first?")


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


@pytest.mark.parametrize("mode,post", [
    ("contrarian", _CONTRARIAN_POST),
    ("onchain", _ONCHAIN_POST),
])
def test_generate_post_long_format_uses_2000_tokens(monkeypatch, mode, post):
    from generators.post_generator import generate_post

    seen = _stub_generate(monkeypatch, [_reply(post)])
    result = generate_post(_xyz_token(), "GAINERS", {},
                           reaction=("smug", "SMUG TEXT"), mode=mode)
    assert result is not None
    assert result["post"].startswith("$XYZ")
    assert seen["max_tokens"] == [2000]


def test_generate_post_pulse_stays_at_1200_tokens(monkeypatch):
    from generators.post_generator import generate_post

    seen = _stub_generate(monkeypatch, [_reply(_PULSE_POST)])
    result = generate_post(_xyz_token(), "GAINERS", {},
                           reaction=("smug", "SMUG TEXT"), mode="pulse")
    assert result is not None
    assert seen["max_tokens"] == [1200]


def test_generate_post_no_mode_stays_at_1200_tokens(monkeypatch):
    from generators.post_generator import generate_post

    # Deliberately different wording from _PULSE_POST: the
    # similarity gate (is_similar_to_recent) skips a post that
    # repeats one already accepted earlier in this session.
    _plain_post = (
        "$XYZ rose +5.0% to $1.50 on $1.0M of volume, with buyers "
        "stepping in through the whole session. Nothing explains "
        "the strength beyond steady demand near the highs, and the "
        "move held into the close without giving much back. The "
        "session leaves one open thread: whether the next open "
        "keeps the bid or hands the move back to the sellers.")
    seen = _stub_generate(monkeypatch, [_reply(_plain_post)])
    result = generate_post(_xyz_token(), "GAINERS", {},
                           reaction=("smug", "SMUG TEXT"))
    assert result is not None
    assert seen["max_tokens"] == [1200]


def test_shortform_long_format_budget_is_2000():
    from config import SHORTFORM_LONG_FORMAT_MAX_TOKENS

    assert SHORTFORM_LONG_FORMAT_MAX_TOKENS == 2000
