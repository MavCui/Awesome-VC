---
name: vc-yc-batch
version: 0.1.0
description: >-
  Pull a full Y Combinator batch (S26/W26/F25/X25) into the candidate pool:
  every company's one-liner, website, tags, regions, team size, launch date
  and founder profiles (name, title, LinkedIn, X, bio) from the YC company
  page, then optionally enrich each company and tag press buzz. Use when the
  user names a YC batch, asks for a "Demo Day review", "YC X26 companies",
  or wants the quarterly batch ingested instead of hand-reviewed. Data is
  read from the free yc-oss static mirror (daily rebuild of YC's public
  search index) plus public YC company pages; no login, no key.
license: MIT
---

# vc-yc-batch

Replaces the quarterly "hand-review the Demo Day directory" ritual with one
command: the whole batch lands in your candidate pool, founder-linked.

## When to use

- "拉一下 YC S25 批次" / "ingest batch X25" / "what's in the YC W26 batch"
- Quarterly Demo Day scheduled run (see
  `../../integrations/doubao/cron_yc_quarterly.md`)

Do not use for non-YC company lists — use `vc-company-enrich` directly.

## Inputs

```json
{
  "batch": "S25",                 // W/S/F/X + 2-digit year, or "Summer 2025"
  "limit": 40,                    // optional cap (founder pages are fetched)
  "with_founders": true,          // public YC company pages, ~0.7s each
  "enrich": true,                 // hand companies to vc-company-enrich (agent)
  "tag_buzz": true                // agent web search: TechCrunch / VentureBeat
}
```

## Outputs

- `data/snapshots/yc/<season>-<year>.json` — structured batch
- `data/snapshots/yc/<season>-<year>.md` — per-company digest incl. founders
- upserts into `data/candidates/candidates.jsonl` (source=`yc`, dedupe by domain)

## How to run

```bash
# list batches the mirror currently has
python skills/vc-yc-batch/scripts/fetch_batch.py --list-batches
# pull one batch (founder pages included)
python skills/vc-yc-batch/scripts/fetch_batch.py --batch S25
# small trial first
python skills/vc-yc-batch/scripts/fetch_batch.py --batch S25 --limit 20
```

`--enrich` / `--tag-buzz` flags are intentionally **agent-orchestrated**
(they need live web search), not scripted: the CLI emits structured company
records, then the calling agent runs `vc-company-enrich` per company and
searches `"<name>" (TechCrunch OR VentureBeat)`, attaching hits as
`press_buzz` on the pool record.

## Data provenance

1. `https://yc-oss.github.io/api/meta.json` and
   `batches/<slug>.json` — static mirror rebuilt daily from YC's public
   search index (the same free source used by alantgoff/Scout). 404 means
   the batch file is not published yet; the script never treats that as
   "empty batch".
2. `ycombinator.com/companies/<slug>` — public page; founder data is parsed
   from the embedded JSON (full_name / title / linkedin_url / twitter_url /
   founder_bio). Single-threaded, 0.7 s polite delay; failures are recorded
   `NOT FOUND`, the batch still completes.

Batch shorthand: W = Winter, S = Summer, F = Fall, X = YC's own "X" batch.

## Boundaries

- Acquired / inactive / public companies are skipped (not seed-stage targets).
- No login, no Algolia key handling, no private data, no email collection.
- A batch membership is recorded as evidence of stage ("launched + seed
  funded by definition") — nothing else is inferred from it.
