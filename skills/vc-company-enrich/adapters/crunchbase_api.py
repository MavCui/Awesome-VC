#!/usr/bin/env python3
"""Crunchbase API adapter — PAID, intentionally a stub in v1.

Interface contract:

    enrich_crunchbase(*, name: str | None = None,
                      website: str | None = None,
                      linkedin: str | None = None) -> dict

Returns a partial profile aligned with schema/company_profile.schema.json:
hq, founded_year, employee_count_range, stage, last_round{date,amount,
investors[],source_url}.

Activation:
  1. Provision a Crunchbase API key (or OAuth token): CRUNCHBASE_API_KEY.
  2. Implement against https://data.crunchbase.com/docs (Entity Lookup /
     Organization endpoint, website-domain filter for exact identity).
  3. Merge into the free profile; always attach source_url + accessed_at;
     on conflicting round figures, append to signals.conflicts — do NOT
     overwrite the SEC Form D value.
"""
from __future__ import annotations

import os


def enrich_crunchbase(*, name: str | None = None, website: str | None = None,
                      linkedin: str | None = None) -> dict:
    if not os.environ.get("CRUNCHBASE_API_KEY"):
        return {"state": "NOT_FOUND", "reason": "CRUNCHBASE_API_KEY not configured (paid adapter)"}
    raise NotImplementedError(
        "Paid adapter: wire to Crunchbase REST once a key is provisioned."
    )
