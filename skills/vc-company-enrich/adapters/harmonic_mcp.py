#!/usr/bin/env python3
"""Harmonic MCP adapter — PAID, intentionally a stub in v1.

Interface contract (do not change casually: enrich.py and memos depend on it):

    enrich_harmonic(*, name: str | None = None,
                    website: str | None = None,
                    linkedin: str | None = None) -> dict

Returns a *partial* profile using the SAME keys as
schema/company_profile.schema.json, e.g.::

    {
      "company": {"hq": "...", "employee_count_range": "11-50",
                  "founded_year": 2024, "stage": "Pre-Seed"},
      "sources": [{"name": "Harmonic", "url": "...", "state": "CONFIRMED", ...}]
    }

Activation:
  1. Harmonic exposes an MCP server; configure it in the host agent
     (Claude Code .mcp.json / Doubao MCP config) with HARMONIC_API_KEY.
  2. Implement the call below against the official endpoint documented at
     https://www.harmonic.ai/ (company enrichment endpoint).
  3. enrich.py's caller merges the returned partial over the free-source
     profile; paid-source values must keep their own source entries.

Never fabricate values when the key is missing — return {"state": "NOT_FOUND"}.
"""
from __future__ import annotations

import os


def enrich_harmonic(*, name: str | None = None, website: str | None = None,
                    linkedin: str | None = None) -> dict:
    if not os.environ.get("HARMONIC_API_KEY"):
        return {"state": "NOT_FOUND", "reason": "HARMONIC_API_KEY not configured (paid adapter)"}
    raise NotImplementedError(
        "Paid adapter: wire to the Harmonic MCP / API once a key is provisioned."
    )
