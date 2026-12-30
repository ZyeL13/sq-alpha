"""Tests for the device-diversity ledger (template correction,
4 Dec 2026): the classifier, the opening/closing keys, the
tolerant file store, and the validator's reuse checks.

The ledger is deterministic code, not an LLM call: a post's
device / opening / closing may not repeat within the last 3
recorded short posts. "direct" is never a reuse.
"""
import json

import generators.shortpost as sp
from generators.shortpost import (
    build_shortpost_prompt,
    classify_device,
    closing_key,
    generate_shortpost,
    is_shape_b_opening,
    opening_key,
    recent_devices,
    record_device_use,
    validate_shortpost,
)
from tests.test_shortpost import (
    HYPE_SNAPSHOT,
    HYPE_TOKEN,
    _shortpost_stub,
)

# NOTE (8 Dec 2026): every fixture below is padded past the
# 25-word floor with a device-neutral second sentence. The tails
# avoid every device trigger (bitcoin, room/quiet/voice,
# linger, rhythm/pulse, volume/the-tape leads) and each has a
# distinct closing key, so ledger tests still see distinct
# closings. Leads are untouched, so devices are unchanged.
BTC_POST = ("$AT: Bitcoin slipped while AT stayed near the day's "
            "high. Evening came the way morning left, with "
            "nothing new to add and nothing left to take.")
VOLUME_POST = ("$MEME: Volume ran nearly seven times its weekly pace, "
               "yet price sits in the lower part of a wide range. "
               "The day ended where it started, with nothing new "
               "to add.")
ROOM_POST = ("$WLFI: The slide is sharp, but the room is unusually "
             "quiet. The afternoon folded the way it opened, with "
             "nothing new to add and nothing left.")
LINGER_POST = ("$HYPE: A little green, still lingering near the "
               "floor. The hours passed the way they began, with "
               "nothing new to add and nothing left to take.")
DIRECT_POST = ("$STRK: More traffic than usual, with price still "
               "pressed near the day's floor. Night arrived the "
               "way daylight left, with nothing new to add or take today.")
RANGE_POST = ("$T: Near the day's low, it barely moved all session. "
              "Morning broke the way night ended, with nothing new "
              "to add and nothing left to take.")

# TREE (LOSERS) — the recorded run-4 snapshot (5 Dec 2026 final
# review): change_24h -7.473%, BTC change -1.849%,
# BTC-relative -5.624. All three run-4 attempts cited true
# magnitudes with the minus sign dropped and were correctly
# rejected by the sign-sensitive number matcher.
TREE_TOKEN = {
    "symbol": "TREE",
    "price": 0.026,
    "price_change_percent": -7.473,
    "volume_24h": 849849.65715,
    "volume_ratio_7d": 2.2976443227990577,
    "volume_7d_avg": 369878.6834485714,
    "high_24h": 0.0283,
    "low_24h": 0.0251,
    "btc_change_24h": -1.849,
    "range_position": 0.28,
    "news_catalyst": None,
    "market_cap": None,
}
TREE_SNAPSHOT = {
    "symbol": "TREE",
    "price": 0.026,
    "change_24h": -7.473,
    "volume_24h": 849849.65715,
    "high": 0.0283,
    "low": 0.0251,
    "volume_ratio": 2.2976443227990577,
    "volume_7d_avg": 369878.6834485714,
    "range_position": 0.28124999999999956,
    "range_width_pct": 12.3076923076923,
    "btc_change": -1.849,
    "btc_relative": -5.624,
}


# --------------------------------------------------- classifier
def test_classify_device_covers_each_family():
    assert classify_device(BTC_POST) == "btc_contrast_open"
    assert classify_device(VOLUME_POST) == "volume_lead"
    assert classify_device(ROOM_POST) == "room_quiet"
    assert classify_device(LINGER_POST) == "linger"
    assert classify_device(DIRECT_POST) == "direct"
    assert classify_device(RANGE_POST) == "range_lead"


def test_classify_device_lead_shape_wins():
    # "Volume ran..." that mentions quiet later is a volume lead,
    # not a quiet-room post — the lead shape is the device.
    assert classify_device(
        "$T: Volume ran twice its weekly pace on a quiet tape."
    ) == "volume_lead"
    # "The room went quiet..." is a quiet-room device, not a
    # volume lead — "the room" is not in the volume-lead pattern.
    assert classify_device(
        "$T: The room went quiet while the tape kept talking."
    ) == "room_quiet"
    # BTC mentioned later in the post is not a BTC-contrast
    # opener — only the first sentence counts.
    assert classify_device(
        "$T: It held near the high while Bitcoin slipped."
    ) == "btc_contrast_open"
    assert classify_device(
        "$T: It held near the high. Bitcoin slipped elsewhere."
    ) == "direct"


def test_opening_and_closing_keys():
    post = ("$T: Volume ran twice its pace. The move stayed small "
            "and the tape went quiet.")
    assert opening_key(post) == "volume ran twice its"
    assert closing_key(post) == "the move stayed small"


# --------------------------------------------------- ledger store
def test_ledger_round_trip_and_window(tmp_path):
    path = str(tmp_path / "devices.json")
    assert recent_devices(path) == []
    record_device_use(BTC_POST, "AT", path)
    record_device_use(VOLUME_POST, "MEME", path)
    uses = recent_devices(path)
    assert [u["device"] for u in uses] == [
        "btc_contrast_open", "volume_lead"]
    assert uses[0]["opening_key"] == "bitcoin slipped while at"
    assert uses[0]["symbol"] == "AT"
    # Only the last 5 are kept.
    for i in range(5):
        record_device_use(DIRECT_POST, "STRK", path)
    assert len(recent_devices(path)) == 5


def test_ledger_tolerant_reads(tmp_path):
    path = str(tmp_path / "devices.json")
    # Missing file reads as empty.
    assert recent_devices(path) == []
    # Corrupt JSON reads as empty, does not raise.
    path = str(tmp_path / "bad.json")
    open(path, "w").write("{not json")
    assert recent_devices(path) == []
    # Non-list JSON reads as empty.
    path = str(tmp_path / "obj.json")
    json.dump({"device": "direct"}, open(path, "w"))
    assert recent_devices(path) == []
    # Entries missing a key are dropped, valid ones kept.
    path = str(tmp_path / "mixed.json")
    json.dump([{"device": "direct"},
               {"device": "linger", "opening_key": "a b c d",
                "closing_key": "e f g h", "symbol": "X"}],
              open(path, "w"))
    assert [u["device"] for u in recent_devices(path)] == ["linger"]


def test_record_leaves_no_tmp_files(tmp_path):
    """The write is atomic (temp file + os.replace): after
    recording, no temp file is left behind and the store
    parses as a complete list."""
    path = str(tmp_path / "devices.json")
    record_device_use(BTC_POST, "AT", path)
    record_device_use(VOLUME_POST, "MEME", path)
    assert [p.name for p in tmp_path.iterdir()
            if p.name.endswith(".tmp")] == []
    assert [u["symbol"] for u in recent_devices(path)] == [
        "AT", "MEME"]


def test_concurrent_record_threads_keep_both_entries(tmp_path):
    """Final review (5 Dec 2026): two processes recording at
    the same instant reproduced a lost entry AND a store file
    with interleaved JSON on the unlocked code. The record
    now runs under an exclusive lock, so two threads released
    by the same barrier must both land in the store."""
    import threading

    for i in range(10):
        path = str(tmp_path / f"devices-{i}.json")
        for post, sym in ((BTC_POST, "A"), (VOLUME_POST, "B"),
                          (ROOM_POST, "C"), (LINGER_POST, "D")):
            record_device_use(post, sym, path)
        barrier = threading.Barrier(2)
        threads = []
        for post, sym in (
                ("$EEE: It rose on heavy volume, near the high.",
                 "EEE"),
                ("$FFF: It slipped, then steadied near the low.",
                 "FFF")):
            def _record(p=post, s=sym):
                barrier.wait()
                record_device_use(p, s, path)

            threads.append(threading.Thread(target=_record))
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        syms = [u["symbol"] for u in recent_devices(path)]
        assert "EEE" in syms and "FFF" in syms, syms


# --------------------------------------------------- validator reuse
def _used(*posts):
    return [{"device": classify_device(p),
             "opening_key": opening_key(p),
             "closing_key": closing_key(p),
             "symbol": "T"} for p in posts]


def test_validate_rejects_device_reuse_within_window():
    used = _used(BTC_POST)
    ok, reason = validate_shortpost(
        "$SOL: Bitcoin slipped; it stayed near the high. Dusk "
        "settled the way dawn arrived, with nothing new to add "
        "and nothing left to take from the day.",
        "SOL", used=used)
    assert (ok, reason) == (False, "device_reused:btc_contrast_open")


def test_validate_allows_device_reuse_outside_window():
    used = _used(BTC_POST, VOLUME_POST, ROOM_POST, LINGER_POST)
    # BTC was 4 posts ago — outside the window of 3.
    ok, _ = validate_shortpost(
        "$SOL: Bitcoin slipped; it stayed near the high. Dusk "
        "settled the way dawn arrived, with nothing new to add "
        "and nothing left to take from the day.",
        "SOL", used=used)
    assert ok


def test_validate_direct_is_never_a_reuse():
    used = _used(DIRECT_POST)
    ok, _ = validate_shortpost(
        "$T: A flat tape and a flat price, all session long. Dawn "
        "broke the way dusk ended, with nothing new to add and "
        "nothing left to take from the day.",
        "T", used=used)
    assert ok


def test_validate_rejects_opening_and_closing_reuse():
    # Same opening as the ledger, different device family: the
    # opening check fires on its own (the device check does not
    # mask it — the candidate is "direct", never a device reuse).
    used = _used("$T: More traffic than usual today, and the "
                 "tape stayed flat.")
    ok, reason = validate_shortpost(
        "$T: More traffic than usual today, but price never left "
        "the floor.", "T", used=used)
    assert (ok, reason) == (False, "opening_reused")
    # Same closing, different device: the closing check fires.
    used = _used("$T: The tape was busy. The move stayed small "
                 "and the tape went quiet.")
    ok, reason = validate_shortpost(
        "$T: A flat session overall, nothing moved. The move "
        "stayed small all day.", "T", used=used)
    assert (ok, reason) == (False, "closing_reused")


# --------------------------------------------------- prompt ledger block
def test_prompt_names_recent_devices_openings_closings():
    used = _used(BTC_POST, VOLUME_POST)
    prompt = build_shortpost_prompt(
        HYPE_TOKEN, HYPE_SNAPSHOT, category="HOT",
        used_devices=used)
    assert "Recently used" in prompt
    assert "btc_contrast_open" in prompt
    assert "volume_lead" in prompt
    assert "bitcoin slipped while at" in prompt
    # "direct" is never listed as a device — it is always
    # allowed — but a direct post's opening/closing keys still
    # are (opening reuse is enforced for direct posts too).
    prompt = build_shortpost_prompt(
        HYPE_TOKEN, HYPE_SNAPSHOT, category="HOT",
        used_devices=_used(DIRECT_POST))
    assert "Recently used" in prompt
    assert "devices:" not in prompt
    assert "more traffic than usual" in prompt


# --------------------------------------------------- generation ledger
def test_generate_consults_and_records_ledger(monkeypatch, tmp_path):
    store = str(tmp_path / "devices.json")
    record_device_use(BTC_POST, "AT", store)
    seen = _shortpost_stub(
        monkeypatch,
        ["Forty-four million changed hands, yet the price barely "
         "moved. Sometimes the loudest rooms reveal the least "
         "about who is actually leaving, and nobody at the table "
         "looked up."])
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    # The accepted post's device is appended after the prior one.
    uses = recent_devices(store)
    assert [u["device"] for u in uses] == [
        "btc_contrast_open", "direct"]
    assert seen["calls"] == 1


def test_generate_retries_when_device_reused(monkeypatch, tmp_path):
    store = str(tmp_path / "devices.json")
    record_device_use(BTC_POST, "AT", store)
    seen = _shortpost_stub(monkeypatch, [
        # Attempt 1: BTC-contrast opener — reused, rejected.
        "Bitcoin slipped; it stayed near the day's high.",
        # Attempt 2: direct (padded past the 25-word floor).
        "More traffic than usual, with price still near the "
        "day's floor. Night arrived the way daylight left, with "
        "nothing new to add or take today.",
    ])
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    assert result["post"] == ("$HYPE: More traffic than usual, "
                              "with price still near the day's "
                              "floor. Night arrived the way "
                              "daylight left, with nothing new to "
                              "add or take today.")
    assert seen["calls"] == 2
    assert [u["device"] for u in recent_devices(store)] == [
        "btc_contrast_open", "direct"]


def test_retry_note_for_device_reuse_names_the_rewrite(
        monkeypatch, tmp_path):
    """Revised run 1 (4 Dec 2026): after a device_reused
    rejection the model answered the generic 'Fix ONLY that' by
    inventing a precise number (7/9 fails ended
    number_not_in_snapshot on attempt 2). The retry note for a
    reuse failure must name the required rewrite explicitly."""
    store = str(tmp_path / "devices.json")
    record_device_use(BTC_POST, "AT", store)
    prompts = []
    bodies = [
        "Bitcoin slipped; it stayed near the day's high.",
        "More traffic than usual, with price still near the "
        "day's floor. Night arrived the way daylight left, with "
        "nothing new to add or take today.",
    ]

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        prompts.append(prompt)
        return bodies[min(len(prompts) - 1, len(bodies) - 1)]

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent", lambda post: None)
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    assert len(prompts) == 2
    assert "device_reused:btc_contrast_open" in prompts[1]
    assert "different shape" in prompts[1]
    assert "do not invent numbers" in prompts[1]


def test_generate_hides_btc_when_device_banned(
        monkeypatch, tmp_path):
    """generate_shortpost withholds the BTC figures from the
    prompt when btc_contrast_open is in the ledger window, and
    offers them when it is not."""
    store = str(tmp_path / "devices.json")
    prompts = []
    calls = {"n": 0}
    bodies = [
        "More traffic than usual, with price still near the "
        "day's floor. Night arrived the way daylight left, with "
        "nothing new to add or take today.",
        "A flat tape and a flat price, all session long. Dawn "
        "broke the way dusk ended, with nothing new to add and "
        "nothing left to take from the day.",
    ]

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        prompts.append(prompt)
        body = bodies[min(calls["n"], len(bodies) - 1)]
        calls["n"] += 1
        return body

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent", lambda post: None)
    # No BTC in the ledger: BTC figures present.
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    assert "BTC 24h change" in prompts[0]
    # Now ban the BTC device: the next prompt hides the figures.
    record_device_use(BTC_POST, "AT", store)
    prompts.clear()
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    assert "BTC 24h change" not in prompts[0]
    assert "do not mention Bitcoin" in prompts[0]


def test_retry_note_for_number_failure_names_the_figure(
        monkeypatch, tmp_path):
    """Revised run 3 (4 Dec 2026): the model repeated the same
    invented figure on all 3 attempts (SPK kept '1.849%') — the
    code-shaped reason alone does not tell it which figure is
    fabricated. The retry note must name it in plain language."""
    store = str(tmp_path / "devices.json")
    prompts = []
    bodies = [
        "It rose 15% while the tape stayed flat.",
        "More traffic than usual, with price still near the "
        "day's floor. Night arrived the way daylight left, with "
        "nothing new to add or take today.",
    ]

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        prompts.append(prompt)
        return bodies[min(len(prompts) - 1, len(bodies) - 1)]

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent", lambda post: None)
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    assert len(prompts) == 2
    assert "number_not_in_snapshot" in prompts[1]
    assert "15%" in prompts[1]
    assert "not in the DATA" in prompts[1]
    assert "do not invent numbers" in prompts[1]


def test_retry_note_for_sign_dropped_negative_figure(
        monkeypatch, tmp_path):
    """Final review (5 Dec 2026, TREE): the model cited the true
    magnitude with the minus sign dropped (7.473% for -7.473%)
    on all 3 run-4 attempts. The number retry hint must tell it
    to preserve the minus sign or omit the figure — and a retry
    that writes the signed figure must pass validation."""
    store = str(tmp_path / "devices.json")
    prompts = []
    bodies = [
        "It fell 7.473% on more than twice its seven-day "
        "average volume.",
        "It fell -7.473% on more than twice its seven-day "
        "average volume. Evening came the way morning left, "
        "with nothing new to add and nothing left to take.",
    ]

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        prompts.append(prompt)
        return bodies[min(len(prompts) - 1, len(bodies) - 1)]

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent", lambda post: None)
    result = generate_shortpost(TREE_TOKEN, "LOSERS", {},
                                snapshot_dict=TREE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    assert len(prompts) == 2
    assert "number_not_in_snapshot" in prompts[1]
    assert "7.473%" in prompts[1]
    assert "minus sign" in prompts[1]
    assert "omit the figure" in prompts[1]
    assert result["post"] == (
        "$TREE: It fell -7.473% on more than twice its "
        "seven-day average volume. Evening came the way morning "
        "left, with nothing new to add and nothing left to take.")


def test_generate_recovers_on_third_attempt(monkeypatch, tmp_path):
    """The full revised-run-1 failure chain, recovered: attempt
    1 reuses the BTC device, attempt 2 invents a number (15%
    is not in the HYPE snapshot), attempt 3 is direct and
    passes. With one retry this case was a FAIL; with two it
    posts."""
    store = str(tmp_path / "devices.json")
    record_device_use(BTC_POST, "AT", store)
    seen = _shortpost_stub(monkeypatch, [
        "Bitcoin slipped; it stayed near the day's high.",
        "It rose 15% while the tape stayed flat.",
        "More traffic than usual, with price still near the "
        "day's floor. Night arrived the way daylight left, with "
        "nothing new to add or take today.",
    ])
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    assert seen["calls"] == 3
    assert [u["device"] for u in recent_devices(store)] == [
        "btc_contrast_open", "direct"]


# --------------------------------------------------- shape check
# Shape check (6 Dec 2026): a post opening with the SHAPE_B
# formula ('It <word> <number>') is a reuse when the same shape
# opened any of the last 3 recorded posts. The shape, not the
# verb — 'It rose' after 'It jumped' is a reuse, while 'It sat
# near the top' is not. The live incident was SNXXB/ACT
# (5 Dec 2026, both Groq): 'It jumped 17.1%' then
# 'It jumped 16.2%', keys 'it jumped 17 1' vs 'it jumped 16 2'
# — same first 2 tokens, diverge at token 3, so the n=4
# opening key never fired.

SHAPE_B_POST = ("$T: It jumped 17.1% in 24 h, trading near the "
                "top of its range.")
# HYPE figures, all traced to HYPE_SNAPSHOT (change 0.5%,
# volume ratio 1.26): a SHAPE_B post that passes every other
# check, so the shape check is the only thing that can reject
# it when the window holds the shape.
HYPE_SHAPE_B_POST = ("$HYPE: It rose 0.5% while volume ran 1.26 "
                     "times its weekly average. The afternoon "
                     "folded the way it opened, with nothing new "
                     "to add and nothing left.")


def test_is_shape_b_opening():
    assert is_shape_b_opening("$T: It jumped 17.1% in 24 h.")
    assert is_shape_b_opening("$T: It rose 5.7% on heavy volume.")
    assert is_shape_b_opening("$T: It fell 0.696 points less "
                              "than Bitcoin.")
    # 'It' + word + non-number: not the shape.
    assert not is_shape_b_opening(
        "$T: It sat near the top of its range.")
    # Fewer than 3 tokens: not the shape.
    assert not is_shape_b_opening("$T: It fell.")
    # Number in the verb slot: not the shape.
    assert not is_shape_b_opening("$T: It 5% higher all session.")
    # Not an 'it' opening at all.
    assert not is_shape_b_opening(
        "$T: Volume ran twice its weekly pace.")
    assert not is_shape_b_opening("$T: A steep 24-hour slide.")


def test_validate_rejects_shape_reuse_within_window():
    # Different verb, different number — the same shape as the
    # ledger entry. The n=4 opening key does NOT catch this
    # ('it rose 5' vs 'it jumped 17 1'); the shape check must.
    used = _used(SHAPE_B_POST)
    ok, reason = validate_shortpost(
        "$T: It rose 5% while the tape stayed flat.",
        "T", used=used)
    assert (ok, reason) == (False, "shape_reused:it_word_number")


def test_validate_allows_shape_b_when_window_clean():
    used = _used(DIRECT_POST,
                 "$T: A flat tape and a flat price, all session "
                 "long.",
                 "$T: Price barely moved while the tape stayed "
                 "flat.")
    ok, _ = validate_shortpost(
        HYPE_SHAPE_B_POST, "HYPE", token=HYPE_TOKEN,
        snapshot_dict=HYPE_SNAPSHOT, used=used)
    assert ok


def test_validate_allows_shape_b_outside_window():
    # The SHAPE_B entry is 4 posts back — outside the window
    # of 3, same semantics as the device/opening/closing
    # checks.
    used = _used(SHAPE_B_POST, DIRECT_POST,
                 "$T: A flat tape and a flat price, all session "
                 "long.",
                 "$T: Price barely moved while the tape stayed "
                 "flat.")
    ok, _ = validate_shortpost(
        HYPE_SHAPE_B_POST, "HYPE", token=HYPE_TOKEN,
        snapshot_dict=HYPE_SNAPSHOT, used=used)
    assert ok


def test_validate_shape_check_ignores_non_shape_b_it_opening():
    # 'It sat near the top' is an 'it' opening but not SHAPE_B
    # (third token is a word, not a number) — it must pass
    # even with the shape in the window.
    used = _used(SHAPE_B_POST)
    ok, _ = validate_shortpost(
        "$T: It sat near the top of its range all session. "
        "Evening came the way morning left, with nothing new to "
        "add and nothing left to take.",
        "T", used=used)
    assert ok


def test_retry_note_for_shape_reuse_names_the_rewrite(
        monkeypatch, tmp_path):
    """Prompts v3 section 1c: a shape_reused rejection routes to
    the specific "It" hint — the model is told not to open with
    "It" and to open with an image, a noun, or the fact itself —
    instead of the generic 'different shape' reuse hint the other
    reuse failures (device / opening / closing) still get."""
    store = str(tmp_path / "devices.json")
    record_device_use(SHAPE_B_POST, "T", store)
    prompts = []
    bodies = [
        # Attempt 1: SHAPE_B, numbers traced — only the shape
        # check can reject it.
        "It rose 0.5% while volume ran 1.26 times its weekly "
        "average.",
        # Attempt 2: direct (padded past the 25-word floor).
        "More traffic than usual, with price still near the "
        "day's floor. Night arrived the way daylight left, with "
        "nothing new to add or take today.",
    ]

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        prompts.append(prompt)
        return bodies[min(len(prompts) - 1, len(bodies) - 1)]

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent", lambda post: None)
    result = generate_shortpost(HYPE_TOKEN, "HOT", {},
                                snapshot_dict=HYPE_SNAPSHOT,
                                device_store_path=store)
    assert result is not None
    assert len(prompts) == 2
    assert "shape_reused:it_word_number" in prompts[1]
    assert 'Do not open with "It"' in prompts[1]
    assert "different shape" not in prompts[1]
    assert result["post"] == ("$HYPE: More traffic than usual, "
                              "with price still near the day's "
                              "floor. Night arrived the way "
                              "daylight left, with nothing new to "
                              "add or take today.")
