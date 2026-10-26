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
| `registry` | List source adapters with implemented/validated/probed status. |
| `check-config` | Resolve config; show providers/budget, never secrets. |

## Flags

- `--as-of` (required) fixed local date; the runner never calls `now()`.
- `--live` enables real network sources; each must also be enabled in config.
- `--store PATH`, `--out PATH` override the private defaults (must stay outside the repo).
- `--config PATH` supplies a custom config; `--timezone` overrides.

## Layout contract

- Private store + reports live outside the repo (default `~/.local/share/awesome-vc/`);
  paths inside the repo are rejected.
- Run id = `mode + window + fingerprint(enabled sources, research providers)`, so a
  newly enabled source yields a new run id and is not falsely suppressed.
- Public reports are escaped HTML+JSON; contacts/secrets/absolute paths redacted.
