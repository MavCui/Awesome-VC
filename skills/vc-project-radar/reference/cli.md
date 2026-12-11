# Radar CLI reference

The radar is a stdlib-only Python package (`python -m radar`). When this skill is
symlinked into a host skills directory, prefer the root-resolving wrapper
`scripts/run.py`, which locates the repo without relying on the current directory.

## Subcommands

| Command | Purpose |
|---|---|
| `daily --as-of YYYY-MM-DD` | Fixed daily half-open window `[prior day, today)`. |
| `weekly --as-of YYYY-MM-DD` | 7-day aggregation, deduplicated in the durable store. |
| `replay --run-id <id>` | Re-render a checkpointed run offline (use `--out`). |
| `correct --entity-id <id> --reason <r> --patch <json>` | Non-destructive correction. |
| `signal --entity-id <id> --as-of YYYY-MM-DD [--days 7]` | On-demand external signals for one existing entity (attach-only). |
| `registry` | List source adapters with implemented/validated/probed status. |
| `check-config` | Resolve config; show providers/budget, never secrets. |

## Flags

- `--as-of` (required) fixed local date; the runner never calls `now()`.
- `--live` enables real network sources; each must also be enabled in config.
- `--store PATH`, `--out PATH` override the private defaults (must stay outside the repo).
- `--config PATH` supplies a custom config; `--timezone` overrides.
- `signal` also accepts `--days N` (default 7) and builds a half-open
  `[as-of-Nd, as-of)` window; unknown `--entity-id` exits non-zero.

## Company profiles (HTML + JSON)

`company_profiles` is keyed by the store's canonical entity ID. Each recognized
company appearing in the three buckets has five dimensions, even if the L1
provider is not configured. `covered_dimensions` counts source disclosures and
model-assisted judgments together for legacy clients; use `source_observed_dimensions`
and `tentative_dimensions` for separate counts. Neither is a quality score.
`focus_event` records a supported in-window event when one is available;
`lead_dimension` and `priority_gap_dimension` explain the headline selection.
`source_observed` is a source statement, `tentative` is
model-assisted and needs verification, `source_conflict` requires reconciliation,
and `unknown` is not a negative signal. No company score is emitted. Paper,
dataset and ambiguous unanchored records are not forced into a company profile.
Replay shows what the checkpoint actually contains; a pre-upgrade snapshot has
no profile data. Configure L1 explicitly in live mode; `research.max_output_tokens`
optionally overrides its per-entity output reservation.

## Signals config (`signals.last30days`)

| key | meaning |
|---|---|
| `enabled` | master switch; default `false` |
| `engine_dir` | checkout root or the `skills/last30days` skill dir (both layouts resolve `scripts/last30days.py`) |
| `python` | interpreter (must be ≥3.12); default `sys.executable` |
| `modes` | allowed windows; default `["weekly","on_demand"]` |
| `lanes` | keyless lanes only (no cookies, no paid credits) |
| `max_entities_per_run` | deterministic candidate cap |
| `isolation.clean_home` | run with a throwaway `HOME` |
| `isolation.env_allowlist` | env keys passed through (`PATH/HOME/TMPDIR/LANG/TZ`) |
| `isolation.assert_lanes` | refuse if a paid/consent lane is available |
| `budget.max_runs_per_period` | hard cap on engine runs per window |
| `consent.*` | browser cookies / local corpus / person mode / engine store — all `false` |

Signal rows are stored in `signals`, with run telemetry in `signal_runs`; neither
table participates in entity bucketing or `pending_review`.

## Layout contract

- Private store + reports live outside the repo (default `~/.local/share/awesome-vc/`);
  paths inside the repo are rejected.
- Run id includes the window, offline/live mode, enabled sources, research providers,
  signal configuration and company rubric version. Completed runs with the same ID
  reuse their saved report instead of calling providers again.
- Public reports are escaped HTML+JSON; contacts/secrets/absolute paths redacted.
