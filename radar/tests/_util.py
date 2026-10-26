"""Shared test helpers for B tests."""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from radar.budget import BudgetLedger  # noqa: E402
from radar.timewindows import make_window  # noqa: E402


def make_test_config(**overrides) -> dict:
    cfg = {
        "mode": "offline",
        "timezone": "Asia/Shanghai",
        "lookback_days": 3,
        "security": {
            "timeout": 5,
            "max_bytes": 2_000_000,
            "user_agent": "radar-test/0.1",
            "allow_private": False,
        },
        "budget": {
            "soft_pct": 80,
            "hold_stages": ["L1", "L2"],
            "daily": {"requests": 500, "input_tokens": 0, "output_tokens": 0,
                      "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 1.0},
            "weekly": {"requests": 2000, "input_tokens": 0, "output_tokens": 0,
                       "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 5.0},
            "prices": {
                "search": {"usd_per_request": None},
                "fetch": {"usd_per_request": 0.0},
                "model": {"input_per_1m_tokens": None, "output_per_1m_tokens": None,
                          "cache_read_per_1m_tokens": None, "cache_write_per_1m_tokens": None},
            },
        },
        "sources": {"default_enabled": False,
                    "per_source": {"fixture": {"enabled": True, "status": "implemented"}}},
        "research": {"search_provider": "none", "llm_provider": "none", "llm_model": None},
    }
    cfg.update(overrides)
    return cfg


def make_test_window(as_of="2026-10-26", mode="daily") -> dict:
    return make_window(mode, as_of, "Asia/Shanghai", lookback_days=3)


def make_budget(cfg: dict, period: str = "daily") -> BudgetLedger:
    return BudgetLedger(cfg, period=period)
