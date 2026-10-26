---
name: vc-project-radar
version: 0.1.0
description: >-
  Deterministic daily/weekly early-stage project radar. Scans free/open public
  sources into a research-priority queue (new discoveries / major updates /
  historical backfills), with a pending uncertainty queue, a bilingual
  deep-research handoff queue, a budget ledger, and a public contact-hidden
  HTML+JSON report. Use when the user asks for a "project radar", "daily/weekly
  startup scan", "what launched / updated this window", or a recurring
  early-stage discovery digest. Offline fixture runs with no network by default;
  live sources require explicit --live. Reports are research priorities, not
  investment recommendations; absence of data is recorded as unknown, never as a
  negative signal.
license: MIT
---

# vc-project-radar

Turn free/open public sources into a **research-priority queue** — not an
investment memo. Scripts do the deterministic work; the agent handles retrieval,
judgement and narrative.

## When to use

- "跑一下今天/本周的项目雷达" / "project radar for this window"
- "what launched / changed in [source] since as_of"
- A recurring daily/weekly early-stage discovery digest

Do **not** use for deep diligence on one company — that is the L1/L2 path and a
manual handoff, not this skill's automatic output.

## Inputs

```json
{
  "mode": "daily | weekly",
  "as_of": "YYYY-MM-DD",
  "timezone": "Asia/Shanghai",
  "config": null,
  "store": null,
  "out": null,
  "live": false
}
```

- `as_of` is **fixed**; the runner never calls `now` to silently move the window.
- `live=false` (default) runs the bundled offline fixture — zero network, zero keys.
- `live=true` enables real network sources; each must also be explicitly enabled
  in config `sources.per_source.<id>.enabled=true`.

## Outputs

A public, contact-hidden report in two forms (single-page HTML + JSON), plus a
durable private store outside the repo:

- **three buckets**: new discoveries / major updates / historical backfills;
- **pending** uncertainty queue (ambiguous identity is never force-merged);
- **handoff** research queue (bilingual China/global deep research);
- **source/provider status** panel showing `not_configured` honestly;
- **budget ledger** with daily/weekly request + token caps and soft/hard stops.

## Steps

1. Resolve config (`mode`, `timezone`, `lookback_days`, store/output paths,
   source registry, research providers, budget caps).
2. Build a fixed half-open window: daily `[prior day, today)`, weekly
   `[prior 7 days, today)` in the configured timezone; future data excluded.
3. Open the private store (refuses paths inside the repo); load cursors.
4. Collect observations through SSRF-safe fetch; bounded retries; partial source
   failures do not abort the run.
5. Bucket observations in the durable store (dedup by source_record_id and
   canonical event; repeat delivery is idempotent).
6. Enrich only via configured providers; a missing provider is
   `not_configured` + an agent handoff — never fabricated DD.
7. Recursively redact contacts/secrets, then write escaped HTML + JSON.
8. Persist a run checkpoint so `replay --run-id` re-renders offline.

## Failure states (honest, not silent)

- A source 429/403 → `rate_limited`, backoff, **not** treated as NOT FOUND.
- A missing search/LLM provider → `not_configured` in the report; L0 inventory
  still runs; L1/L2 waits for explicit configuration + token caps.
- A store/output path inside the repo → rejected; private storage must be outside.
- Partial source/enrich errors are listed in the report, distinct from "zero new".

## Privacy boundary

Only official public business/academic contact entries are referenced; founder
PII (name/LinkedIn/X/bio) stays local-only and never enters the public pool.
Reports recursively redact contact/person/founder/linkedin/twitter/bio/token/
api_key/bearer/secret fields and email strings. No outreach is auto-sent.

## Examples

When this skill is symlinked into a host skills directory, use the root-resolving
wrapper (it locates the repo independent of cwd):

```bash
# offline deterministic sample (no network)
python skills/vc-project-radar/scripts/run.py daily --as-of 2026-10-26
```

From a checkout root, the package entry point is equivalent:

```bash
python -m radar daily --as-of 2026-10-26          # offline deterministic sample
python -m radar check-config                      # resolved config + provider/budget
python -m radar weekly --as-of 2026-10-26        # weekly 7-day dedup aggregation
python -m radar replay --run-id <run_id> --out ./out   # re-render a checkpoint
python -m radar correct --entity-id <id> --reason "manual fix" --patch '{"primary_industry":"Robotics"}'
python -m radar registry                          # source adapter status
```

See `examples/sample_report.html` for a sanitized simulated sample and
`reference/cli.md` for the full flag contract.

## Acceptance tests

- Upsert never overwrites a manual anchor.
- A batch/launch date older than the window lands in historical backfill, not as
  "new today".
- Rate-limit is recorded as `rate_limited`, not NOT FOUND, and retried.
- Repeat run_id is a no-op delivery (idempotent), rows do not grow.
- Report contains no contact/private string and no absolute local path.
- Missing provider surfaces as `not_configured`; unknown stays unknown.
