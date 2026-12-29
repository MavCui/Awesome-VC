<p align="center">
  <img src="./assets/readme-cover.webp" alt="Awesome VC: an oak tree inside an acorn" width="100%">
</p>

<div align="center">

# Awesome VC

**An open-source deal-flow operating kit for finding founders, triaging launches, and diligence-ing early-stage startups with AI agents — not spreadsheets.**

一款开源的早期投资「找项目 → 筛选 → 打分 → 尽调 → IC memo」Agent Skills 工具包。

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](#license)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-SKILL.md-success)](skills/)
[![Python stdlib](https://img.shields.io/badge/scripts-stdlib%20only-orange)]()
[![Evidence policy](https://img.shields.io/badge/evidence-CONFIRMED%20%2F%20ESTIMATED%20%2F%20NOT%20FOUND-critical)]()

</div>

---

## VC project radar — deterministic daily/weekly runner (start here)

A stdlib-only Python CLI (`python -m radar`) that turns public open sources into a
**research-priority queue**, not an investment recommendation. It ships an offline
fixture that runs with zero network by default; live sources require explicit
`--live` **and** a per-source enabled flag in config.

架构见 [`docs/architecture.svg`](docs/architecture.svg)（目标架构示意，非已部署状态）。
示例公开报告见 [`examples/sample_report.html`](examples/sample_report.html)。

### Quick start (offline, deterministic)

```bash
# 1) offline deterministic sample — no network, no keys
python -m radar daily --as-of 2026-10-26

# 2) check resolved config + provider/budget status (never prints secrets)
python -m radar check-config

# 3) weekly window (7-day aggregation, deduplicated in the durable store)
python -m radar weekly --as-of 2026-10-26

# 4) re-render a checkpointed run offline (explicit --out), or correct an entity
python -m radar replay --run-id <run_id> --out ./out
python -m radar correct --entity-id <entity_id> --reason "manual fix" \
  --patch '{"primary_industry":"Robotics"}' --store ~/.local/share/awesome-vc/radar.sqlite3

# 5) list source adapters and their real implemented/validated status
python -m radar registry
```

Outputs go to a private store **outside the repo** (default
`~/.local/share/awesome-vc/radar.sqlite3` and `…/out/`). The runner refuses any
store/report path that resolves inside the repo.

What each run produces:
- three buckets — **new discoveries / major updates / historical backfills**;
- a **pending** uncertainty queue (ambiguous identity is never force-merged into a
  false canonical entity);
- a **handoff** research queue for bilingual China/global deep research;
- a **source/provider status** panel that honestly shows `not_configured`;
- a **budget ledger** with daily/weekly request + token caps and soft/hard stops;
- an optional **external signal block** (last30days) on existing cards.

### Optional external signal layer (last30days, off by default)

A social/attention evidence layer can be attached to entities already selected
by the radar. It is deliberately **not** a source adapter:

```bash
python -m radar signal --entity-id <entity_id> --as-of 2026-11-22 --days 7
```

- **attach-only** — no entity creation, no bucket entry, no `pending_review`;
  social posts have no doi/arxiv/github/domain anchor, so they must never vote
  on identity;
- **keyless lanes only** — paid/consent lanes (`x`, `linkedin`, `tiktok`, …)
  are refused by config and by a runtime lane assertion;
- **cost isolation** — subprocess with a throwaway `HOME` and an env allowlist,
  so the host's own paid keys/cookies are not inherited; `--no-browser-cookies`
  is always passed;
- **pinned contract** — agent JSON `schema_version=1.4`, drift fails closed;
- **reach ≠ independent evidence** — signal families are kept separate from
  publisher/issuer evidence and never raise the corroboration count;
- **window discipline** — radar's half-open `[start, end)` maps to
  `--as-of (end-1d) --days (span-1)`, then a second `published_at` filter drops
  out-of-window items instead of backfilling them.

Enable it with `signals.last30days.enabled=true` and point `engine_dir` at either
the upstream repo root or its `skills/last30days` directory (Python ≥3.12).
Tables `signals` / `signal_pending` / `signal_runs` live in the same private
store; none of them participate in the three buckets.

A run id is derived from `mode + window + a fingerprint of enabled sources,
research providers, and the signal layer switch/lanes`. Re-running the same
(window, config) is idempotent — the run is flagged `redelivered` and no
duplicate rows are written. Enabling a new source yields a **new** run id so
newly discovered entries are not falsely suppressed.

### Honest constraints (read before assuming)

- **Offline by default.** The checked-in sample is a *simulated, sanitized*
  fixture (`examples/fixture_offline.json`); it is **not** live-crawled data.
  Real network adapters are registered separately; see `python -m radar registry`,
  which separates `adapter_implemented` (this code exists), `adapter_validated`
  (this code ran the endpoint on a bounded sample), and `endpoint_probed` (a prior
  design-research HTTP reachability check — does **not** imply this collector
  parses it).
- **No free-all guarantee.** "Open/public" does not mean unlimited runtime:
  per-source request budgets, rate-limit backoff and a hard cap are enforced by
  the budget ledger. Commercial databases require an explicit license and are not
  bundled.
- **Absence is not a negative.** "No repo / no filing / no press" is recorded as
  unknown / N/A, never scored as a weak signal.
- **Privacy gate.** Business/academic contact strings that are *publicly posted*
  are stored privately and **redacted recursively** before any public report is
  written; they never appear in public HTML/JSON or in git. Private store, reports
  and logs live outside the repo and are excluded from version control.
- **No scheduler installed.** Daily/weekly entries are fixed-window runs; the
  snippets under `integrations/radar/` are **disabled historical templates** —
  this implementation does not enable or activate any job.
- **Live status is environment-dependent.** The arxiv / GitHub / HN adapters were
  parsed successfully on prior bounded live samples, but the current hardened
  smoke run cannot reach the network from this sandbox (DNS / egress blocked —
  no bypass attempted). Treat adapters as **parser-validated historically**, not as
  a final production e2e test. `python -m radar registry` separates
  `adapter_validated` (past bounded sample) from any current-live claim; the
  checked-in sample is offline and **not** a live result.

### Sources & channels

The canonical list of 64 discovery channels (8 China DB, 9 overseas DB, 11
China media, 11 overseas media, 16 regional, 3 investor directories, 4
verification, 2 vertical) with exact URL / family / use, plus the free-public
vs licensed boundary, family reprint mappings, and the day/week
industry×region×stage query flow, lives in
[`skills/vc-project-radar/SKILL.md`](skills/vc-project-radar/SKILL.md#基础设施与信息源--infrastructure--sources).
Machine-readable registry rows are in `registry.web_discovery_targets` — note
these are **registered targets**, not wired adapters: only arxiv / GitHub /
HN have bounded adapters (default off); the rest are opened by the host agent
when a real search/deepsearch provider is configured.

### Config, private state, budget

Config keys: `mode`, `timezone`, `lookback_days`, `store.path`, `security.*`,
`sources.{default_enabled, per_source}`, `research.{search_provider,
llm_provider, llm_model}`, `output.dir`, `budget.{soft_pct, hold_stages, daily,
weekly, prices}`. Defaults live in `config/default.json`.

- Budget ledger carries per-stage request/token usage. A **null price blocks the
  paid call** (`PriceNotConfigured`) — token/query usage is never assumed to be
  $0. A hard cap raises `BudgetExceeded`; a soft stop holds L1/L2. Set explicit
  token caps and confirmed provider prices before live runs.
- Providers are configured but **not exercised live** by default (no keys in this
  repo). The LLM provider is an OpenAI-compatible chat endpoint; the search
  provider is Serper SERP. Models are configured, real calls are not tested here.

#### Live example (opt-in, not default)

`.env` is **not auto-loaded** by the runner; export the variables yourself, then
pass `--live` and enable sources in a config file:

```bash
cp .env.example .env          # template only; export what you need
export RADAR_LLM_API_KEY=...  RADAR_LLM_BASE_URL=https://api.openai.com/v1 \
       RADAR_LLM_MODEL=gpt-4o-mini RADAR_SEARCH_API_KEY=...
python -m radar daily --as-of 2026-10-26 --live --config my_live.json
```

`my_live.json` must set `mode: "live"` and enable each source you actually want.
Until `budget.prices.model.*_per_1m_tokens` and `budget.prices.search.usd_per_request`
are set to confirmed values, paid calls are blocked by design. A safe starting
template (prices left `null` so paid calls stay blocked until you fill them in):

```jsonc
{
  "mode": "live",
  "timezone": "Asia/Shanghai",
  "research": {
    "search_provider": "serper",
    "llm_provider": "openai_compatible",
    "llm_model": "gpt-4o-mini"
  },
  "sources": {
    "default_enabled": false,
    "per_source": { "arxiv": { "enabled": true }, "github_search": { "enabled": true } }
  },
  "budget": {
    "daily":   { "requests": 500,   "input_tokens": 200000, "output_tokens": 50000,  "cost_usd": 1.0 },
    "weekly":  { "requests": 2000, "input_tokens": 1000000, "output_tokens": 200000, "cost_usd": 5.0 },
    "prices": {
      "search": { "usd_per_request": null },
      "model":  { "input_per_1m_tokens": null, "output_per_1m_tokens": null,
                  "cache_read_per_1m_tokens": null, "cache_write_per_1m_tokens": null }
    }
  }
}
```

For a free-source-only quick start, drop the `research` block (providers stay
`none`) and enable just `arxiv` / `github_search` / `hackernews` — these need no
key and make no paid calls.

### Tests

```bash
# unit + integration + source + core suites:
python -m pytest tests/ radar/tests/ -q

# pytest is a dev dependency; with only the stdlib, run:
python -m unittest discover -s tests -p 'test_*.py' -v
python -m unittest discover -s radar/tests -p 'test_*.py' -v
```

The `tests/` suite uses injected doubles for branch coverage and a separate
real-integration file that runs the offline CLI end-to-end against the durable store.

---

## Why this exists

Early-stage sourcing is a **repetitive information pipeline** dressed up as taste:
scan Product Hunt every week, hand-review every YC Demo Day batch, chase
funding filings, open ten browser tabs per company, and still write a memo
full of politely rounded numbers.

**Awesome VC turns the repeatable part into agent skills and keeps the
judgment with you.** The radar above automates the repeatable discovery loop;
the legacy skills below are manual playbooks for the parts that still need a human.

> All outputs are **research drafts for human decision-making**. This kit
> does not make investment recommendations and never fabricates a fact:
> every figure is `CONFIRMED` (with a source URL), `ESTIMATED` (with
> reasoning), or explicitly `NOT FOUND`.

## Legacy skills & pipeline (historical, manual utilities)

> **These predate the radar runner.** They are manual historical utilities and do
> **not** share the radar's SSRF-safe fetch, budget ledger, checkpoint/idempotency
> or private-store guarantees. Do **not** import or reuse their pool/network code
> inside `radar/`. The PH mirror shipped under `data/` is a historical snapshot
> example — **not** a general commercial-licensed source, and not a bypass for
> Product Hunt's commercial terms.

```
 SOURCING                 SCREEN                  SCORE                   DECIDE
 ─────────────────────── ─────────────────────── ─────────────────────── ──────────────────────
 vc-ph-snapshot  (PH榜)   20-min pass/fail          Quality 35 / Fit 50 /     12-section early memo
 vc-yc-batch     (YC批次)  stage + thesis gates     Signal 15                + tripwires
 manual add              (pe-sourcing-baseline)   (Scout-style, honest)    + first-call questions
        │                         │                        │                        │
        └────▶ candidates.jsonl ──┴──▶ vc-company-enrich ──┴──▶ vc-analyst (multi-agent DD)
                 (one company = one row,                   website · GitHub 90d · SEC Form D
                  append-only history)                                       │
                                                                   thesis-red-team ─▶ PURSUE / TRACK / PASS
```

Full SOP: [`pipeline/triage_workflow.md`](pipeline/triage_workflow.md).

### Private sourcing skills (manual; historical examples)

| Skill | What it does | Source caveat |
|---|---|---|
| [`vc-ph-snapshot`](skills/vc-ph-snapshot/) | Pulls a PH weekly/monthly leaderboard, resolves company domains, classifies launches | Uses a community mirror because producthunt.com is Cloudflare-protected; grade documented in the skill. **Product Hunt commercial use requires written permission from hello@producthunt.com + attribution; no scraping/mirror to bypass.** |
| [`vc-yc-batch`](skills/vc-yc-batch/) | Ingests a YC batch into one-liners, site, tags, team size | Static mirror + public YC company pages; historical example only |
| [`vc-company-enrich`](skills/vc-company-enrich/) | Builds an evidence-graded company profile | Paid adapters (Harmonic/Crunchbase) are **unimplemented stubs** — they return `NOT FOUND` and do **not** call those services even when a key/price is configured. They are placeholders, not working integrations. |

### Curated vendor skills (audited & adapted, not blindly installed)

| Package | Adapted from | Role |
|---|---|---|
| [`pe-sourcing-baseline`](skills/vendor/pe-sourcing-baseline/) | [Anthropic `financial-services`](https://github.com/anthropics/financial-services) (Apache-2.0) | Official-baseline sourcing, screening, DD checklists, IC memo structure |
| [`vc-analyst`](skills/vendor/vc-analyst/) | [yoitsyoung/vc-analyst-skill](https://skills.lc/yoitsyoung/vc-analyst-skill) | Multi-agent DD orchestration + the strict zero-hallucination discipline |
| [`founder-lens`](skills/vendor/founder-lens/) | [shawnpang/startup-founder-skills](https://github.com/shawnpang/startup-founder-skills) (MIT) | Judge a team **through the founder's eyes** — which basics have they solved |
| [`startup-competitors`](skills/vendor/startup-competitors/) | [ferdinandobons/startup-skill](https://github.com/ferdinandobons/startup-skill) (MIT) | Three-wave CI: battle cards, feature matrix, pricing landscape |

> **Note:** [`alantgoff/Scout`](https://github.com/alantgoff/Scout) is a full
> Python/Streamlit *application*, not a skill — it is not installed, but its
> best engineering ideas (domain-keyed identity, 35/50/15 scoring, Form D
> source, yc-oss mirror, evidence validator) shaped this kit. Every upstream
> asset was read and audited first — see [`SKILLS_AUDIT.md`](SKILLS_AUDIT.md).

## Install

No build step, Python 3 standard library only for the radar.

```bash
git clone https://github.com/MavCui/Awesome-VC.git awesome-vc
cd awesome-vc
python -m radar check-config     # smoke: resolves offline config
```

### As agent skills

The kit follows the open [Agent Skills](https://agentskills.sh) convention
(`SKILL.md` + YAML frontmatter), so it is portable across hosts:

- **Claude Code / Codex / Cursor** — symlink the skill directories:
  ```bash
  mkdir -p ~/.claude/skills
  for d in skills/vc-*; do ln -s "$(pwd)/$d" ~/.claude/skills/; done
  ```
- **Doubao agent** — copy / symlink the same directories into your user
  skills directory. Host-only pieces live under `integrations/`.

Optional environment (manual; nothing auto-loads):

```bash
cp .env.example .env   # RADAR_LLM_API_KEY / RADAR_SEARCH_API_KEY / ...
```

The optional paid adapters are unimplemented stubs: they return `NOT FOUND` and do
not call those services, regardless of whether a key/price is configured.

## Scheduling (historical templates; nothing enabled)

| Job | Cadence | Note |
|---|---|---|
| radar daily | manual / your own cron | see disabled `integrations/radar/cron_examples.disabled.md` |
| legacy PH digest | Mondays 08:00 CST | historical template `integrations/doubao/cron_ph_daily.md` — not installed |
| legacy YC batch ingest | 4 Demo-Day windows/year | historical; verify dates each cycle |

No scheduler ships enabled. Claude Code/Cursor users can drive the same scripts
from cron or GitHub Actions themselves.

## Repository layout

```
radar/                     # deterministic runner (CLI / store / budget / report)
config/default.json        # offline defaults
docs/architecture.svg      # target architecture (schematic)
examples/                  # sanitized offline sample report + fixture
integrations/radar/        # DISABLED scheduling templates
skills/
  vc-ph-snapshot/          # legacy PH triage (historical)
  vc-yc-batch/             # legacy YC batch ingest
  vc-company-enrich/       # legacy evidence profile + paid stubs
  vc-project-radar/        # this radar's skill card
  vendor/                  # 4 audited, adapted upstream packages (NOTICE/LICENSE)
pipeline/                  # legacy SOP + candidate ledger
assets/                    # cover artwork
```

## Evidence & safety contract

- Every external fact carries a source URL, access date and a state; two
  conflicting figures are both kept, never averaged.
- "No GitHub / no Form D / no press" is recorded as **unknown / not_applicable**,
  not as a negative signal — absence is not proof of a weak company.
- Scripts identify themselves via User-Agent, are polite, read only public data,
  never bypass CAPTCHAs, and never auto-send outreach.
- Public reports are escaped HTML + JSON: non-http(s) URLs render as inert text,
  contacts/secrets/local paths are redacted, and the private store lives outside
  the repo and is git-excluded.

---

## Roadmap

- [ ] `vc-thesis-sourcing`: thesis.yaml + X/GitHub/HN/arXiv cross-source matcher
- [ ] Backtest harness (score at cutoff date vs outcomes)
- [ ] Official Product Hunt GraphQL adapter **only after written commercial permission**
- [ ] GitHub Actions workflow pack (human-approved)

## License

MIT for the original kit. Adapted vendor portions retain their upstream
licenses — see each package's `NOTICE` / `LICENSE` and
[`SKILLS_AUDIT.md`](SKILLS_AUDIT.md). Data sources remain property of their
operators; use public data responsibly.

<div align="center">

**If this saves your Monday morning, a ⭐ is the cheapest LP commitment ever.**

</div>
