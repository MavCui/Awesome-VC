"""Registry access for radar sources and providers.

Public API:
- load_sources_registry() -> dict
- load_providers_registry() -> dict
- get_source(name) -> dict | None
- list_rows() -> list[dict]   # C-facing row shape
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

_DIR = Path(__file__).resolve().parent


def load_sources_registry() -> dict:
    with (_DIR / "sources.json").open("r", encoding="utf-8") as f:
        return json.load(f)


def load_providers_registry() -> dict:
    with (_DIR / "providers.json").open("r", encoding="utf-8") as f:
        return json.load(f)


def get_source(name: str) -> Optional[dict]:
    for row in load_sources_registry()["sources"]:
        if row["source"] == name:
            return row
    return None


def list_rows() -> list:
    """C-facing flattened rows: source, family, status, endpoint, live_tested, note."""
    rows = []
    for row in load_sources_registry()["sources"]:
        rows.append({
            "source": row["source"],
            "family": row["family"],
            "status": row["status"],
            "endpoint": row["endpoint"],
            "live_tested": bool(row.get("live_tested")),
            "note": row.get("note", ""),
        })
    for row in load_providers_registry()["providers"]:
        rows.append({
            "source": row["source"],
            "family": row["family"],
            "status": row["status"],
            "endpoint": row["endpoint"],
            "live_tested": bool(row.get("live_tested")),
            "note": row.get("note", ""),
        })
    return rows


def list_web_discovery_targets() -> list:
    """Top-level discovery leads for host-Agent real search.
    Independent from 'sources'; collect() never invokes these."""
    return list(load_sources_registry().get("web_discovery_targets", []))
