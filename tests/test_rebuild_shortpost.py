"""Short-post rebuild layer (spec §5.2/§7.2/§8.1/§8.2/§8.4):
angle contracts + sentence targets, Minimalist 18-word floor,
image-family window, anchor temporary ban, opening-class ban.
Every lever is flag-gated; flag-off prompt/validation is exact."""
import generators.shortpost as sp
from generators.shortpost import (
    ANGLE_CONTRACTS,
    ANGLE_LENS_FRAMING,
    _opening_ban,
    _retry_hint,
    build_shortpost_prompt,
    validate_shortpost,
)

TOKEN = {
    "symbol": "NOVA",
    "price": 1.35,
    "price_change_percent": 4.2,
    "volume_24h": 106_000_000,
    "high_24h": 1.42,
    "low_24h": 1.28,
    "btc_change_24h": 2.1,
    "volume_ratio_7d": 3.2,
}
SNAPSHOT = {"symbol": "NOVA", "price": 1.35, "change_24h": 4.2}

# 20 words: above the Minimalist floor (18), below the standard
# floor (25). No numbers, no banned phrases, no image family.
TWENTY_WORDS = (
    "$NOVA: The tape stayed orderly through the whole session "
    "and the close arrived without any real change in character "
    "at all today.")
# 26 words with a crowd image.
CROWD_POST = (
    "$NOVA: The crowd arrived early and stayed through the "
    "whole session, yet the close looked exactly like the open "
    "and nobody seemed to notice the difference at all.")
# 26 words carrying the seven_day anchor class.
SEVEN_DAY_POST = (
    "$NOVA: Turnover ran well past the seven-day pace through "
    "the whole session, yet the close looked exactly like the "
    "open and nobody seemed to notice it.")


def _entry(**overrides):
    entry = {"device": "direct", "opening_key": "the tape stayed x",
             "closing_key": "and nobody seemed to", "symbol": "OLD"}
    entry.update(overrides)
    return entry


# ------------------------------------------------------- prompt
def test_angle_contracts_are_40_to_60_words():
    for angle, contract in ANGLE_CONTRACTS.items():
        words = len(contract.split())
        assert 40 <= words <= 60, (angle, words)


def test_prompt_without_angle_is_legacy():
    prompt = build_shortpost_prompt(TOKEN, SNAPSHOT)
    assert "One line, two at most." in prompt
    assert "ANGLE CONTRACT" not in prompt
    assert ANGLE_LENS_FRAMING not in prompt
    assert "At least 25 words" in prompt


def test_prompt_angle_lens_framing_one_figure_one_image():
    # Iteration (15 Dec 2026): the lens framing carries the
    # one-figure cap and the image requirement the first
    # contracts lacked (fixture voice collapse + retry 65.7%).
    for angle in ANGLE_CONTRACTS:
        prompt = build_shortpost_prompt(TOKEN, SNAPSHOT, angle=angle)
        assert ANGLE_LENS_FRAMING in prompt, angle
    assert "at most one figure" in ANGLE_LENS_FRAMING
    assert "one human image" in ANGLE_LENS_FRAMING
    assert "never hands or a crowd" in ANGLE_LENS_FRAMING
    # Volume figures shortened with unit letter, never raw digits
    # (iter1 fixture winners cited $95000000 verbatim).
    assert "$95M" in ANGLE_LENS_FRAMING
    assert "never the raw digit" in ANGLE_LENS_FRAMING


def test_retry_hint_too_many_numbers_angle_path_only():
    hint = _retry_hint("too_many_numbers:3", angle="contrarian")
    assert "at most one figure" in hint
    # Legacy path keeps the exact old hint.
    assert _retry_hint("too_many_numbers:3") == "Fix ONLY that."


def test_retry_hint_number_exit_ramp_angle_path_only():
    hint = _retry_hint("number_not_in_snapshot:['9.9%']",
                       angle="observer")
    assert "no figures at all" in hint
    legacy = _retry_hint("number_not_in_snapshot:['9.9%']")
    assert "no figures at all" not in legacy


def test_retry_hint_image_family_keeps_an_image():
    hint = _retry_hint("image_family_reused:crowd",
                       angle="observer")
    assert "different image" in hint
    assert "or none" not in hint


def test_prompt_angle_contract_and_sentence_target():
    cases = {
        "observer": "Two sentences.",
        "contrarian": "Two or three sentences.",
        "skeptic": "Three short sentences.",
        "minimalist": "One sentence only.",
        "structuralist": "One or two sentences.",
    }
    for angle, line in cases.items():
        prompt = build_shortpost_prompt(TOKEN, SNAPSHOT, angle=angle)
        assert line in prompt, angle
        assert "One line, two at most" not in prompt
        assert ANGLE_CONTRACTS[angle] in prompt


def test_prompt_minimalist_floor_18_others_25():
    prompt = build_shortpost_prompt(TOKEN, SNAPSHOT,
                                    angle="minimalist")
    assert "At least 18 words" in prompt
    prompt = build_shortpost_prompt(TOKEN, SNAPSHOT, angle="observer")
    assert "At least 25 words" in prompt


def test_prompt_opening_ban_line():
    prompt = build_shortpost_prompt(TOKEN, SNAPSHOT, angle="observer",
                                    opening_ban="a_an")
    assert "do not open with 'A ...' or 'An ...'" in prompt
    prompt = build_shortpost_prompt(TOKEN, SNAPSHOT, angle="observer")
    assert "Opening shape" not in prompt


def test_prompt_image_families_in_avoid_block():
    used = [_entry(image_family="crowd"),
            _entry(image_family="none")]
    prompt = build_shortpost_prompt(TOKEN, SNAPSHOT,
                                    used_devices=used)
    assert "image families: crowd" in prompt
    # Legacy entries (no image_family) keep the block unchanged.
    prompt = build_shortpost_prompt(TOKEN, SNAPSHOT,
                                    used_devices=[_entry()])
    assert "image families" not in prompt


# --------------------------------------------------- word floor
def test_minimalist_floor_18_vs_25(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_ANGLES", True)
    ok, _ = validate_shortpost(TWENTY_WORDS, "NOVA", TOKEN,
                               angle="minimalist")
    assert ok
    ok, reason = validate_shortpost(TWENTY_WORDS, "NOVA", TOKEN,
                                    angle="observer")
    assert not ok and reason.startswith("too_short_words")
    ok, reason = validate_shortpost(TWENTY_WORDS, "NOVA", TOKEN)
    assert not ok and reason.startswith("too_short_words")


def test_minimalist_floor_needs_flag(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_ANGLES", False)
    ok, reason = validate_shortpost(TWENTY_WORDS, "NOVA", TOKEN,
                                    angle="minimalist")
    assert not ok and reason.startswith("too_short_words")


# ---------------------------------------------- image-family window
def test_image_family_reused_within_last_three(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", True)
    used = [_entry(image_family="crowd")]
    ok, reason = validate_shortpost(CROWD_POST, "NOVA", TOKEN,
                                    used=used)
    assert not ok and reason == "image_family_reused:crowd"


def test_image_family_outside_window_passes(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", True)
    used = [_entry(image_family="crowd"),
            _entry(image_family="room"),
            _entry(image_family="hands"),
            _entry(image_family="tide_weather")]
    ok, reason = validate_shortpost(CROWD_POST, "NOVA", TOKEN,
                                    used=used)
    assert ok, reason


def test_image_family_check_needs_flag(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", False)
    used = [_entry(image_family="crowd")]
    ok, reason = validate_shortpost(CROWD_POST, "NOVA", TOKEN,
                                    used=used)
    assert ok, reason


def test_image_family_none_never_reused(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", True)
    used = [_entry(image_family="none")]
    ok, reason = validate_shortpost(TWENTY_WORDS.replace(
        "The tape", "The tape"), "NOVA", TOKEN, used=used,
        angle="minimalist")
    # 20 words fails the 25 floor (angles flag off here), but the
    # failure must not be the image-family check.
    assert reason.startswith("too_short_words")


# --------------------------------------------------- anchor ban
def test_anchor_banned_after_three_of_last_ten(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SCORING", True)
    used = [_entry(anchor_classes=["seven_day"]) for _ in range(3)]
    ok, reason = validate_shortpost(SEVEN_DAY_POST, "NOVA", TOKEN,
                                    used=used)
    assert not ok and reason == "anchor_banned:seven_day"


def test_anchor_not_banned_below_three(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SCORING", True)
    used = [_entry(anchor_classes=["seven_day"]) for _ in range(2)]
    ok, reason = validate_shortpost(SEVEN_DAY_POST, "NOVA", TOKEN,
                                    used=used)
    assert ok, reason


def test_anchor_ban_window_slides(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SCORING", True)
    # Three seven_day entries, but all older than the last 10.
    used = ([_entry(anchor_classes=["seven_day"]) for _ in range(3)]
            + [_entry(anchor_classes=[]) for _ in range(10)])
    ok, reason = validate_shortpost(SEVEN_DAY_POST, "NOVA", TOKEN,
                                    used=used)
    assert ok, reason


def test_anchor_ban_needs_flag(monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SCORING", False)
    used = [_entry(anchor_classes=["seven_day"]) for _ in range(3)]
    ok, reason = validate_shortpost(SEVEN_DAY_POST, "NOVA", TOKEN,
                                    used=used)
    assert ok, reason


# ------------------------------------------------- opening ban
def test_opening_ban_majority_of_last_five():
    used = [_entry(opening_class="a_an") for _ in range(3)] + \
           [_entry(opening_class="the") for _ in range(2)]
    assert _opening_ban(used) == "a_an"
    used = [_entry(opening_class="a_an") for _ in range(2)] + \
           [_entry(opening_class="the") for _ in range(2)] + \
           [_entry(opening_class="pronoun")]
    assert _opening_ban(used) is None


def test_opening_ban_legacy_entries_and_longform_excluded():
    # Legacy entries classify from the opening key's first word.
    used = [_entry(opening_key="a quiet tape held")
            for _ in range(3)]
    assert _opening_ban(used) == "a_an"
    # Longform entries do not count toward the short-post ban.
    used = [_entry(opening_class="a_an", fmt="longform")
            for _ in range(3)]
    assert _opening_ban(used) is None
