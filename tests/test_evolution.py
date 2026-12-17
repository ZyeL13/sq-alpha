"""Offline tests for the evolution harness (no network, no LLM).

The stub generator mimics the dominant live failure (an invented
figure -> number_not_in_snapshot) and flips to a clean body when the
candidate brain carries the stub rule, so a full loop run is exercised
through the REAL prompt builder and the REAL validator.
"""
from __future__ import annotations

import json
import os

import pytest

from evolution import constitution, evaluate, evalset, gates, judge, loop, mutate


@pytest.fixture(autouse=True)
def _clean_brain_env(monkeypatch):
    """The harness switches the brain via env; never leak it."""
    monkeypatch.delenv("SQ_ALPHA_CONTENT_BRAIN_DIR", raising=False)
    yield
    import generators.content_brain as cb
    cb.reload_brain()


@pytest.fixture()
def cases():
    return evalset.build_evalset()


@pytest.fixture()
def baseline_text():
    return loop.DISTILLED.read_text(encoding="utf-8")


# ------------------------------------------------------------ evalset
def test_evalset_has_seed_cases_with_angle_spread(cases):
    assert len(cases) >= 5
    assert all(c["format"] == "short" for c in cases)
    angles = {c["angle"] for c in cases}
    assert None in angles
    assert {"skeptic", "minimalist", "contrarian"} <= angles


def test_evalset_roundtrip(tmp_path, cases):
    path = evalset.save_evalset(cases, tmp_path / "cases.jsonl")
    assert evalset.load_evalset(path) == cases


# ------------------------------------------------------------ baseline
def test_stub_baseline_reproduces_dominant_failure(cases):
    report = evaluate.evaluate_brain(cases, loop.stub_generate, loop.BRAIN_DIR)
    assert report["pass_rate"] == 0.0
    assert "number_not_in_snapshot" in report["failure_reasons"]


def test_candidate_with_stub_rule_passes(cases, tmp_path, baseline_text):
    ops = [
        {"section": "shortpost", "action": "add_bullet",
         "new": f"Never invent a figure; cite exactly or omit. {mutate.STUB_MARKER}",
         "source": "rules.md §2", "rationale": "dominant failure"},
    ]
    gate = gates.validate_ops(ops, baseline_text, loop.BRAIN_DIR)
    assert gate.ok, gate.errors
    cand = tmp_path / "cand"
    cand.mkdir()
    (cand / "distilled.md").write_text(gate.new_text, encoding="utf-8")
    base = evaluate.evaluate_brain(cases, loop.stub_generate, loop.BRAIN_DIR)
    var = evaluate.evaluate_brain(cases, loop.stub_generate, cand)
    assert var["pass_rate"] > base["pass_rate"]
    assert evaluate.compare(base, var)["verdict"] == "variant"


def test_brain_at_restores_env(cases):
    before = evaluate.prompt_for_case(cases[0])
    with evaluate.brain_at(loop.BRAIN_DIR):
        pass
    after = evaluate.prompt_for_case(cases[0])
    assert before == after
    assert "SQ_ALPHA_CONTENT_BRAIN_DIR" not in os.environ


def test_prompt_carries_brain_block(cases, tmp_path, baseline_text):
    cand = tmp_path / "cand"
    cand.mkdir()
    marker = "UNIQUE-VARIANT-MARKER"
    (cand / "distilled.md").write_text(
        baseline_text.replace("## shortpost", "## shortpost\n\n- " + marker,
                              1),
        encoding="utf-8")
    with evaluate.brain_at(cand):
        assert marker in evaluate.prompt_for_case(cases[0])


# ------------------------------------------------------------ gates
def _op(**kw):
    op = {"section": "shortpost", "action": "add_bullet",
          "new": "Prefer one figure when the contrast carries the note.",
          "source": "rules.md §2", "rationale": "evidence"}
    op.update(kw)
    return op


def test_gate_accepts_grounded_add(baseline_text):
    res = gates.validate_ops([_op()], baseline_text, loop.BRAIN_DIR)
    assert res.ok, res.errors
    assert "Prefer one figure" in res.new_text
    assert res.retention["shortpost"] == 1.0
    assert res.candidate_words["shortpost"] > res.baseline_words["shortpost"]


def test_gate_rejects_bad_source(baseline_text):
    res = gates.validate_ops(
        [_op(source="rules.md §99")], baseline_text, loop.BRAIN_DIR)
    assert not res.ok
    assert any("heading" in e or "source" in e for e in res.errors)


def test_gate_rejects_missing_rationale(baseline_text):
    res = gates.validate_ops([_op(rationale="")], baseline_text,
                             loop.BRAIN_DIR)
    assert not res.ok


def test_gate_rejects_unknown_anchor(baseline_text):
    res = gates.validate_ops(
        [_op(action="replace_bullet", old="this bullet does not exist",
             new="replacement")], baseline_text, loop.BRAIN_DIR)
    assert not res.ok
    assert any("not found" in e for e in res.errors)


def test_gate_rejects_budget_overrun(baseline_text):
    long_bullet = " ".join(["word"] * 60)
    res = gates.validate_ops([_op(new=long_bullet)], baseline_text,
                             loop.BRAIN_DIR)
    assert not res.ok
    assert any("budget" in e for e in res.errors)


def test_gate_rejects_retention_drop(baseline_text):
    preamble, sections = gates.split_digest(baseline_text)
    bullets = gates.parse_bullets(sections["shortpost"])
    ops = [{"section": "shortpost", "action": "remove_bullet",
            "old": b["text"], "rationale": "drop"} for b in bullets[:3]]
    res = gates.validate_ops(ops, baseline_text, loop.BRAIN_DIR)
    assert not res.ok
    assert any("retention" in e for e in res.errors)


def test_gate_rejects_duplicate_bullet(baseline_text):
    _preamble, sections = gates.split_digest(baseline_text)
    first = gates.parse_bullets(sections["shortpost"])[0]["text"]
    res = gates.validate_ops([_op(new=first)], baseline_text, loop.BRAIN_DIR)
    assert not res.ok
    assert any("duplicate" in e for e in res.errors)


def test_gate_rejects_empty_ops(baseline_text):
    res = gates.validate_ops([], baseline_text, loop.BRAIN_DIR)
    assert not res.ok


def test_render_roundtrip(baseline_text):
    preamble, sections = gates.split_digest(baseline_text)
    out = gates.render_digest(preamble, sections)
    assert out == baseline_text.strip() + "\n" or out.strip() == \
        baseline_text.strip()


# ------------------------------------------------------------ constitution
def test_constitution_intact():
    assert constitution.verify(loop.REPO_ROOT) == []


def test_constitution_detects_tamper(tmp_path):
    root = tmp_path / "repo"
    (root / "generators").mkdir(parents=True)
    frozen = root / "generators" / "quality_gate.py"
    frozen.write_text("original", encoding="utf-8")
    manifest = tmp_path / "constitution.json"
    manifest.write_text(json.dumps({
        "version": 1,
        "frozen": {"generators/quality_gate.py":
                   constitution.sha256_file(frozen)},
    }), encoding="utf-8")
    # Temporarily restrict FROZEN_FILES to the file we created.
    original = constitution.FROZEN_FILES
    constitution.FROZEN_FILES = ("generators/quality_gate.py",)
    try:
        assert constitution.verify(root, manifest) == []
        frozen.write_text("tampered", encoding="utf-8")
        violations = constitution.verify(root, manifest)
        assert violations == ["frozen file modified: generators/quality_gate.py"]
    finally:
        constitution.FROZEN_FILES = original


def test_init_manifest_refuses_silent_rehash(tmp_path):
    manifest = tmp_path / "constitution.json"
    first = constitution.init_manifest(loop.REPO_ROOT, manifest)
    second = constitution.init_manifest(loop.REPO_ROOT, manifest)
    assert first == second


# ------------------------------------------------------------ mutate/judge
def test_parse_ops_tolerates_fences():
    reply = "```json\n" + json.dumps({
        "summary": "s", "ops": [_op()]}) + "\n```"
    ops, summary = mutate.parse_ops(reply)
    assert summary == "s"
    assert ops == [_op()]


def test_parse_ops_garbage_returns_empty():
    assert mutate.parse_ops("not json at all") == ([], "")
    assert mutate.parse_ops(None) == ([], "")


def test_stub_reflect_produces_gated_ops(baseline_text):
    reply = mutate.stub_reflect(baseline_text, {}, [])
    ops, summary = mutate.parse_ops(reply)
    assert summary
    res = gates.validate_ops(ops, baseline_text, loop.BRAIN_DIR)
    assert res.ok, res.errors


def test_judge_pair_order_is_deterministic_and_blind():
    case = {"id": "C1", "token": {"symbol": "AAA"}, "snapshot": {"price": 1}}
    calls = []

    def fake_judge(system, prompt):
        calls.append(prompt)
        return json.dumps({"scores": {"A": 8, "B": 6},
                           "winner": "A", "notes": ""})

    r1 = judge.judge_pair(case, "baseline text", "variant text", fake_judge)
    r2 = judge.judge_pair(case, "baseline text", "variant text", fake_judge)
    assert r1 == r2
    assert calls[0] == calls[1]  # same order for the same pair
    assert r1 in (-1, 1)  # A (score 8) wins; which draft is A is fixed


def test_judge_parse_rejects_bad_scores():
    assert judge._parse_reply('{"scores":{"A":null,"B":5}}') is None
    assert judge._parse_reply("nope") is None
    assert judge._parse_reply(
        '{"scores":{"A":9,"B":4},"winner":"A"}')["A"] == 9.0


# ------------------------------------------------------------ loop/proposal
def test_loop_writes_proposal_and_never_touches_brain(tmp_path, monkeypatch,
                                                      cases):
    monkeypatch.setattr(loop, "PROPOSALS_DIR", tmp_path / "proposals")
    monkeypatch.setattr(loop, "TRACES_PATH", tmp_path / "missing.json")
    before = loop.DISTILLED.read_text(encoding="utf-8")
    rc = loop.main(["loop", "--generations", "1", "--stub"])
    assert rc == 0
    assert loop.DISTILLED.read_text(encoding="utf-8") == before
    proposals = list((tmp_path / "proposals").glob("*/proposal.json"))
    assert len(proposals) == 1
    payload = json.loads(proposals[0].read_text(encoding="utf-8"))
    assert payload["eval"]["variant"]["pass_rate"] == 1.0
    assert payload["eval"]["verdict"]["verdict"] == "variant"
    assert payload["gates"]["ok"] is True
    assert (proposals[0].parent / "REPORT.md").exists()
    assert (proposals[0].parent / "distilled.md").exists()


def test_apply_updates_brain_and_experiments_log(tmp_path, monkeypatch):
    monkeypatch.setattr(loop, "PROPOSALS_DIR", tmp_path / "proposals")
    monkeypatch.setattr(loop, "TRACES_PATH", tmp_path / "missing.json")
    assert loop.main(["loop", "--generations", "1", "--stub"]) == 0
    proposal = next((tmp_path / "proposals").glob("*/proposal.json")).parent
    brain = tmp_path / "brain"
    brain.mkdir()
    distilled = brain / "distilled.md"
    distilled.write_text(loop.DISTILLED.read_text(encoding="utf-8"),
                         encoding="utf-8")
    exp_doc = tmp_path / "experiments.md"
    exp_doc.write_text("# sq-alpha experiments\n\n| date | variable |\n",
                       encoding="utf-8")
    # Frozen files stay where they are; only targeted paths are redirected.
    monkeypatch.setattr(loop, "DISTILLED", distilled)
    monkeypatch.setattr(loop, "EXPERIMENTS_DOC", exp_doc)
    monkeypatch.setattr(gates, "render_digest", gates.render_digest)
    assert loop.main(["apply", str(proposal)]) == 0
    assert mutate.STUB_MARKER in distilled.read_text(encoding="utf-8")
    assert "content_brain_distilled" in exp_doc.read_text(encoding="utf-8")


def test_eval_cli_stub_prints_baseline(capsys, cases):
    assert loop.main(["eval", "--stub"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["baseline"]["total"] == len(cases)
    assert out["baseline"]["pass_rate"] == 0.0


def test_compare_prefers_pass_rate_then_judge():
    base = {"pass_rate": 0.5, "opening_reuse": 1}
    var = {"pass_rate": 0.7, "opening_reuse": 1}
    assert evaluate.compare(base, var) == {"verdict": "variant",
                                           "by": "pass_rate"}
    equal = {"pass_rate": 0.5, "opening_reuse": 1}
    assert evaluate.compare(base, equal,
                            {"variant": 3, "baseline": 1})["by"] == "judge"
    assert evaluate.compare(base, equal, {"variant": 1, "baseline": 1})[
        "verdict"] == "tie"


def test_compare_marks_mixed_when_judge_prefers_baseline():
    base = {"pass_rate": 0.5, "opening_reuse": 1}
    var = {"pass_rate": 0.7, "opening_reuse": 1}
    mixed = evaluate.compare(base, var, {"variant": 2, "baseline": 5})
    assert mixed == {"verdict": "mixed", "by": "pass_rate+judge"}
    ok = evaluate.compare(base, var, {"variant": 3, "baseline": 2})
    assert ok["verdict"] == "variant"
