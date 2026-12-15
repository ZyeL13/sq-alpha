"""Article rebuild layer (spec §5.2/§7.2/§8.3): ANGLE CONTRACT
block, worn-title ban routed into multi-field repair, and
title-pattern rotation. Flag-off prompt/behaviour is exact."""
import copy
import json

import generators.post_generator as pg
from generators.post_generator import (
    ARTICLE_ANGLE_CONTRACTS,
    TITLE_PATTERNS,
    build_longform_prompt,
    select_title_pattern,
    worn_title_match,
)
from tests.test_chronicles_longform import (
    PYR_TOKEN,
    _load_chronicle,
    _setup,
    _snapshot,
)


def test_article_angle_contracts_are_40_to_60_words():
    for angle, contract in ARTICLE_ANGLE_CONTRACTS.items():
        words = len(contract.split())
        assert 40 <= words <= 60, (angle, words)


def test_prompt_without_angle_or_pattern_is_legacy():
    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {})
    assert "ANGLE CONTRACT" not in prompt
    assert "TITLE PATTERN" not in prompt


def test_prompt_angle_contract_block():
    for angle, contract in ARTICLE_ANGLE_CONTRACTS.items():
        prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {},
                                       angle=angle)
        assert contract in prompt, angle
        # Layers over arc/stance; D1-D7 part contracts unchanged.
        assert "NARRATIVE FRAME" in prompt
        assert "THE UNWRITTEN CONFLICT" in prompt


def test_prompt_title_pattern_block():
    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {},
                                   title_pattern="does_not_show")
    assert "TITLE PATTERN (code-assigned" in prompt
    assert "What <Token>'s <Move> Does Not Show" in prompt
    assert "never put the ticker in the title" in prompt


def test_title_pattern_rotation_never_repeats_consecutively():
    names = [name for name, _ in TITLE_PATTERNS]
    assert len(names) == 6
    recent = []
    for _ in range(13):
        pattern = select_title_pattern(recent)
        if recent:
            assert pattern != recent[-1]
        recent.append(pattern)
    # Full cycle through all six, then wraps.
    assert recent[:6] == names
    assert recent[6] == names[0]
    assert select_title_pattern([]) == names[0]
    assert select_title_pattern(["bogus"]) == names[0]


def test_worn_title_patterns():
    assert worn_title_match("Nova Holds Flat Amid Quiet Trading") \
        == "holds_flat_amid"
    assert worn_title_match("Nova Held Flat Into the Close") \
        == "holds_flat"
    assert worn_title_match("An Unexplained Advance in Nova") \
        == "unexplained_move"
    assert worn_title_match("Nova Slides in an Unexplained Decline") \
        == "unexplained_move"
    assert worn_title_match("Nova Drifts Amid Mixed Signals") \
        == "amid_mixed_signals"
    assert worn_title_match("Mixed Signals Around Nova") \
        == "mixed_signals"
    assert worn_title_match(
        "Nova Rises Without a Named Explanation") \
        == "without_named_explanation"
    assert worn_title_match(
        "Nova Rises Without a Clear Explanation") \
        == "without_named_explanation"
    # Specific titles pass, including the Without-<specific X> form.
    assert worn_title_match("Nova Rises Without a Named Catalyst") \
        is None
    assert worn_title_match("What Nova's Slide Does Not Show") is None
    assert worn_title_match("") is None
    assert worn_title_match(None) is None


def test_worn_title_routes_to_title_repair(monkeypatch):
    chronicle = _load_chronicle()
    worn = copy.deepcopy(chronicle)
    worn["title"] = "PYR Holds Flat Amid Mixed Signals"
    monkeypatch.setattr(pg, "REBUILD_SCORING", True)
    pg_mod, calls, _ = _setup(monkeypatch, [
        json.dumps(worn),
        json.dumps({"title": "What the Slide Does Not Show"}),
    ])
    result = pg_mod.generate_longform(PYR_TOKEN, "LOSERS", {},
                                      snapshot=_snapshot())
    assert result is not None
    title, _body = result
    assert title == "What the Slide Does Not Show"
    # One repair call, title field only, naming the worn pattern.
    assert len(calls["prompts"]) == 2
    repair_prompt = calls["prompts"][1]
    assert "FIELD 1 — title" in repair_prompt
    assert "worn_title:holds_flat_amid" in repair_prompt
    assert "worn template pattern" in repair_prompt


def test_worn_title_publishes_when_flag_off(monkeypatch):
    chronicle = _load_chronicle()
    worn = copy.deepcopy(chronicle)
    worn["title"] = "PYR Holds Flat Amid Mixed Signals"
    monkeypatch.setattr(pg, "REBUILD_SCORING", False)
    pg_mod, calls, _ = _setup(monkeypatch, [json.dumps(worn)])
    result = pg_mod.generate_longform(PYR_TOKEN, "LOSERS", {},
                                      snapshot=_snapshot())
    assert result is not None
    assert result[0] == "PYR Holds Flat Amid Mixed Signals"
    assert len(calls["prompts"]) == 1


def test_generate_longform_angle_and_pattern_reach_prompt(monkeypatch):
    chronicle = _load_chronicle()
    pg_mod, calls, _ = _setup(monkeypatch, [json.dumps(chronicle)])
    result = pg_mod.generate_longform(
        PYR_TOKEN, "LOSERS", {}, snapshot=_snapshot(),
        angle="skeptic", title_pattern="noun_behind")
    assert result is not None
    assert ARTICLE_ANGLE_CONTRACTS["skeptic"] in calls["prompts"][0]
    assert "TITLE PATTERN (code-assigned" in calls["prompts"][0]
    assert pg_mod.LAST_DRAFT_META["rebuild_angle"] == "skeptic"
    assert pg_mod.LAST_DRAFT_META["title_pattern"] == "noun_behind"
