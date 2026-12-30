# tests/test_chronicles.py — Chronicles fixtures + test-gen harness.
"""Fixture consistency (each fixture's closes/high/low/ratio/stance
check out against the repo's own snapshot math) and the
chronicles_test_gen harness with a stubbed LLM request function.
No network, no live LLM: the harness tests stub the request call.
"""
import ast
import importlib.util
import json
import os

import pytest

from tests.test_chronicles_fixtures import FIXTURES, get_fixture

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS_PATH = os.path.join(REPO_ROOT, "scripts", "chronicles_test_gen.py")


def _load_harness():
    spec = importlib.util.spec_from_file_location(
        "chronicles_test_gen", HARNESS_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_good_article():
    path = os.path.join(REPO_ROOT, "tests", "fixtures",
                        "chronicles_gala_article_good.json")
    with open(path) as f:
        return json.load(f)


def _stub_request(article, calls, finish_reason="stop"):
    """A stubbed Coarena request(): records (method, path, body) and
    returns a canned chat-completions payload (incl. usage)."""
    def _request(method, path, body):
        calls.append((method, path, body))
        return {
            "id": "stub-req-1",
            "choices": [{"message": {"content": json.dumps(article)},
                         "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20,
                      "total_tokens": 30},
        }
    return _request


# ------------------------------------------------- fixture consistency
@pytest.mark.parametrize("name", sorted(FIXTURES))
def test_fixture_closes_high_low_ratio_stance(name):
    from generators.post_generator import build_research_pack
    from prompts.styles import derive_stance

    fx = get_fixture(name)
    token, closes = fx["token"], fx["closes"]
    assert len(closes) == 24
    assert closes[-1] == pytest.approx(token["price"])
    # high/low are exactly the closes' max/min.
    assert token["high_24h"] == pytest.approx(max(closes))
    assert token["low_24h"] == pytest.approx(min(closes))
    # The 24h change implied by closes[0] matches the stated change.
    implied = (token["price"] - closes[0]) / closes[0] * 100
    assert implied == pytest.approx(token["price_change_percent"],
                                    abs=0.05)
    snap = fx["snapshot"]()
    # volume_ratio is exactly volume_24h / volume_7d_avg.
    assert snap.volume_ratio == pytest.approx(
        token["volume_24h"] / fx["volume_7d_avg"])
    # Range position is (price - low) / (high - low), from the repo's
    # own derivation, not the token's stored field.
    assert snap.range_position == pytest.approx(
        (token["price"] - token["low_24h"])
        / (token["high_24h"] - token["low_24h"]))
    # Path facts come from the closes.
    facts = snap.path_facts()
    assert facts["price_24h_ago"] == pytest.approx(closes[0])
    assert facts["session_low"] == pytest.approx(min(closes))
    assert facts["session_high"] == pytest.approx(max(closes))
    assert facts["session_low_hours_ago"] == 23 - closes.index(min(closes))
    assert facts["session_high_hours_ago"] == 23 - closes.index(max(closes))
    # Stance is the code-derived stance for the fixture's category.
    assert derive_stance(token["price_change_percent"],
                         fx["category"]) == fx["expected_stance"]
    # The research pack carries the same stance and numbers.
    pack = build_research_pack(token, snap, fx["category"],
                               fx["justification"])
    assert pack["stance"] == fx["expected_stance"]
    assert pack["angle"] == fx["justification"]
    assert pack["facts"]["volume_ratio"] == pytest.approx(
        snap.volume_ratio)


def test_fixture_volt_catalyst_fields():
    fx = get_fixture("VOLT")
    token = fx["token"]
    assert token["news_catalyst"] == (
        "Exchange lists perpetual futures for the token")
    # price_at_news is the close at the news hour (index 12).
    assert token["price_at_news"] == pytest.approx(fx["closes"][12])
    # The fall after the news is steeper than the drift before it.
    before = (fx["closes"][0] - fx["closes"][12]) / 12
    after = (fx["closes"][12] - fx["closes"][23]) / 11
    assert after > 3 * before
    snap = fx["snapshot"]()
    from generators.post_generator import build_research_pack
    pack = build_research_pack(token, snap, fx["category"],
                               fx["justification"])
    assert pack["catalyst"]["text"] == token["news_catalyst"]
    assert pack["catalyst"]["price_at_news"] == 0.950
    assert pack["catalyst"]["volume_at_news"] == 1_800_000
    assert "news catalyst" not in pack["missing"]["fillable"]


def test_get_fixture_unknown_name():
    with pytest.raises(KeyError, match="unknown Chronicles fixture"):
        get_fixture("NOPE")


def test_pyr_imports_untouched():
    # Other workers import these from test_article_redesign; the
    # Chronicles fixtures live in their own module and must not
    # disturb them.
    from tests.test_article_redesign import PYR_CLOSES, PYR_TOKEN

    assert PYR_TOKEN["symbol"] == "PYR"
    assert len(PYR_CLOSES) == 24


# ------------------------------------------------------------ harness
def test_harness_imports_no_poster_or_orchestrator():
    with open(HARNESS_PATH) as f:
        source = f.read()
    assert "DRY-RUN ONLY" in source
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imported.add(node.module)
    assert not [m for m in imported
                if "poster" in m or "orchestrator" in m], imported
    # No call to any posting/queue function anywhere in the module
    # (the DRY-RUN comment names them as words, never as calls).
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            called.add(node.func.id)
    assert not (called & {"prepare_draft", "prepare_post",
                          "finalize_draft"})


def test_harness_valid_stub_passes(tmp_path):
    from generators.post_generator import (
        build_longform_prompt,
        build_research_pack,
    )
    from prompts.rebate import REBATE_SYSTEM_CORE

    harness = _load_harness()
    article = _load_good_article()
    # The canned article carries the agreed 5-part contract keys.
    assert set(article) >= {"title", "stance", "opening", "development",
                            "hidden_context", "conflict", "unwritten",
                            "headline", "deck"}
    calls = []
    result = harness.generate("GALA", str(tmp_path),
                              request_fn=_stub_request(article, calls))
    assert result["ok"] is True
    assert result["reason"] is None
    assert result["article"] == article
    # Exactly one request, to gpt-6-luna with the agreed parameters.
    assert len(calls) == 1
    method, path, body = calls[0]
    assert (method, path) == ("POST", "/chat/completions")
    assert body["model"] == "gpt-6-luna"
    assert body["temperature"] == 0.5
    assert body["max_tokens"] == 6000
    assert body["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["messages"][0]["content"] == REBATE_SYSTEM_CORE
    # The prompt is built from repo code, not hand-written: it is
    # byte-identical to a freshly built pack + prompt.
    fx = get_fixture("GALA")
    snap = fx["snapshot"]()
    pack = build_research_pack(dict(fx["token"]), snap, fx["category"],
                               fx["justification"])
    assert body["messages"][1]["content"] == build_longform_prompt(
        dict(fx["token"]), fx["category"], research_pack=pack)
    # All three output files are written.
    files = result["files"]
    with open(files["article"]) as f:
        assert json.load(f) == article
    with open(files["raw"]) as f:
        raw = json.load(f)
    assert raw["usage"]["total_tokens"] == 30
    assert raw["id"] == "stub-req-1"
    with open(files["prompt"]) as f:
        assert f.read() == body["messages"][1]["content"]


def test_harness_invalid_stub_fails_without_article(tmp_path):
    harness = _load_harness()
    calls = []
    bad = {"title": "Bad", "stance": "BULLISH"}
    result = harness.generate("GALA", str(tmp_path),
                              request_fn=_stub_request(bad, calls))
    assert result["ok"] is False
    assert "gate 6b" in result["reason"]
    assert len(calls) == 1  # one call, no retry
    # FAIL printed by main() would name the reason; the article file
    # is not written (nor marked failed) — only prompt + raw remain.
    assert not os.path.exists(result["files"]["article"])
    assert os.path.exists(result["files"]["prompt"])
    assert os.path.exists(result["files"]["raw"])


def test_harness_truncated_stub_fails(tmp_path):
    harness = _load_harness()
    article = _load_good_article()
    result = harness.generate(
        "GALA", str(tmp_path),
        request_fn=_stub_request(article, [], finish_reason="length"))
    assert result["ok"] is False
    assert result["reason"] == "truncated_length"
    assert not os.path.exists(result["files"]["article"])


def test_harness_main_unknown_fixture_exits_2(tmp_path, capsys):
    # main() with an unknown fixture exits 2 without any request
    # (the live-call path is never exercised in tests — generate()
    # takes the stub instead).
    harness = _load_harness()
    assert harness.main(["NOPE", str(tmp_path)]) == 2
    assert "unknown Chronicles fixture" in capsys.readouterr().err
