"""Adaption Labs Qwen4 primary provider + causal-claim gate
(zyel, 31 Dec 2026).

While credits last qwen4-35b-a3b leads shorts and articles
behind ADAPTION_QWEN4_ENABLED, Luna second, existing tail
behind them. Flag off = behaviour exactly as before. The
causal gate is provider-independent: an invented cause
re-rolls in the generation validators. Offline: HTTP mocked.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import llm  # noqa: E402
import generators.post_generator as pg  # noqa: E402
import generators.shortpost as sp  # noqa: E402
from generators.quality_gate import find_causal_claim  # noqa: E402


def test_provider_entry_shape():
    cfg = config.LLM_PROVIDERS["adaption_qwen4"]
    assert cfg["model"] == "qwen4-35b-a3b"
    assert cfg["api_url"] == (
        "https://api.prod.adaptionlabs.ai/api/v1/chat/completions")
    # DeepSeek pattern: explicit lists only, never rotation.
    assert cfg["enabled"] is False
    assert "adaption_qwen4" not in llm._get_providers_by_priority()
    # Reasoning off is load-bearing: live 31 Dec it ate the
    # whole max_tokens on production prompts (empty content,
    # finish_reason=length). reasoning_effort "none" verified
    # live (reasoning 0); payload builder forwards cfg extras.
    assert cfg["reasoning_effort"] == "none"
    payload = llm.build_payload("adaption_qwen4", cfg, "u", "s")
    assert payload["reasoning_effort"] == "none"
    assert cfg["timeout"] >= 180
    assert config.ADAPTION_QWEN4_ENABLED is False


def test_flag_off_chains_unchanged(monkeypatch):
    monkeypatch.setattr(sp, "ADAPTION_QWEN4_ENABLED", False)
    assert sp.shortpost_provider_order() == [
        "deepseek", "coarena_luna", "groq"]
    monkeypatch.setattr(pg, "ADAPTION_QWEN4_ENABLED", False)
    monkeypatch.setattr(pg, "ARTICLE_QWEN4_ENABLED", True)
    assert pg._article_provider_order() == [
        "inferway_qwen4", "coarena_luna", "groq"]
    monkeypatch.setattr(pg, "ARTICLE_QWEN4_ENABLED", False)
    assert pg._article_provider_order() is None


def test_flag_on_adaption_leads_luna_second(monkeypatch):
    monkeypatch.setattr(sp, "ADAPTION_QWEN4_ENABLED", True)
    assert sp.shortpost_provider_order() == [
        "adaption_qwen4", "coarena_luna", "deepseek", "groq"]
    monkeypatch.setattr(pg, "ADAPTION_QWEN4_ENABLED", True)
    monkeypatch.setattr(pg, "ARTICLE_QWEN4_ENABLED", True)
    assert pg._article_provider_order() == [
        "adaption_qwen4", "coarena_luna", "inferway_qwen4", "groq"]
    monkeypatch.setattr(pg, "ARTICLE_QWEN4_ENABLED", False)
    assert pg._article_provider_order() == [
        "adaption_qwen4", "coarena_luna", "groq"]


class _Resp:
    def __init__(self, payload, status_code=200, text=""):
        self._payload = payload
        self.status_code = status_code
        self.text = text
        self.headers = {}

    def json(self):
        return self._payload


def _adaption_payload(content):
    return {
        "choices": [{
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": content,
                        "reasoning_content": "private reasoning"},
        }],
        "usage": {"prompt_tokens": 10, "completion_tokens": 40,
                  "completion_tokens_details":
                      {"reasoning_tokens": 30}},
    }


def test_call_trims_newline_and_drops_reasoning(monkeypatch):
    monkeypatch.setitem(
        config.LLM_PROVIDERS["adaption_qwen4"], "api_key", "test-key")
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["url"] = url
        seen["auth"] = headers["Authorization"]
        seen["model"] = json["model"]
        return _Resp(_adaption_payload(
            "\n  A quiet range held all week while the book "
            "stayed thin and nobody leaned on either edge.  "))

    monkeypatch.setattr(llm.requests, "post", fake_post)
    content, error = llm._call_provider(
        "adaption_qwen4", "u", "s", 1, 0,
        output_format="json", allow_disabled=True)
    assert error is None
    assert content.startswith("A quiet range")
    assert "private reasoning" not in content
    assert seen["model"] == "qwen4-35b-a3b"
    assert seen["auth"] == "Bearer test-key"
    assert llm.last_call_meta["provider"] == "adaption_qwen4"


def test_no_key_skips_to_luna(monkeypatch):
    monkeypatch.setitem(
        config.LLM_PROVIDERS["adaption_qwen4"], "api_key", None)
    monkeypatch.setitem(
        config.LLM_PROVIDERS["coarena_luna"], "api_key", "test-key")
    calls = []

    def fake_call(provider, *a, **kw):
        calls.append(provider)
        return ("luna content that is long enough to pass", None)

    monkeypatch.setattr(llm, "_call_provider", fake_call)
    out = llm.generate(
        "u", providers=["adaption_qwen4", "coarena_luna"],
        use_cache=False)
    assert out.startswith("luna content")
    assert calls == ["coarena_luna"]


def test_402_fails_fast_without_retry(monkeypatch):
    monkeypatch.setitem(
        config.LLM_PROVIDERS["adaption_qwen4"], "api_key", "test-key")
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return _Resp({}, status_code=402, text="credits exhausted")

    monkeypatch.setattr(llm.requests, "post", fake_post)
    content, error = llm._call_provider(
        "adaption_qwen4", "u", "s", 3, 0, allow_disabled=True)
    assert content is None
    assert "402" in error
    assert len(calls) == 1


def test_causal_gate_catches_invented_cause():
    # The one invented-cause output from the 31 Dec test.
    assert find_causal_claim(
        "SOL turun 8% hari ini, soalnya emang habis rally "
        "beberapa hari ke belakang, jadi ada napas sehatnya."
    ) == "soalnya"
    assert find_causal_claim(
        "The token rose because buyers stepped in quietly."
    ) == "because"
    assert find_causal_claim(
        "The slide was driven by a hack nobody reported."
    ) == "driven by"
    assert find_causal_claim(
        "Harga naik karena berita listing resmi.") == "karena"


def test_causal_gate_passes_tersirat_and_supported():
    # No marker: absence implied, nothing claimed.
    assert find_causal_claim(
        "Volume picked up without a clear catalyst, and "
        "nothing here explains it.") is None
    # Negated marker is the tersirat move itself.
    assert find_causal_claim(
        "It is not because the wording is loud, the range "
        "simply held all week.") is None
    assert find_causal_claim(
        "Bukan karena hype, range-nya memang sempit.") is None
    # Abstract because: voice, not a market cause.
    assert find_causal_claim(
        "Extreme days deserve a pause, because the size of "
        "the move is also the size of the risk.") is None
    # Snapshot-derived participation is supported data.
    assert find_causal_claim(
        "The move matters because participation doubled in "
        "a single session.") is None
    # Named catalyst turns the gate off.
    assert find_causal_claim(
        "Harga naik karena berita listing resmi.",
        catalyst=True) is None


def test_validate_shortpost_rejects_causal_claim():
    post = ("$SOL The tape slipped after a strong week, soalnya "
            "the rally had already run its course and the book "
            "went quiet near the close.")
    ok, reason = sp.validate_shortpost(post, "SOL", token={})
    assert ok is False
    assert reason == "causal_claim:soalnya"
    hint = sp._retry_hint(reason)
    assert "leave the reason unsaid" in hint
