---
name: vc-company-enrich
version: 0.1.0
description: >-
  Build a unified, evidence-grounded company profile from a name, website or
  founder LinkedIn: positioning, socials, GitHub org and 90-day activity,
  and SEC Form D private-raise filings (date, amount, issuer), merged into
  one schema that downstream scoring and memo skills consume. Use to
  "enrich this company", "build a profile for", hydrate a candidate before
  scoring, or refresh a tracked company's facts. Every field carries a
  source URL, access time and a CONFIRMED/ESTIMATED/NOT_FOUND state;
  conflicting values are kept, not averaged. Harmonic MCP and Crunchbase
  are paid adapters that activate when API keys are present.
license: MIT
---

# vc-company-enrich

The shared "raw-material library" for the Score/Decide stages. One company
in, one `company_profile.schema.json` document out — the shape Scout and the
memo skills already understand.

## When to use

- After sourcing adds a domain (PH / YC / manual) and before scoring.
- "查一下这家公司的背景 / GitHub / 融资记录"
- Refreshing longlisted companies (scheduled; see cron runbook)

## Free source chain (all working without keys)

| # | Source | Yields |
|---|---|---|
| 1 | Company website | title, positioning meta, LinkedIn/GitHub/X links, careers-page signal |
| 2 | GitHub REST API | org/user, public repos, repos pushed in last 90 d + their stars (60 req/h unauthenticated; `GITHUB_TOKEN` → 5,000) |
| 3 | SEC EDGAR full-text + filing XML | name-matched Form D: filing date, issuer, offering/sold amount |
| 4 | Paid adapters (off) | Harmonic MCP, Crunchbase — stubs in `adapters/`, light up with keys |

Fuzzy EDGAR matches are filtered against the company name (distinctive-token
match) so "Autumn" does not inherit "Autumn Lane Diversified Strategies"'s
fund filing. Remaining ambiguity goes to `signals.conflicts`.

## How to run

```bash
# one company
python skills/vc-company-enrich/scripts/enrich.py --website https://useautumn.com --name Autumn
# a whole YC snapshot
python skills/vc-company-enrich/scripts/enrich.py \
  --batch-file data/snapshots/yc/summer-2025.json --limit 10
```

Output: `data/profiles/<domain>.json`, schema in
`schema/company_profile.schema.json`. 7-day on-disk cache makes re-runs
cheap; results are idempotent (update, never duplicate).

## Evidence discipline

- **Three states**: CONFIRMED (named citable source), ESTIMATED (derived,
  reasoning shown), NOT FOUND (list what was checked). Absence is reported
  explicitly — a company with no GitHub, no Form D and no press *is* signal.
- **Grade**: high/medium/low/insufficient from how many free sources
  confirmed. A `low` profile on a pre-seed company is normal, not a failure.
- **No rounding up**: two different round figures are both kept with URLs.

## Paid adapters

`adapters/harmonic_mcp.py` and `adapters/crunchbase_api.py` define the exact
function contracts and return partial-profile fragments. Set
`HARMONIC_API_KEY` / `CRUNCHBASE_API_KEY` and implement against the official
APIs; merge paid fragments over free data without dropping free sources.
Without keys they return `{"state": "NOT_FOUND"}` — they never fabricate.

## Boundaries

- Public data only; respects robots/ToS; identifies itself via User-Agent;
  contact email can be set via `AWESOME_VC_CONTACT`.
- Does not score, rank, write memos or send outreach.
