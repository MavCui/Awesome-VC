"""Provider tests: status, not_configured, price reserve, no free-agent claim."""
from __future__ import annotations

import os

import pytest

from radar import providers
from radar.budget import PriceNotConfigured, BudgetExceeded
from radar.tests._util import make_budget, make_test_config


def test_llm_not_configured_by_default(monkeypatch):
    # Ensure env vars absent.
    for k in ("RADAR_LLM_API_KEY", "RADAR_LLM_BASE_URL", "RADAR_LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    cfg = make_test_config()
    st = providers.llm_status(cfg)
    assert st["configured"] is False
    assert st["handoff"] is not None
    # handoff must name the env vars and pricing requirement.
    blob = str(st["handoff"])
    assert "RADAR_LLM_API_KEY" in blob


def test_search_not_configured_by_default(monkeypatch):
    monkeypatch.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    st = providers.search_status(cfg)
    assert st["configured"] is False


def test_chat_blocks_when_prices_null(monkeypatch):
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test-dummy")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    # prices.model.* are null by default -> status should still be not_configured.
    st = providers.llm_status(cfg)
    assert st["configured"] is False
    assert "price" in (st["reason"] or "")


def test_chat_raises_provider_not_configured(monkeypatch):
    monkeypatch.delenv("RADAR_LLM_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    budget = make_budget(cfg)
    with pytest.raises(providers.ProviderNotConfigured):
        providers.chat([{"role": "user", "content": "hi"}], cfg, budget, stage="L1")


def test_llm_status_configured_when_env_and_prices_present(monkeypatch):
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test-dummy")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 0.15,
        "output_per_1m_tokens": 0.60,
        "cache_read_per_1m_tokens": 0.0,
        "cache_write_per_1m_tokens": 0.0,
    }
    st = providers.llm_status(cfg)
    assert st["configured"] is True, st


def test_cost_math_uses_prices():
    prices = {"input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
              "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0}
    cost = providers._model_cost_usd(input_tokens=1_000_000, output_tokens=500_000,
                                      cache_read=0, cache_write=0, prices=prices)
    assert cost == pytest.approx(1.0 + 1.0, rel=1e-6)


def test_cost_math_raises_on_null_price():
    prices = {"input_per_1m_tokens": None, "output_per_1m_tokens": 2.0,
              "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0}
    with pytest.raises(PriceNotConfigured):
        providers._model_cost_usd(100, 100, 0, 0, prices)


def test_web_search_not_configured(monkeypatch):
    monkeypatch.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["search_provider"] = "serper"
    budget = make_budget(cfg)
    with pytest.raises(providers.ProviderNotConfigured):
        providers.web_search("test query", cfg, budget, stage="L1")


def _llm_test_config():
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    return cfg


def test_chat_settles_full_reserve_when_usage_missing(monkeypatch):
    """B2: 200 response without usage block must NOT settle 0 output tokens;
    conservative full reserve is charged and usage_unknown annotated."""
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test-dummy")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    cfg = _llm_test_config()
    # Return 200 with content but NO usage block.
    monkeypatch.setattr(providers, "safe_request",
                        lambda *a, **k: {"body": b'{"choices":[{"message":{"content":"ok"}}]}',
                                         "status": 200, "url": "x", "headers": {}})
    budget = make_budget(cfg)
    out = providers.chat([{"role": "user", "content": "你好世界"}], cfg, budget,
                         stage="L1", max_output_tokens=50)
    assert out["usage_unknown"] is True
    summary = budget.summary()
    assert summary["used"]["output_tokens"] == 50
    # "你好世界" = 4 chars; conservative estimate = 4+64 = 68.
    assert summary["used"]["input_tokens"] >= 68


def test_chat_settles_reported_usage_when_present(monkeypatch):
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test-dummy")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    cfg = _llm_test_config()
    body = (b'{"choices":[{"message":{"content":"ok"}}],'
            b'"usage":{"prompt_tokens":10,"completion_tokens":5}}')
    monkeypatch.setattr(providers, "safe_request",
                        lambda *a, **k: {"body": body, "status": 200, "url": "x", "headers": {}})
    budget = make_budget(cfg)
    out = providers.chat([{"role": "user", "content": "hi"}], cfg, budget,
                         stage="L1", max_output_tokens=50)
    assert out["usage_unknown"] is False
    s = budget.summary()
    assert s["used"]["input_tokens"] == 10
    assert s["used"]["output_tokens"] == 5
