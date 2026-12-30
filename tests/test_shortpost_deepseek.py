"""DeepSeek as the short-post provider (8 Dec 2026).

Short posts try DeepSeek first (thinking OFF, explicit), then
Luna, then Groq. Articles never see DeepSeek: its config entry
stays enabled: False, so the default weight rotation never
picks it — only generate()'s explicit provider list reaches it.

Offline: _call_provider / requests.post are mocked, no real
API calls. The live per-provider behavior is measured by the
diag legs (see ~/workspace/deepseek-ship/), not here.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import llm  # noqa: E402
from generators.shortpost import SHORTPOST_PROVIDER_ORDER  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_llm_state(monkeypatch):
    """Mirror test_llm.py's isolation: fresh throttle/request
    state, no dead providers, no Luna exhaustion marker."""
    from collections import defaultdict
    monkeypatch.setattr(llm, "_COARENA_ALLOWANCE_RESET_UTC", 0.0)
    monkeypatch.setattr(llm, "_COARENA_EXHAUSTION_LOGGED", {})
    monkeypatch.setattr(llm, "_COARENA_CALL_COUNT", 0)
    monkeypatch.setattr(llm, "_COARENA_CALL_COUNT_DATE", None)
    monkeypatch.setattr(llm, "last_call_meta", None)
    monkeypatch.setattr(llm, "_DISABLED_PROVIDERS", set())
    monkeypatch.setattr(llm, "_request_history", defaultdict(list))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)


def _stub_keys(monkeypatch):
    """Give Luna/Groq/DeepSeek keys so the explicit list can try them."""
    for name in ("coarena_luna", "groq", "deepseek"):
        monkeypatch.setitem(llm.LLM_PROVIDERS[name], "api_key", "test-key")


# --------------------------------------------------- build_payload
def test_deepseek_payload_always_sends_thinking_disabled():
    cfg = dict(llm.LLM_PROVIDERS["deepseek"])
    payload = llm.build_payload("deepseek", cfg, "user", "system",
                                temperature=0.75, thinking="disabled")
    assert payload["thinking"] == {"type": "disabled"}
    assert payload["temperature"] == 0.75
    assert "reasoning_effort" not in payload


def test_deepseek_payload_defaults_to_disabled_without_override():
    # No per-call thinking and no config key: the API default is
    # ON, so the payload must still say disabled explicitly.
    cfg = dict(llm.LLM_PROVIDERS["deepseek"])
    cfg.pop("thinking", None)
    payload = llm.build_payload("deepseek", cfg, "user", "system")
    assert payload["thinking"] == {"type": "disabled"}


def test_deepseek_payload_enabled_omits_temperature():
    cfg = dict(llm.LLM_PROVIDERS["deepseek"])
    payload = llm.build_payload("deepseek", cfg, "user", "system",
                                temperature=0.75, thinking="enabled",
                                reasoning_effort="high")
    assert payload["thinking"] == {"type": "enabled"}
    assert "temperature" not in payload
    assert payload["reasoning_effort"] == "high"


def test_non_deepseek_payload_ignores_thinking():
    cfg = dict(llm.LLM_PROVIDERS["groq"])
    payload = llm.build_payload("groq", cfg, "user", "system",
                                temperature=0.75, thinking="disabled")
    assert "thinking" not in payload
    assert payload["temperature"] == 0.75
    assert payload["reasoning_effort"] == "low"  # from Groq config


# --------------------------------------------------- generate(): explicit list
def test_explicit_list_tries_in_order_and_falls_back(monkeypatch):
    _stub_keys(monkeypatch)
    tried = []
    seen_kwargs = []

    def fake_call(provider, user_prompt, system_prompt, max_retries,
                  backoff, **kwargs):
        tried.append(provider)
        seen_kwargs.append(kwargs)
        if provider == "deepseek":
            return None, "simulated DeepSeek outage"
        return "$XYZ test post content", None

    monkeypatch.setattr(llm, "_call_provider", fake_call)
    result = llm.generate("prompt", use_cache=False,
                          providers=["deepseek", "coarena_luna", "groq"],
                          thinking="disabled")
    assert result == "$XYZ test post content"
    assert tried == ["deepseek", "coarena_luna"]
    # The explicit list reaches disabled DeepSeek (allow_disabled)
    # and carries the thinking override to every attempt.
    assert seen_kwargs[0]["allow_disabled"] is True
    assert seen_kwargs[0]["thinking"] == "disabled"
    assert seen_kwargs[1]["thinking"] == "disabled"


def test_explicit_list_skips_provider_without_key(monkeypatch):
    _stub_keys(monkeypatch)
    monkeypatch.setitem(llm.LLM_PROVIDERS["deepseek"], "api_key", "")
    tried = []

    def fake_call(provider, user_prompt, system_prompt, max_retries,
                  backoff, **kwargs):
        tried.append(provider)
        return "$XYZ test post content", None

    monkeypatch.setattr(llm, "_call_provider", fake_call)
    result = llm.generate("prompt", use_cache=False,
                          providers=["deepseek", "coarena_luna", "groq"])
    assert result == "$XYZ test post content"
    # No empty Bearer is ever sent: DeepSeek is skipped outright.
    assert tried == ["coarena_luna"]


def test_explicit_list_all_fail_returns_none(monkeypatch):
    _stub_keys(monkeypatch)
    tried = []

    def fake_call(provider, user_prompt, system_prompt, max_retries,
                  backoff, **kwargs):
        tried.append(provider)
        return None, "down"

    monkeypatch.setattr(llm, "_call_provider", fake_call)
    result = llm.generate("prompt", use_cache=False,
                          providers=["deepseek", "coarena_luna", "groq"])
    assert result is None
    assert tried == ["deepseek", "coarena_luna", "groq"]


def test_default_rotation_never_includes_deepseek(monkeypatch):
    # Even with a key configured, the disabled entry stays out of
    # the rotation articles use.
    _stub_keys(monkeypatch)
    assert "deepseek" not in llm._get_providers_by_priority()
    assert llm._get_providers_by_priority() == [
        "coarena_luna", "groq",
    ]


# --------------------------------------------------- _call_provider timeout
def test_deepseek_timeout_is_120s(monkeypatch):
    seen = {}

    class Resp:
        status_code = 200
        headers = {}

        @property
        def text(self):
            return ""

        def json(self):
            return {"choices": [{"message": {"content":
                                "<post>$BTC test post content here, "
                                "long enough ok</post>"},
                                "finish_reason": "stop"}],
                    "usage": {}}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["timeout"] = timeout
        return Resp()

    monkeypatch.setattr(llm.requests, "post", fake_post)
    # Direct _call_provider: the production path reaches DeepSeek
    # through generate()'s explicit list, which passes
    # allow_disabled=True (the config entry stays enabled: False).
    content, error = llm._call_provider("deepseek", "prompt", "system",
                                        1, 0, allow_disabled=True)
    assert error is None
    assert seen["timeout"] == 120


# --------------------------------------------------- short-post path wiring
def test_shortpost_provider_order_is_deepseek_first():
    assert SHORTPOST_PROVIDER_ORDER == [
        "deepseek", "coarena_luna", "groq",
    ]


def test_generate_shortpost_passes_order_and_thinking_off(
        monkeypatch, tmp_path):
    import generators.shortpost as sp
    from generators.shortpost import generate_shortpost

    token = {"symbol": "HYPE", "name": "Hyperliquid",
             "price": 67.97,
             "price_change_percent": 0.5, "volume_24h": 44_700_000,
             "volume_ratio_7d": 1.26, "high_24h": 72.21,
             "low_24h": 66.85, "range_position": 0.22,
             "btc_change_24h": 0.4}
    snapshot = {"price": 67.97, "change_24h": 0.5,
                "volume_24h": 44_700_000, "volume_ratio": 1.26,
                "high": 72.21, "low": 66.85, "range_position": 0.22,
                "btc_change": 0.4}
    seen = {}

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        seen.update(kwargs)
        return ("Forty-four million changed hands, yet the price "
                "barely moved. Sometimes the loudest rooms reveal "
                "the least about who is actually leaving, and "
                "nobody at the table looked up.")

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent", lambda post: None)
    monkeypatch.setattr(sp, "DEFAULT_DEVICE_STORE_PATH",
                        str(tmp_path / "shortpost_devices.json"))
    result = generate_shortpost(token, "HOT", {}, snapshot_dict=snapshot)
    assert result is not None
    assert seen["providers"] == ["deepseek", "coarena_luna", "groq"]
    assert seen["thinking"] == "disabled"
    assert seen["temperature"] == 0.75
