"""Tests for the dedicated short-post path (generators/shortpost.py,
owner brief 3 Dec 2026).

The validator tests use the two live inputs reconstructed from
the published figures (HYPE 374 chars / PYTH 400 chars, 2 Dec
2026 evening) — the owner's own rewrites of those posts must
PASS; an old-style post assembled from the live HYPE figures
must FAIL the number cap.
"""
import json

import pytest

import generators.post_generator as pg
import generators.shortpost as sp
from generators.post_generator import generate_post
from generators.shortpost import (
    build_shortpost_prompt,
    generate_shortpost,
    validate_shortpost,
)


@pytest.fixture(autouse=True)
def _device_store_isolated(monkeypatch, tmp_path):
    """The device ledger is a file store (template correction,
    4 Dec 2026). generate_shortpost records every accepted post
    into it — without isolation, stubbed posts from one test
    would reject identical stubbed posts in the next test as
    device_reused, and the suite would write into the real
    cache/. Each test gets a fresh store."""
    monkeypatch.setattr(
        sp, "DEFAULT_DEVICE_STORE_PATH",
        str(tmp_path / "shortpost_devices.json"))

# --- Live inputs, reconstructed from the published figures --------
# HYPE (HOT): price $67.97, low $66.85, high $72.21, volume $44.7M,
# 1.26x the 7d average, range position near the bottom, BTC +0.4%.
HYPE_TOKEN = {"symbol": "HYPE", "price": 67.97,
              "price_change_percent": 0.5, "volume_24h": 44_700_000,
              "volume_ratio_7d": 1.26, "high_24h": 72.21,
              "low_24h": 66.85, "range_position": 0.22,
              "btc_change_24h": 0.4}
HYPE_SNAPSHOT = {"price": 67.97, "change_24h": 0.5,
                 "volume_24h": 44_700_000, "volume_ratio": 1.26,
                 "high": 72.21, "low": 66.85, "range_position": 0.22,
                 "btc_change": 0.4}

# PYTH (GAINERS): price $0.0496, volume $2.0M, range
# $0.04582-$0.05034, +6.5%, BTC +0.4%.
PYTH_TOKEN = {"symbol": "PYTH", "price": 0.0496,
              "price_change_percent": 6.5, "volume_24h": 2_000_000,
              "high_24h": 0.05034, "low_24h": 0.04582,
              "range_position": 0.93, "btc_change_24h": 0.4}
PYTH_SNAPSHOT = {"price": 0.0496, "change_24h": 6.5,
                 "volume_24h": 2_000_000, "high": 0.05034,
                 "low": 0.04582, "range_position": 0.93,
                 "btc_change": 0.4}

# XYZ token/snapshot from tests/test_notes.py (the old JSON path's
# known-good fixture: price $1.50, +5.0%, $1.0M volume).
XYZ_TOKEN = {"symbol": "XYZ", "price": 1.50,
             "price_change_percent": 5.0, "volume_24h": 1_000_000,
             "range_position": 0.5}
XYZ_SNAPSHOT = {"change_24h": 5.0, "volume_ratio": 1.0,
                "range_position": 0.5, "range_width_pct": 40.0,
                "btc_relative": 1.0}

HYPE_REWRITE = (
    "$HYPE: Forty-four million changed hands, yet the price "
    "barely moved. Sometimes the loudest rooms reveal the least "
    "about who is actually leaving, and nobody at the table "
    "looked up.")
PYTH_REWRITE = (
    "$PYTH: Another green session, another familiar face at the "
    "summit. But climbing the same mountain twice doesn\u2019t "
    "mean the storm has passed, only to gather again over the "
    "same ridge.")
# NOTE (8 Dec 2026): the owner's original rewrites were 21 words
# each and predate the 25-word floor — they fail it as written
# (see test_owner_original_rewrites_fail_word_floor). The
# fixtures above carry the minimal in-voice extension so the
# suite's contract — owner-style posts pass — still holds.


def _ok(post, symbol, token, snapshot):
    ok, result = validate_shortpost(post, symbol, token, None, snapshot)
    return ok, result


# --------------------------------------------------- validator: pass
def test_owner_hype_rewrite_passes():
    ok, text = _ok(HYPE_REWRITE, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert ok, text
    assert len(text) <= 280


def test_owner_pyth_rewrite_passes():
    ok, text = _ok(PYTH_REWRITE, "PYTH", PYTH_TOKEN, PYTH_SNAPSHOT)
    assert ok, text
    assert len(text) <= 280


def test_snapshot_numbers_pass():
    # Every citable figure from the snapshot, in all three
    # classes ($, %, x) plus a bare range position — two
    # numbers per post (the cap). Bodies are padded past the
    # 25-word floor (8 Dec 2026) with number-free words.
    post = ("$HYPE: $67.97 after a 0.5% day, and the room went "
            "quiet while the tape kept printing the same patient "
            "numbers all afternoon long without anyone raising "
            "their voice once.")
    ok, text = _ok(post, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert ok, text
    post = ("$HYPE: 1.26x the usual volume, sitting at 0.22 of "
            "its range while the room stayed quiet and the tape "
            "kept printing the same patient numbers all afternoon "
            "long.")
    ok, text = _ok(post, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert ok, text


def test_time_window_numbers_do_not_count():
    # "24-hour" is a window, not a statistic: it neither counts
    # toward the 2-number cap nor needs a snapshot match. Body
    # padded past the 25-word floor (8 Dec 2026).
    post = ("$HYPE: The 24-hour range told one story and the "
            "volume told another, and neither one finished it "
            "while the tape kept printing the same patient "
            "numbers all afternoon long.")
    ok, text = _ok(post, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert ok, text


# --------------------------------------------------- validator: fail
def test_old_style_multi_number_post_fails():
    # An old-style post assembled from the live HYPE post's
    # published figures (not verbatim — the full live text is
    # not preserved in this workspace): 5 numbers, so it fails
    # the 2-number cap before anything else is checked.
    old = (
        "$HYPE: The token traded $44.7M in volume, 1.26x its "
        "7-day average, and is at $67.97 after ranging between "
        "$66.85 and $72.21. Absorption versus distribution "
        "unresolved.")
    ok, reason = _ok(old, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("too_many_numbers")


def test_too_long_rejected():
    post = "$HYPE: " + "x" * 275  # 282 chars total
    ok, reason = _ok(post, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("too_long")


def test_multi_paragraph_rejected():
    post = "$HYPE: One room went quiet.\nAnother kept talking."
    ok, reason = _ok(post, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "multi_paragraph"


def test_ticker_not_first_rejected():
    ok, reason = _ok("Forty-four million changed hands, $HYPE.",
                     "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "ticker_not_first"


def test_ticker_twice_rejected():
    ok, reason = _ok("$HYPE: $HYPE moved and nobody noticed.",
                     "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "ticker_count"


def test_hashtag_rejected():
    ok, reason = _ok("$HYPE: The room went quiet. #crypto",
                     "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "has_hashtag"


def test_section_label_rejected():
    ok, reason = _ok("$HYPE: Thesis: the tape is lying quietly.",
                     "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "section_label:thesis"


@pytest.mark.parametrize("phrase", [
    "will rise from here", "will crash before long",
    "buy the dip while it lasts", "the mood turned bullish",
    "sell now before it fades",
])
def test_prediction_rejected(phrase):
    ok, reason = _ok(f"$HYPE: {phrase}.", "HYPE",
                     HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("prediction:")


@pytest.mark.parametrize("phrase", [
    "not financial advice", "do your own research", "dyor",
])
def test_disclaimer_rejected(phrase):
    ok, reason = _ok(f"$HYPE: The room went quiet. {phrase}.",
                     "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("disclaimer:")


@pytest.mark.parametrize("phrase", [
    "time will tell", "the market is watching",
    "follow-through matters", "the story isn't over",
])
def test_generic_filler_rejected(phrase):
    ok, reason = _ok(f"$HYPE: The room went quiet. {phrase}.",
                     "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("generic_filler:")


def test_too_many_numbers_rejected():
    post = ("$HYPE: $67.97 on $44.7M of volume, up 0.5% — three "
            "numbers too many for one observation.")
    ok, reason = _ok(post, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("too_many_numbers")


@pytest.mark.parametrize("post", [
    "$HYPE: $99.99 and the room went quiet.",
    "$HYPE: Up 9.9% and nobody said a word.",
    "$HYPE: 12345 traders left before dawn.",
])
def test_number_not_in_snapshot_rejected(post):
    ok, reason = _ok(post, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("number_not_in_snapshot")


def test_reasoning_leak_rejected():
    ok, reason = _ok("$HYPE: Let's draft the story of the quiet "
                     "room.", "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "reasoning_leak"


def test_editorial_violation_rejected():
    ok, reason = _ok("$HYPE: Smart money is loading quietly.",
                     "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("editorial_violation")


def test_leading_conjunction_rejected():
    # 3 Dec re-test (ETH): the model opened with the token's
    # name as the subject ("ETH and BTC are both lower...") and
    # insert_ticker stripped it, leaving a broken fragment.
    ok, reason = _ok("$ETH: and BTC are both lower, but ETH has "
                     "let go of less.",
                     "ETH", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "leading_conjunction"


def test_and_mid_sentence_passes():
    ok, text = _ok("$HYPE: The room went quiet and nobody "
                   "noticed while the tape kept printing the same "
                   "patient numbers all afternoon long without "
                   "anyone raising their voice once.",
                   "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert ok, text


def test_empty_rejected():
    ok, reason = _ok("   ", "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "empty"


# --------------------------------------------------- validator: polish (8 Dec 2026)
def test_too_short_words_rejected():
    # 24 words — one under the floor.
    ok, reason = _ok(
        "$HYPE: Forty-four million changed hands, yet the price "
        "barely moved. Sometimes the loudest rooms reveal the least "
        "about who is actually leaving, and nobody looked.",
        "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "too_short_words:24"


def test_25_words_passes():
    ok, text = _ok(
        "$HYPE: Forty-four million changed hands, yet the price "
        "barely moved. Sometimes the loudest rooms reveal the least "
        "about who is actually leaving, and nobody looked up.",
        "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert ok, text


def test_owner_original_rewrites_fail_word_floor():
    # The owner's original rewrites are 21 words each and predate
    # the floor — they fail it as written. Pinned, not hidden:
    # if the floor is ever dropped, these must pass again.
    original_hype = (
        "$HYPE: Forty-four million changed hands, yet the price "
        "barely moved. Sometimes the loudest rooms reveal the least "
        "about who is actually leaving.")
    ok, reason = _ok(original_hype, "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "too_short_words:21"
    original_pyth = (
        "$PYTH: Another green session, another familiar face at the "
        "summit. But climbing the same mountain twice doesn\u2019t "
        "mean the storm has passed.")
    ok, reason = _ok(original_pyth, "PYTH", PYTH_TOKEN, PYTH_SNAPSHOT)
    assert not ok
    assert reason == "too_short_words:21"


def test_em_dash_rejected():
    ok, reason = _ok(
        "$HYPE: Forty-four million changed hands, yet the price "
        "barely moved. Sometimes the loudest rooms reveal the least "
        "about who is actually leaving \u2014 and nobody looked up.",
        "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason == "em_dash"


def test_en_dash_and_hyphen_not_banned():
    # Scope since 1 Jan 2027 (zyel): the em dash AND its
    # sentence-dash substitutes. An en dash doing em-dash work
    # is banned; the plain hyphen stays legal.
    ok, reason = _ok(
        "$HYPE: Forty-four million changed hands, yet the price "
        "barely moved. Sometimes the loudest rooms reveal the least "
        "about who is actually leaving \u2013 and nobody looked up.",
        "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert not ok
    assert reason.startswith("em_dash:en_dash")
    ok, text = _ok(
        "$HYPE: Forty-four million changed hands, yet the price "
        "barely moved. Sometimes the loudest rooms reveal the least "
        "about who is actually leaving, and nobody well-known "
        "looked up.",
        "HYPE", HYPE_TOKEN, HYPE_SNAPSHOT)
    assert ok, text


def test_prompt_teaches_word_floor_and_no_em_dash():
    prompt = build_shortpost_prompt(HYPE_TOKEN, HYPE_SNAPSHOT)
    assert "25 words" in prompt
    assert "em dash" in prompt


def test_retry_hints_for_polish_reasons():
    from generators.shortpost import _retry_hint

    hint = _retry_hint("em_dash")
    assert "em dash" in hint and "comma" in hint
    hint = _retry_hint("too_short_words:21")
    assert "25 words" in hint
    # The extraction refactor must not change existing hints.
    assert _retry_hint("shape_reused:it_word_number").startswith(
        "Do not open with \"It\"")
    assert "1.849%" in _retry_hint("number_not_in_snapshot:1.849%")


# --------------------------------------------------- prompt
def test_prompt_teaches_method_and_keeps_owner_examples_out():
    prompt = build_shortpost_prompt(HYPE_TOKEN, HYPE_SNAPSHOT,
                                    category="HOT")
    # The A-E method is in the prompt (v3, 7 Dec 2026 — The
    # Unwritten Notes): one human image, fused with the fact so
    # the data IS the metaphor; the meaning stays unwritten.
    assert "most specific checkable fact" in prompt
    assert "which human situation this behavior resembles" in prompt
    assert "Pick one image" in prompt
    assert "the data IS the metaphor" in prompt
    assert "Never explain the meaning" in prompt
    assert "Do not state the moral" in prompt
    assert 'Do not open with "It <verb>"' in prompt
    assert "Write one Unwritten Note" in prompt
    assert "Output only the finished note" in prompt
    assert "Pick ONE narrative device" not in prompt
    # Bitcoin only when the divergence IS the note.
    assert "divergence from Bitcoin IS the note" in prompt
    assert "Never open with a Bitcoin comparison by default" in prompt
    # The last batch's habits are named so the model avoids them.
    assert "room going quiet" in prompt
    assert "Volume ran" in prompt
    # The owner's two rewrites are direction only — their wording
    # and metaphors must NOT appear in the prompt (copying them
    # is the anti-template rule).
    assert "Forty-four million changed hands" not in prompt
    assert "climbing the same mountain twice" not in prompt
    assert "loudest rooms reveal the least" not in prompt
    # The data the model may cite is present; the body budget is.
    assert "67.97" in prompt
    assert "44.7" in prompt or "44700000" in prompt
    assert "265" in prompt
    assert "280" in prompt
    # The token-name rule (3 Dec re-test): the model must not
    # open with the token's name — insert_ticker strips it and
    # the sentence breaks.
    assert "Never use the token's name or symbol" in prompt


def test_prompt_hides_btc_when_device_banned():
    # Default: the BTC figures are in the DATA and the rule is
    # "mention it only when the divergence IS the note".
    snap = {**HYPE_SNAPSHOT, "btc_relative": 0.7}
    prompt = build_shortpost_prompt(HYPE_TOKEN, snap,
                                    category="HOT")
    assert "BTC 24h change" in prompt
    assert "BTC-relative (points)" in prompt
    assert "divergence from Bitcoin IS the note" in prompt
    # hide_btc: both BTC lines are gone and the rule says so —
    # the model is not offered the comparison as a lead (the
    # revised-run-2 failure loop: banned BTC opener <-> invented
    # number, with the BTC figures still in front of it).
    prompt = build_shortpost_prompt(HYPE_TOKEN, snap,
                                    category="HOT", hide_btc=True)
    assert "BTC 24h change" not in prompt
    assert "BTC-relative (points)" not in prompt
    assert "do not mention Bitcoin" in prompt
    assert "divergence from Bitcoin IS the note" not in prompt
    # The rest of the prompt survives the hiding.
    assert "Write one Unwritten Note" in prompt
    assert "DATA" in prompt
    assert "Output only the finished note" in prompt

def test_prompt_carries_avoid_openers():
    prompt = build_shortpost_prompt(
        HYPE_TOKEN, HYPE_SNAPSHOT,
        avoid_openers=["$HYPE: The room went quiet."])
    assert "Do not open like any of these recent posts" in prompt
    assert "The room went quiet" in prompt


# --------------------------------------------------- generation
def _shortpost_stub(monkeypatch, bodies):
    """Stub generators.shortpost.generate with per-call bodies;
    stub the similarity guard and the recent-posts write."""
    seen = {"calls": 0, "max_tokens": [], "recorded": []}

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        seen["calls"] += 1
        seen["max_tokens"].append(kwargs.get("max_tokens"))
        assert kwargs.get("output_format") == "json"
        return bodies[min(seen["calls"] - 1, len(bodies) - 1)]

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent",
                        lambda post: seen["recorded"].append(post))
    return seen


def test_generate_shortpost_returns_shortpost_shape(monkeypatch):
    seen = _shortpost_stub(
        monkeypatch,
        ["Forty-four million changed hands, yet the price barely "
         "moved. Sometimes the loudest rooms reveal the least "
         "about who is actually leaving, and nobody at the table "
         "looked up."])
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT)
    assert result is not None
    assert result["angle"] == "shortpost"
    assert result["post"].startswith("$HYPE: ")
    assert len(result["post"]) <= 280
    assert seen["max_tokens"] == [2000]
    assert seen["recorded"] == [result["post"]]
    assert seen["calls"] == 1


def test_generate_shortpost_retries_once_on_validation_failure(
        monkeypatch):
    seen = _shortpost_stub(monkeypatch, [
        # Attempt 1: 3 numbers — over the 2-number cap — fails.
        "$67.97 on $44.7M of volume, up 0.5%, and the room went "
        "quiet while everyone kept talking about the move and "
        "the tape and the crowd and the noise and the day and "
        "the week and the month and the year and the whole story "
        "of the market and everything else that happened.",
        # Attempt 2: clean (28 words — clears the floor).
        "Forty-four million changed hands, yet the price barely "
        "moved. Sometimes the loudest rooms reveal the least "
        "about who is actually leaving, and nobody at the table "
        "looked up.",
    ])
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT)
    assert result is not None
    assert result["post"] == (
        "$HYPE: Forty-four million changed hands, yet the price "
        "barely moved. Sometimes the loudest rooms reveal the least "
        "about who is actually leaving, and nobody at the table "
        "looked up.")
    assert seen["calls"] == 2


def test_generate_shortpost_rejects_after_three_failures(monkeypatch):
    seen = _shortpost_stub(monkeypatch, [
        "will rise from here, buy the dip.",
        "will rise from here, buy the dip.",
    ])
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT)
    assert result is None
    assert seen["calls"] == 3


# --------------------------------------------------- routing
def test_generate_post_routes_to_shortpost_by_default(monkeypatch):
    """The 2 Dec bypass, fixed: mode=None + NOTES_ENABLED=true
    used to fall through to the old JSON path. With the new
    path on (default), the same call generates a short post."""
    seen = _shortpost_stub(
        monkeypatch,
        ["Forty-four million changed hands, yet the price barely "
         "moved. Sometimes the loudest rooms reveal the least "
         "about who is actually leaving, and nobody at the table "
         "looked up."])
    monkeypatch.setattr(pg, "NOTES_ENABLED", True)
    monkeypatch.setattr(pg, "SHORTPOST_ENABLED", True)
    result = generate_post(HYPE_TOKEN, "HOT", {}, mode=None,
                           snapshot_dict=HYPE_SNAPSHOT)
    assert result is not None
    assert result["angle"] == "shortpost"
    assert result["post"].startswith("$HYPE: ")
    assert seen["calls"] == 1


def test_generate_post_flag_off_falls_back_to_json(monkeypatch):
    """Flag off restores the pre-3-Dec behavior exactly: the old
    JSON path runs (reaction angle echoes, old validator)."""
    post = (
        "$XYZ climbed 5.0% to $1.50 on $1.0M of volume while the "
        "wider market stayed quiet, and the crowd is already "
        "treating the move as the start of a new trend. The tape "
        "shows steady buying with no fresh catalyst and no shift "
        "in the wider market, just patient hands accumulating a "
        "familiar range while everyone else waited for a reason. "
        "That is exactly when a consensus gets comfortable, and "
        "comfort is when a story stops being tested. The prevailing "
        "read is that buyers have taken control, but control bought "
        "on thin news is rented, not owned, and the same hands "
        "that lifted the price can step back without warning. I "
        "would be wrong if buyers keep the price above $1.50 while "
        "volume runs clearly stronger than $1.0M, absorbing each "
        "dip instead of chasing the open. Until then the crowded "
        "long is the fragile side. Is this a breakout, or just a "
        "crowded trade waiting for a reason to unwind?")
    reply = json.dumps({
        "event": "XYZ climbed",
        "fact": "+5.0% to $1.50 on $1.0M volume",
        "interpretation": "buyers are showing up steadily",
        "angle": "smug",
        "post": post,
    })

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        return reply

    monkeypatch.setattr(pg, "generate", fake)
    monkeypatch.setattr(pg, "NOTES_ENABLED", True)
    monkeypatch.setattr(pg, "SHORTPOST_ENABLED", False)
    # The old path's similarity guard reads the in-memory
    # recent-posts deque: stub it (and the write) so this test
    # cannot poison test_notes.py's identical XYZ post when the
    # files run in the other order.
    monkeypatch.setattr(pg, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(pg, "add_to_recent", lambda post: None)
    # mode=None + Notes on is the exact 2 Dec bypass input: with
    # the flag off, the Notes branch cannot fire (it needs a
    # mode) and the old JSON path runs.
    result = generate_post(XYZ_TOKEN, "GAINERS", {},
                           reaction=("smug", "SMUG TEXT"), mode=None,
                           snapshot_dict=XYZ_SNAPSHOT)
    assert result is not None
    assert result["post"].startswith("$XYZ")
    assert result["angle"] == "smug"
    assert not result["angle"].startswith("notes:")
    assert not result["angle"].startswith("shortpost")


# --------------------------------------------------- experiment decoupling
def test_experiment_flag_on_activates_without_window(
        monkeypatch, tmp_path):
    """Root cause #1, fixed: the experiment no longer dies with
    the window. Flag on + no window -> active, plan returned."""
    import schedulers.experiment as exp

    monkeypatch.setattr(exp, "EXPERIMENT_ACTIVE", True)
    monkeypatch.delenv("EXPERIMENT_POST_WINDOW", raising=False)
    assert exp.experiment_active() is True
    plan = exp.current_day_plan(csv_path=str(tmp_path / "posts.csv"))
    assert plan is not None
    assert plan["mode"] in exp.EXPERIMENT_MODES


def test_experiment_flag_off_stays_inactive_without_window(
        monkeypatch, tmp_path):
    """Flag off preserves the old opt-in behavior: no window ->
    inactive, no plan."""
    import schedulers.experiment as exp

    monkeypatch.setattr(exp, "EXPERIMENT_ACTIVE", False)
    monkeypatch.delenv("EXPERIMENT_POST_WINDOW", raising=False)
    assert exp.experiment_active() is False
    assert exp.current_day_plan(
        csv_path=str(tmp_path / "posts.csv")) is None
