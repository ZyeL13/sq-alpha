# Persona-lock port (23 Dec 2026): anti-slop gate regression tests.
# Source: Antigravity branch fix/core-bugs-and-persona-lock off stale
# main 0174cc6, adapted to the rebuild tree. The shrug fewshot
# failed the Antigravity run; here every good fewshot must pass.
import glob
import json
import os

from generators.quality_gate import find_slop_issue, validate_post
from prompts.styles import SLOP_PHRASES, VOICE_CALIBRATION

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_voice_calibration_persona_lock():
    assert "person who trades" in VOICE_CALIBRATION
    assert "in a world where" in VOICE_CALIBRATION
    assert "let's dive in" in VOICE_CALIBRATION
    assert "never invent" in VOICE_CALIBRATION


def test_slop_phrases_rejected():
    for phrase in ("in a world where", "let's dive in", "as an ai",
                   "delve into", "game-changer"):
        assert phrase in SLOP_PHRASES
        text = f"$ABC moved 5% today, {phrase} the tape shifted."
        assert find_slop_issue(text) is not None


def test_press_release_opener_rejected():
    text = ("We're excited to announce a new chapter for $ABC, "
            "with volume up 40% on the session and price holding.")
    assert find_slop_issue(text) is not None


def test_hedge_stack_rejected_single_hedge_ok():
    stacked = "$ABC might recover, and perhaps buyers return later."
    assert find_slop_issue(stacked) is not None
    single = "$ABC might recover if volume returns to the session."
    assert find_slop_issue(single) is None


def test_clean_post_passes():
    text = ("$DUNE moved 0.4% on $2.1M volume, roughly a third of its "
            "$6.4M daily average, and closed near the middle of its "
            "24-hour range. Nothing in the session stands out.")
    assert find_slop_issue(text) is None


def test_all_good_fewshots_slop_free():
    files = glob.glob(os.path.join(ROOT, "prompts/fewshot/*.json"))
    assert files
    for path in files:
        data = json.load(open(path))
        for entry in data["good"]:
            assert find_slop_issue(entry["post"]) is None, path


def test_validate_post_rejects_slop():
    text = ("$ABC gained 7.9% on $34.2M volume today. Furthermore, "
            "the move matters because participation doubled in a "
            "single session while the wider market barely moved.")
    ok, reason = validate_post(text, "ABC")
    assert not ok
    assert "Slop" in reason


# Audit round 6 B1: the slop gate must be wired into the
# generation-path validators (validate_shortpost / validate_note),
# not only the pool backstop, so the retry loop re-rolls slop and
# DRAFT_POOL_SIZE=1 cannot finalize it.
def test_validate_shortpost_rejects_slop():
    from generators.shortpost import validate_shortpost
    text = ("$XYZ: Furthermore, the room stayed quiet while hands "
            "passed the same coins between tables, and nobody at "
            "the door looked up from the ledger they kept.")
    ok, reason = validate_shortpost(text, "XYZ", {}, None, {})
    assert not ok
    assert reason.startswith("slop_violation:"), reason


def test_validate_note_rejects_slop():
    from generators.notes import validate_note
    text = ("$BTC: Furthermore, a door gives way in an empty "
            "house; no footsteps follow the foundation.")
    ok, reason = validate_note(text, "BTC", "foundation")
    assert not ok
    assert reason.startswith("slop_violation:"), reason


def test_slop_substring_false_positive_fixed():
    # "as an airdrop" contains the substring "as an ai"; word-
    # boundary matching must not reject it, while the real
    # phrase still rejects.
    clean = ("$ABC arrived as an airdrop for early wallets, and "
             "the room has been quiet since the distribution.")
    assert find_slop_issue(clean) is None
    assert find_slop_issue("As an AI, I cannot say.") is not None


def test_slop_curly_apostrophe_variant_rejected():
    text = "Let\u2019s dive in and see what the tape is doing today."
    assert find_slop_issue(text) is not None
