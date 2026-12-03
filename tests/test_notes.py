# tests/test_notes.py — THE UNWRITTEN NOTES (production short-form).
"""Registry (six families, exact images), relationship -> family
mapping, the deterministic classifier (the 29 Nov sample keys
reproduce 4/5 — ETH classifies momentum, its sample key was
news-driven strength), the avoid-list store (family last 3, image
last 5), deterministic ticker insertion, the Notes prompt (framework
verbatim, only the assigned image), and validation (length, no
numbers, no direction words, one metaphor)."""
import pytest

from generators.notes import (
    NOTES_BODY_MAX_CHARS,
    NOTES_FAMILY_AVOID_LAST,
    NOTES_FRAMEWORK,
    NOTES_IMAGE_AVOID_LAST,
    NOTES_MAX_CHARS,
    NOTE_FAMILIES,
    RELATIONSHIP_FAMILIES,
    RELATIONSHIP_LABELS,
    build_notes_prompt,
    choose_family_and_image,
    classify_relationships,
    insert_ticker,
    recent_note_uses,
    record_note_use,
    signals_from,
    validate_note,
)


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


def test_families_match_the_spec_exactly():
    assert NOTE_FAMILIES == {
        "Architecture": ["foundation", "pillar", "ruin"],
        "Nature": ["root", "storm", "season", "soil"],
        "Time": ["clock", "waiting", "passing season"],
        "Human condition": ["ambition", "patience", "trust"],
        "Physics": ["gravity", "pressure", "balance"],
        "Civilization": ["kingdom", "legacy", "civilization"],
    }


def test_mapping_covers_every_relationship_with_a_real_family():
    assert set(RELATIONSHIP_FAMILIES) == set(RELATIONSHIP_LABELS)
    for family in RELATIONSHIP_FAMILIES.values():
        assert family in NOTE_FAMILIES
    # Every family is reachable from some relationship.
    assert set(RELATIONSHIP_FAMILIES.values()) == set(NOTE_FAMILIES)


def test_avoid_list_windows_are_the_proposed_values():
    # PROPOSAL (parent agent, not yet confirmed by zyel): family
    # not repeated within the last 3 Notes, image within the last 5.
    # Named constants so the values are one-line changes.
    assert NOTES_FAMILY_AVOID_LAST == 3
    assert NOTES_IMAGE_AVOID_LAST == 5


def test_framework_is_verbatim():
    for line in (
        "At least 1 valid ticker; at most 280 characters including "
        "ticker and spaces.",
        "Meaning from verified current market conditions in the "
        "research pack.",
        "Never state price movements, percentages, statistics, or "
        "bullish/bearish direction.",
        "One central metaphor, never explained.",
        "An enigmatic philosophical observation, restrained natural "
        "English, no forced archaic language, no generic AI wisdom.",
        "Data Integrity: identify the most meaningful relationship "
        "first — momentum vs participation; strength vs "
        "sustainability; attention vs conviction; relative "
        "performance vs broader market; recovery vs unresolved "
        "weakness; silence vs accumulation of pressure.",
        "Output = only the finished post, no title, no explanation, "
        "no hashtags, no alternatives.",
        "Quality Test: intriguing alone, recognizable against the "
        "data.",
    ):
        assert line in NOTES_FRAMEWORK


# --- Classifier: the 29 Nov sample snapshots --------------------

def _signals(change, vol, rp, rw, btc_rel, news=False):
    return {"change": change, "volume_ratio": vol,
            "range_position": rp, "range_width_pct": rw,
            "btc_relative": btc_rel, "has_news": news}


def test_classifier_reproduces_the_sample_keys():
    # BTC: slipped below $60k on 0.48x volume, catalyst present.
    assert classify_relationships(
        _signals(-1.18, 0.48, 0.34, 2.2, 0.0, news=True))[0] \
        == "momentum_vs_participation"
    # SOL: quiet drift, no catalyst, mid-range.
    assert classify_relationships(
        _signals(-1.32, 0.55, 0.43, 2.7, -0.15))[0] \
        == "silence_vs_pressure"
    # WLFI: token-specific collapse 9.35 points beyond BTC.
    assert classify_relationships(
        _signals(-10.53, 2.09, 0.31, 37.6, -9.35, news=True))[0] \
        == "relative_vs_market"
    # OP: 4x volume, price pinned at range position 0.21.
    assert classify_relationships(
        _signals(-2.75, 4.00, 0.21, 17.4, -1.57))[0] \
        == "attention_vs_conviction"
    # ETH classifies momentum, NOT its sample key (strength vs
    # sustainability): that key was driven by the staking-ETF
    # headlines, which numbers alone cannot see. The classifier
    # is a numbers heuristic; the divergence is documented, not
    # hidden.
    assert classify_relationships(
        _signals(-1.35, 0.53, 0.42, 2.9, -0.18, news=True))[0] \
        == "momentum_vs_participation"


def test_classifier_strength_recovery_and_default():
    assert "strength_vs_sustainability" in classify_relationships(
        _signals(12.0, 1.2, 0.85, 40.0, 2.0))
    assert "recovery_vs_weakness" in classify_relationships(
        _signals(5.0, 1.0, 0.30, 25.0, 1.0))
    # A flat, mid-range tape with no signal is the default.
    assert classify_relationships(_signals(0.5, 1.0, 0.5, 10.0, 0.5)) \
        == ["attention_vs_conviction"]


def test_signals_from_prefers_the_snapshot_dict():
    token = {"symbol": "T", "price_change_percent": 1.0,
             "volume_ratio_7d": 1.0, "btc_change_24h": 0.5,
             "high_24h": 1.2, "low_24h": 0.8, "price": 1.0}
    snap = {"change_24h": 5.0, "volume_ratio": 2.0,
            "btc_relative": 4.5, "range_position": 0.6,
            "range_width_pct": 40.0}
    sig = signals_from(token, snap)
    assert sig["change"] == 5.0
    assert sig["volume_ratio"] == 2.0
    assert sig["btc_relative"] == 4.5
    assert sig["range_width_pct"] == 40.0
    # Token-only fallback: btc_relative derived, range width
    # derived from (high - low) / price * 100.
    sig = signals_from(token, None)
    assert sig["change"] == 1.0
    assert sig["btc_relative"] == 0.5
    assert sig["range_width_pct"] == pytest.approx(40.0)


# --- Avoid-list store + choice ----------------------------------

def test_store_round_trip(tmp_path):
    store = str(tmp_path / "notes.json")
    assert recent_note_uses(path=store) == []
    record_note_use("Time", "clock", path=store)
    record_note_use("Nature", "root", path=store)
    assert recent_note_uses(path=store) == [
        {"family": "Time", "image": "clock"},
        {"family": "Nature", "image": "root"},
    ]


def test_choice_skips_a_family_used_in_the_last_3(tmp_path):
    store = str(tmp_path / "notes.json")
    record_note_use("Physics", "pressure", path=store)
    rel, family, image = choose_family_and_image(
        ["momentum_vs_participation", "attention_vs_conviction"],
        path=store)
    # Physics is the top-ranked family but was just used.
    assert (rel, family) == ("attention_vs_conviction",
                             "Human condition")
    assert image == "ambition"


def test_choice_skips_an_image_used_in_the_last_5(tmp_path):
    # The Nature/root use sits 5 back: outside the family window
    # (last 3) but inside the image window (last 5) — so the
    # family is free and only the image is skipped.
    store = str(tmp_path / "notes.json")
    for family, image in (("Nature", "root"),
                          ("Physics", "gravity"),
                          ("Architecture", "foundation"),
                          ("Time", "clock"),
                          ("Human condition", "patience")):
        record_note_use(family, image, path=store)
    rel, family, image = choose_family_and_image(
        ["recovery_vs_weakness"], path=store)
    assert (rel, family, image) == ("recovery_vs_weakness",
                                    "Nature", "storm")


def test_choice_wraps_when_every_ranked_family_was_used(tmp_path):
    store = str(tmp_path / "notes.json")
    for family, image in (("Physics", "pressure"),
                          ("Architecture", "foundation"),
                          ("Human condition", "ambition")):
        record_note_use(family, image, path=store)
    rel, family, image = choose_family_and_image(
        ["momentum_vs_participation", "strength_vs_sustainability",
         "attention_vs_conviction"], path=store)
    # Rotation, not exhaustion: wraps to the first-ranked family
    # and takes its first image not recently used.
    assert (rel, family, image) == ("momentum_vs_participation",
                                    "Physics", "gravity")


# --- Ticker insertion (deterministic, never left to the LLM) -----

def test_insertion_adds_the_ticker_first_when_the_model_omits_it():
    # The 29 Nov $ETH failure shape, fixed in code.
    assert insert_ticker(
        "A door gives way in an empty house; no footsteps follow.",
        "BTC") == "$BTC: A door gives way in an empty house; no " \
        "footsteps follow."


def test_insertion_moves_a_trailing_ticker_to_the_front():
    # The 29 Nov $WLFI shape (ticker at the end).
    assert insert_ticker(
        "A borrowed pillar does not make a house its own. $WLFI",
        "WLFI") == "$WLFI: A borrowed pillar does not make a house " \
        "its own."


def test_insertion_dedupes_a_mid_post_ticker_and_keeps_one():
    assert insert_ticker(
        "The room filled around $OP, but the floor would not hold.",
        "OP") == "$OP: The room filled around, but the floor would " \
        "not hold."


def test_insertion_strips_a_leading_bare_ticker_but_not_bticoin():
    assert insert_ticker("ETH is praised for what it yields.", "ETH") \
        == "$ETH: is praised for what it yields."
    assert insert_ticker("BTCoin is not a ticker.", "BTC") \
        == "$BTC: BTCoin is not a ticker."
    assert insert_ticker('"A closed room where silence gathers."',
                         "SOL") == "$SOL: A closed room where silence " \
        "gathers."


def test_insertion_drops_a_leading_colon_left_by_a_cashtag():
    # 2 Dec re-test: the model wrote "$PORTAL: ..." / "$BEB: ...";
    # stripping the cashtag left ": ...", which doubled with the
    # prepended "$SYMBOL: ".
    assert insert_ticker(
        "$PORTAL: The clock keeps its own counsel.", "PORTAL") \
        == "$PORTAL: The clock keeps its own counsel."
    assert insert_ticker(
        "$BEB: The token's foundation rests on active participation.",
        "BEB") == "$BEB: The token's foundation rests on active " \
        "participation."


# --- Validation ---------------------------------------------------

def _valid_note():
    return "$BTC: A door gives way in an empty house; no footsteps " \
        "follow the foundation."


def test_validate_note_passes_a_clean_note():
    ok, text = validate_note(_valid_note(), "BTC", "foundation")
    assert ok is True
    assert len(text) <= NOTES_MAX_CHARS


def test_validate_note_rejects_numbers_percentages_and_direction():
    assert validate_note(
        "$BTC: The foundation holds at 60000.", "BTC",
        "foundation")[0] is False
    assert validate_note(
        "$BTC: The foundation holds at sixty percent.", "BTC",
        "foundation")[1] == "has_percentage"
    assert validate_note(
        "$BTC: The foundation surged through the night.", "BTC",
        "foundation")[1] == "direction_word:surged"
    assert validate_note(
        "$BTC: " + "x" * (NOTES_MAX_CHARS + 1), "BTC",
        "foundation")[1].startswith("too_long_")


def test_validate_note_requires_the_assigned_image_and_no_other():
    assert validate_note(
        "$BTC: A door gives way in an empty house.", "BTC",
        "foundation")[1] == "missing_image:foundation"
    assert validate_note(
        "$BTC: A storm shakes the foundation.", "BTC",
        "foundation")[1] == "other_family_image:storm"


def test_validate_note_passing_season_does_not_trip_season():
    # "passing season" (Time) contains "season" (Nature) — the
    # assigned phrase is removed before the other-family scan.
    # (The text must not carry a second Time image such as "clock":
    # one central metaphor means exactly one image.)
    ok, _ = validate_note(
        "$SOL: The room that stopped while the passing season went "
        "on.", "SOL", "passing season")
    assert ok is True


def test_validate_note_rejects_editorial_violations_and_leaks():
    assert validate_note(
        "$BTC: The tide circles the foundation.", "BTC",
        "foundation")[1] == "editorial_violation:the tide"
    assert validate_note(
        "$BTC: Let's draft: the foundation holds.", "BTC",
        "foundation")[1] == "reasoning_leak"


def test_validate_note_requires_the_ticker_first_and_once():
    assert validate_note(
        "A door gives way by the foundation.", "BTC",
        "foundation")[1] == "ticker_not_first"
    assert validate_note(
        "$BTC: The $BTC foundation.", "BTC",
        "foundation")[1] == "ticker_count"


def test_validate_note_rejects_a_bare_decimal_without_mangling_it():
    """Regression guard (a): a Note body with a bare decimal is
    rejected for having a number — it is NEVER $-mangled. The
    Notes path does not run proofread_post."""
    body = "range position 0.2146, the foundation holds."
    inserted = insert_ticker(body, "ROBO")
    assert "$0.2146" not in inserted
    assert "0.2146" in inserted
    ok, reason = validate_note(inserted, "ROBO", "foundation")
    assert ok is False
    assert reason == "has_number"


# --- Prompt -------------------------------------------------------

def test_prompt_is_framework_verbatim_with_only_the_assigned_image():
    token = {"symbol": "SOL", "price": 70.12,
             "price_change_percent": -1.32, "volume_24h": 95705753,
             "volume_ratio_7d": 0.55, "range_position": 0.43,
             "btc_change_24h": -1.17}
    snap = {"change_24h": -1.32, "volume_ratio": 0.55,
            "range_position": 0.43, "range_width_pct": 2.7,
            "btc_relative": -0.15}
    prompt = build_notes_prompt(token, snap, "silence_vs_pressure",
                                "Time", "waiting")
    assert NOTES_FRAMEWORK in prompt
    assert '"waiting"' in prompt
    assert "Silence versus accumulation of pressure" in prompt
    assert "Do not include the ticker in your reply" in prompt
    assert str(NOTES_BODY_MAX_CHARS) in prompt
    # The prompt receives ONLY the assigned image — never the full
    # registry (the article registry's rule). "pressure" is exempt
    # from this list: it appears in the relationship label itself
    # ("Silence versus accumulation of pressure", framework
    # wording), not as an offered image.
    for leaked in ("foundation", "pillar", "ruin", "root", "storm",
                   "season", "soil", "clock", "ambition", "patience",
                   "trust", "gravity", "balance",
                   "kingdom", "legacy", "civilization"):
        assert leaked not in prompt.lower()


# --- Switch + orchestration (generate_note / generate_post) ------

def _xyz_token():
    return {"symbol": "XYZ", "price": 1.50, "price_change_percent": 5.0,
            "volume_24h": 1_000_000, "range_position": 0.5}


def _xyz_snapshot():
    return {"change_24h": 5.0, "volume_ratio": 1.0,
            "range_position": 0.5, "range_width_pct": 40.0,
            "btc_relative": 1.0}


def _note_stub(monkeypatch, bodies):
    """Stub generators.notes.generate with per-call bodies.

    Each body is a template with an {image} placeholder; the stub
    reads the assigned image out of the prompt's IMAGERY line, so
    it always uses the image the choice actually assigned (the
    choice re-runs per attempt). Records max_tokens per call."""
    import re

    import generators.notes as notes

    seen = {"max_tokens": [], "calls": 0}

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        seen["max_tokens"].append(kwargs.get("max_tokens"))
        assert kwargs.get("output_format") == "json"
        seen["calls"] += 1
        image = re.search(r'use the image "([^"]+)"', prompt).group(1)
        template = bodies[min(seen["calls"] - 1, len(bodies) - 1)]
        return template.format(image=image)

    monkeypatch.setattr(notes, "generate", fake)
    return seen


def test_notes_switch_on_routes_to_notes(monkeypatch, tmp_path):
    """Flag on: an experiment short-form mode generates a Note —
    same dict shape, angle "notes:<family>:<image>", ticker
    first, 2000-token budget, avoid-list store written."""
    import generators.post_generator as pg
    from generators.post_generator import generate_post

    monkeypatch.setattr(pg, "NOTES_ENABLED", True)
    seen = _note_stub(
        monkeypatch,
        ["A quiet house where the {image} keeps its own counsel."])
    store = str(tmp_path / "notes.json")
    result = generate_post(_xyz_token(), "GAINERS", {},
                           snapshot_dict=_xyz_snapshot(), mode="contrarian",
                           notes_store_path=store)
    assert result is not None
    assert result["post"] == "$XYZ: A quiet house where the ambition " \
        "keeps its own counsel."
    assert result["angle"] == "notes:Human condition:ambition"
    assert result["event"] == "attention_vs_conviction"
    assert seen["max_tokens"] == [2000]
    assert recent_note_uses(path=store) == [
        {"family": "Human condition", "image": "ambition"}]


def test_notes_switch_off_stays_json(monkeypatch):
    """Flag off: the same call takes the JSON short-form path —
    the reaction angle echoes, no Note is produced."""
    import json

    import generators.post_generator as pg
    from generators.post_generator import generate_post

    monkeypatch.setattr(pg, "NOTES_ENABLED", False)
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
        assert kwargs.get("output_format") == "json"
        return reply

    monkeypatch.setattr(pg, "generate", fake)
    result = generate_post(_xyz_token(), "GAINERS", {},
                           reaction=("smug", "SMUG TEXT"),
                           mode="contrarian")
    assert result is not None
    assert result["post"].startswith("$XYZ")
    assert result["angle"] == "smug"
    assert not result["angle"].startswith("notes:")


def test_generate_note_retries_once_on_validation_failure(
        monkeypatch, tmp_path):
    """Attempt 1 fails validation (a number in the body); the
    retry fixes ONLY that and the Note is returned."""
    from generators.notes import generate_note

    seen = _note_stub(monkeypatch, [
        "A quiet house where the {image} holds 60000 stones.",
        "The {image} does not announce itself; it waits.",
    ])
    store = str(tmp_path / "notes.json")
    result = generate_note(_xyz_token(), "GAINERS", {},
                           snapshot_dict=_xyz_snapshot(),
                           store_path=store)
    assert seen["calls"] == 2
    assert result is not None
    assert result["post"] == "$XYZ: The ambition does not announce " \
        "itself; it waits."
    assert result["angle"] == "notes:Human condition:ambition"


def test_generate_note_gives_up_after_two_failures(
        monkeypatch, tmp_path):
    from generators.notes import generate_note

    seen = _note_stub(monkeypatch, [
        "A quiet house where the {image} counts 60000 stones.",
        "A still garden where the {image} counts 60000 stones.",
    ])
    store = str(tmp_path / "notes.json")
    result = generate_note(_xyz_token(), "GAINERS", {},
                           snapshot_dict=_xyz_snapshot(),
                           store_path=store)
    assert seen["calls"] == 2
    assert result is None


def test_generate_note_skips_when_no_insight(monkeypatch, tmp_path):
    """No valid data: the skip runs before any LLM call."""
    from generators.notes import generate_note

    seen = _note_stub(monkeypatch, ["A quiet house."])
    store = str(tmp_path / "notes.json")
    token = {"symbol": "XYZ", "price": 0, "volume_24h": 0}
    assert generate_note(token, "GAINERS", {}, store_path=store) is None
    assert seen["calls"] == 0
