"""Provider adapters: LLM chat and web search.

Ownership: B.

Contract:
- Auth is read from process environment (never committed, never logged).
- Prices come from config['budget']['prices'] (model.*, search.*). Null prices ->
  PriceNotConfigured; we never assume $0 for token/query usage.
- Every call goes through A's security.safe_request (POST) — no urllib/requests.
- authorize() reserves worst-case output tokens up-front; settle() reports actual usage.
- When provider is not configured, callers get a not_configured handoff dict; we do
  NOT fabricate diligence.
"""
from __future__ import annotations

import json
import os
from typing import Any, Optional

try:  # pragma: no cover
    from .security import safe_request  # type: ignore
except ImportError:  # pragma: no cover
    safe_request = None  # type: ignore

try:  # pragma: no cover
    from .budget import PriceNotConfigured, BudgetExceeded, BudgetSoftHold  # type: ignore
except ImportError:  # pragma: no cover
    class PriceNotConfigured(Exception):
        pass

    class BudgetExceeded(Exception):
        pass

    class BudgetSoftHold(Exception):
        pass


class ProviderNotConfigured(Exception):
    """Raised when env key or price is missing; callers turn this into a handoff."""

    def __init__(self, provider: str, reason: str, handoff: dict):
        super().__init__(f"{provider}: {reason}")
        self.provider = provider
        self.reason = reason
        self.handoff = handoff


# ---------------------------------------------------------------------------
# Status helpers
# ---------------------------------------------------------------------------
def _env(name: str) -> Optional[str]:
    if not name:
        return None
    v = os.environ.get(name)
    return v if v else None


def llm_status(config: dict) -> dict:
    """Return {configured: bool, reason: str|None, handoff: dict|None}."""
    research = config.get("research", {}) or {}
    provider = research.get("llm_provider", "none")
    if provider in (None, "none", ""):
        return {
            "configured": False, "reason": "llm_provider is 'none'",
            "handoff": {
                "provider": "llm.openai_compatible",
                "env_required": ["RADAR_LLM_API_KEY", "RADAR_LLM_BASE_URL", "RADAR_LLM_MODEL"],
                "action": "Set research.llm_provider='openai_compatible' and the three env vars; "
                          "confirm pricing on the provider billing page and set "
                          "budget.prices.model.{input,output,cache_read,cache_write}_per_1m_tokens.",
            },
        }
    api_key = _env("RADAR_LLM_API_KEY")
    if not api_key:
        return {
            "configured": False, "reason": "RADAR_LLM_API_KEY not set",
            "handoff": {"provider": "llm.openai_compatible",
                        "env_required": ["RADAR_LLM_API_KEY"],
                        "action": "Export RADAR_LLM_API_KEY (OpenAI-compatible)."},
        }
    prices = (config.get("budget", {}) or {}).get("prices", {}) or {}
    model_prices = prices.get("model", {}) or {}
    missing = [k for k in ("input_per_1m_tokens", "output_per_1m_tokens")
               if model_prices.get(k) is None]
    if missing:
        return {
            "configured": False,
            "reason": f"missing model prices: {','.join(missing)}",
            "handoff": {"provider": "llm.openai_compatible",
                        "action": f"Set budget.prices.model.{','.join(missing)} explicitly. "
                                  "Null price blocks calls; we never assume $0."},
        }
    return {"configured": True, "reason": None, "handoff": None}


def search_status(config: dict) -> dict:
    research = config.get("research", {}) or {}
    provider = research.get("search_provider", "none")
    if provider in (None, "none", ""):
        return {
            "configured": False, "reason": "search_provider is 'none'",
            "handoff": {
                "provider": "search.serper",
                "env_required": ["RADAR_SEARCH_API_KEY"],
                "action": "Set research.search_provider='serper', export RADAR_SEARCH_API_KEY, "
                          "and set budget.prices.search.usd_per_request.",
            },
        }
    if not _env("RADAR_SEARCH_API_KEY"):
        return {
            "configured": False, "reason": "RADAR_SEARCH_API_KEY not set",
            "handoff": {"provider": "search.serper",
                        "env_required": ["RADAR_SEARCH_API_KEY"],
                        "action": "Export RADAR_SEARCH_API_KEY."},
        }
    prices = (config.get("budget", {}) or {}).get("prices", {}) or {}
    sp = prices.get("search", {}) or {}
    if sp.get("usd_per_request") is None:
        return {
            "configured": False, "reason": "budget.prices.search.usd_per_request is null",
            "handoff": {"provider": "search.serper",
                        "action": "Set budget.prices.search.usd_per_request to confirmed tier."},
        }
    return {"configured": True, "reason": None, "handoff": None}


# ---------------------------------------------------------------------------
# Cost math
# ---------------------------------------------------------------------------
def _model_cost_usd(input_tokens: int, output_tokens: int,
                     cache_read: int, cache_write: int, prices: dict) -> float:
    def _mul(n, key):
        p = prices.get(key)
        if p is None:
            raise PriceNotConfigured(f"model price {key} is null")
        return (n or 0) * float(p) / 1_000_000.0
    return (_mul(input_tokens, "input_per_1m_tokens")
            + _mul(output_tokens, "output_per_1m_tokens")
            + _mul(cache_read, "cache_read_per_1m_tokens")
            + _mul(cache_write, "cache_write_per_1m_tokens"))


# ---------------------------------------------------------------------------
# LLM chat
# ---------------------------------------------------------------------------
def chat(messages: list, config: dict, budget, *, stage: str = "L1",
         max_output_tokens: int = 1024) -> dict:
    """Call OpenAI-compatible chat completions.

    Returns: {content: str, usage: dict, model: str}
    Raises ProviderNotConfigured / PriceNotConfigured / BudgetExceeded / BudgetSoftHold.
    """
    st = llm_status(config)
    if not st["configured"]:
        raise ProviderNotConfigured("llm", st["reason"], st["handoff"])

    research = config.get("research", {}) or {}
    model = research.get("llm_model") or _env("RADAR_LLM_MODEL")
    if not model:
        raise ProviderNotConfigured("llm", "llm_model not set",
                                    {"env_required": ["RADAR_LLM_MODEL"],
                                     "action": "Set research.llm_model or RADAR_LLM_MODEL."})
    base_url = _env("RADAR_LLM_BASE_URL") or "https://api.openai.com/v1"
    api_key = _env("RADAR_LLM_API_KEY")
    prices = (config.get("budget", {}) or {}).get("prices", {}) or {}
    model_prices = prices.get("model", {}) or {}

    # Conservative input estimate: UTF-8 bytes as worst-case token bound
    # (each byte <= 1 token in the worst case; Chinese is 3 bytes/char so this
    # over-estimates, which is safe for reservation). Add per-message framing
    # overhead (~8 tokens/role) and a 64-token safety buffer.
    est_input = 0
    for m in messages:
        content = m.get("content", "") or ""
        est_input += len(content.encode("utf-8"))
        est_input += 8  # role + framing overhead per message
    est_input += 64
    est_output = int(max_output_tokens)
    reserve_cost = _model_cost_usd(est_input, est_output, 0, 0, model_prices)

    reservation = budget.authorize(stage, "model", {
        "requests": 1,
        "input_tokens": est_input,
        "output_tokens": est_output,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "cost_usd": round(reserve_cost, 6),
    })

    body = json.dumps({
        "model": model,
        "messages": messages,
        "max_tokens": max_output_tokens,
        "temperature": 0.1,
    }).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    sec = config.get("security", {}) or {}
    if safe_request is None:
        raise RuntimeError("security.safe_request not available")
    resp = safe_request("POST", f"{base_url.rstrip('/')}/chat/completions",
                        body=body, headers=headers,
                        timeout=int(sec.get("timeout", 30)),
                        max_bytes=int(sec.get("max_bytes", 2_000_000)))
    status = resp.get("status", 0)
    raw = resp.get("body", b"")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    try:
        data = json.loads(raw)
    except Exception as e:
        # On parse failure, still charge the full reserve (we did call the API).
        budget.settle(reservation, {
            "requests": 1, "input_tokens": est_input, "output_tokens": est_output,
            "cache_read_tokens": 0, "cache_write_tokens": 0,
            "cost_usd": round(reserve_cost, 6),
        }, status="error")
        raise RuntimeError(f"llm parse: {e}")

    if status >= 400:
        budget.settle(reservation, {
            "requests": 1, "input_tokens": est_input, "output_tokens": est_output,
            "cache_read_tokens": 0, "cache_write_tokens": 0,
            "cost_usd": round(reserve_cost, 6),
        }, status="error")
        raise RuntimeError(f"llm http {status}: {raw[:200]}")

    # --- Settlement: conservative on unknown usage -------------------------
    usage = data.get("usage", {}) or {}
    reported_in = usage.get("prompt_tokens")
    reported_out = usage.get("completion_tokens")
    cache_read = int(usage.get("prompt_cache_hit_tokens", 0)
                     or usage.get("cache_read_input_tokens", 0) or 0)
    cache_write = int(usage.get("cache_creation_input_tokens", 0) or 0)

    usage_unknown = False
    if reported_in is None or reported_out is None:
        # Provider returned 200 but no usage block -> charge the full reserve.
        usage_unknown = True
        actual_in = est_input
        actual_out = est_output
    else:
        actual_in = int(reported_in)
        actual_out = int(reported_out)
        # If completion_tokens=0 but we got non-empty content, usage is unreliable.
        content_preview = ""
        choices = data.get("choices") or []
        if choices:
            content_preview = (choices[0].get("message") or {}).get("content", "") or ""
        if actual_out == 0 and content_preview:
            usage_unknown = True
            actual_out = est_output
        if actual_in == 0:
            usage_unknown = True
            actual_in = est_input

    actual_cost = _model_cost_usd(actual_in, actual_out, cache_read, cache_write, model_prices)
    budget.settle(reservation, {
        "requests": 1,
        "input_tokens": actual_in,
        "output_tokens": actual_out,
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "cost_usd": round(actual_cost, 6),
    }, status="success")

    content = ""
    choices = data.get("choices") or []
    if choices:
        content = (choices[0].get("message") or {}).get("content", "") or ""
    return {"content": content, "usage": usage, "model": data.get("model", model),
            "usage_unknown": usage_unknown}


# ---------------------------------------------------------------------------
# Web search
# ---------------------------------------------------------------------------
def web_search(query: str, config: dict, budget, *, stage: str = "L1",
               num: int = 5) -> dict:
    st = search_status(config)
    if not st["configured"]:
        raise ProviderNotConfigured("search", st["reason"], st["handoff"])
    api_key = _env("RADAR_SEARCH_API_KEY")
    prices = (config.get("budget", {}) or {}).get("prices", {}) or {}
    per_req = float((prices.get("search", {}) or {}).get("usd_per_request") or 0.0)

    reservation = budget.authorize(stage, "search", {
        "requests": 1, "input_tokens": 0, "output_tokens": 0,
        "cache_read_tokens": 0, "cache_write_tokens": 0,
        "cost_usd": round(per_req, 6),
    })
    body = json.dumps({"q": query, "num": num, "gl": "us", "hl": "en"}).encode("utf-8")
    headers = {"X-API-KEY": api_key, "Content-Type": "application/json",
               "Accept": "application/json"}
    sec = config.get("security", {}) or {}
    if safe_request is None:
        raise RuntimeError("security.safe_request not available")
    resp = safe_request("POST", "https://google.serper.dev/search",
                        body=body, headers=headers,
                        timeout=int(sec.get("timeout", 20)),
                        max_bytes=int(sec.get("max_bytes", 2_000_000)))
    status = resp.get("status", 0)
    raw = resp.get("body", b"")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    if status >= 400:
        budget.settle(reservation, {
            "requests": 1, "input_tokens": 0, "output_tokens": 0,
            "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 0.0,
        }, status="error")
        raise RuntimeError(f"search http {status}: {raw[:200]}")
    try:
        data = json.loads(raw)
    except Exception as e:
        budget.settle(reservation, {
            "requests": 1, "input_tokens": 0, "output_tokens": 0,
            "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 0.0,
        }, status="error")
        raise RuntimeError(f"search parse: {e}")
    budget.settle(reservation, {
        "requests": 1, "input_tokens": 0, "output_tokens": 0,
        "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": round(per_req, 6),
    }, status="success")
    return data
