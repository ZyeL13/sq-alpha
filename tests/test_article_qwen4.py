"""Temporary Qwen4 article provider (zyel, 16 Dec 2026).

While Coarena (Luna) is in 503 maintenance, articles try
Inferway Qwen4 35B-A3B Uncensored first via an explicit
provider list in generate_longform. The config entry stays
enabled: False (DeepSeek pattern) so the default weight
rotation (notes) never picks it, and the short-post explicit
list is untouched. Flag off = legacy rotation, byte-identical
call shape. Offline: generate is stubbed, no real API calls.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import llm  # noqa: E402
import generators.post_generator as pg  # noqa: E402
from generators.shortpost import SHORTPOST_PROVIDER_ORDER  # noqa: E402

TOKEN = {"symbol": "PYR", "name": "Vulcan Forged", "price": 0.0210,
         "price_change_percent": -48.8,
         "high_24h": 0.0470, "low_24h": 0.0190,
         "volume_24h": 500_000, "range_position": 0.07}


def _capture(monkeypatch):
    calls = []

    def fake_generate(prompt, **kw):
        calls.append(kw)
        pg.llm.last_call_meta = {"provider": "test",
                                 "model": "test-model",
                                 "finish_reason": "stop"}
        return None

    monkeypatch.setattr(pg, "generate", fake_generate)
    return calls


def test_provider_entry_shape():
    cfg = config.LLM_PROVIDERS["inferway_qwen4"]
    assert cfg["model"] == "qwen/qwen4-35b-a3b-uncensored"
    assert cfg["api_url"] == \
        "https://api.inferway.ai/v1/chat/completions"
    # DeepSeek pattern: never in the default rotation.
    assert cfg["enabled"] is False
    assert "inferway_qwen4" not in llm._get_providers_by_priority()
    # Reasoning headroom + long timeout for articles.
    assert cfg["max_tokens"] >= 6000
    assert cfg["timeout"] >= 120


def test_thinking_disabled_in_payload():
    # 17 Dec fixture: unbounded thinking ate all 6000 tokens,
    # empty content. Payload must carry enable_thinking=false
    # for Qwen4 and nothing extra for other providers.
    cfg = config.LLM_PROVIDERS["inferway_qwen4"]
    payload = llm.build_payload("inferway_qwen4", cfg, "u", "s")
    assert payload["chat_template_kwargs"] == \
        {"enable_thinking": False}
    luna = llm.build_payload(
        "coarena_luna", config.LLM_PROVIDERS["coarena_luna"],
        "u", "s")
    assert "chat_template_kwargs" not in luna


def test_shortpost_order_untouched():
    assert SHORTPOST_PROVIDER_ORDER == \
        ["deepseek", "coarena_luna", "groq"]


def test_flag_on_articles_try_qwen4_first(monkeypatch):
    monkeypatch.setattr(pg, "ARTICLE_QWEN4_ENABLED", True)
    calls = _capture(monkeypatch)
    assert pg.generate_longform(TOKEN, "LOSERS", {}) is None
    assert calls, "generate was not called"
    assert calls[0]["providers"] == \
        ["inferway_qwen4", "coarena_luna", "groq"]
    assert calls[0]["max_tokens"] == config.LONGFORM_MAX_TOKENS


def test_flag_off_legacy_rotation(monkeypatch):
    monkeypatch.setattr(pg, "ARTICLE_QWEN4_ENABLED", False)
    calls = _capture(monkeypatch)
    assert pg.generate_longform(TOKEN, "LOSERS", {}) is None
    assert calls, "generate was not called"
    assert calls[0]["providers"] is None
    assert calls[0]["max_tokens"] == config.LONGFORM_MAX_TOKENS
