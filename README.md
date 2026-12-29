<p align="center">
  <img src="./assets/readme-cover.webp" alt="Awesome VC: an oak tree inside an acorn" width="100%">
</p>

# Awesome VC

**An early-stage research desk run by agents. The judgment stays with you.**

Sourcing is a repetitive information pipeline dressed up as taste: watch the launch boards, read every batch, open ten tabs per company, then write a memo full of politely rounded numbers. Awesome VC hands the repetitive part to agents and makes them show where every figure came from.

一款早期投资研究工具包：找项目、筛选、打分、尽调，直到写出投委会备忘录。

<p align="center">
  <img src="./assets/figure-deal-memo.svg" alt="A screening memo. A simulated radar run found 4 new items, 0 major updates, 4 backfills and 2 pending. Scoring weights are Fit 50, Quality 35, Signal 15. Facts are marked confirmed, estimated or not found. The decision is signed by a person." width="100%">
</p>

> Outputs are research drafts for a human decision. They are not investment recommendations.

## Three house rules

**A missing number stays missing.** Every figure is `CONFIRMED` with a source URL, `ESTIMATED` with its reasoning, or `NOT FOUND`. Conflicting figures are both kept, never averaged.

**Silence is not a red flag.** No repository, filing or press coverage is recorded as unknown. It never counts against a company.

**Fit outranks polish.** Thesis fit carries half the score, so an excellent company outside your thesis cannot pass one squarely inside it on quality alone.

## Run the radar

The radar is a command-line runner that turns public sources into a reading queue. It needs only the Python standard library, and the sample below works without a network connection or keys.

```bash
git clone https://github.com/MavCui/Awesome-VC.git awesome-vc
cd awesome-vc
python -m radar daily --as-of 2026-10-26
```

The run writes an HTML report and a JSON file to `~/.local/share/awesome-vc/out/`, outside the repository. To see one first, open the [sample report](examples/sample_report.html).

| Section | What lands there |
|---|---|
| **New discoveries** | Projects first seen in this window |
| **Major updates** | Known projects with a material change |
| **Historical backfills** | Older items, kept apart so they never look like news |
| **Pending** | Items whose identity is unclear; they are never merged on a guess |
| **Handoffs** | Questions that need deeper research or a decision from you |

Running the same window with the same configuration twice creates no duplicates.

<details>
<summary><b>More radar commands</b></summary>

```bash
python -m radar check-config                    # configuration, providers and budget; never prints secrets
python -m radar weekly --as-of 2026-10-26       # seven-day window
python -m radar registry                        # what each source adapter can really do
python -m radar replay --run-id <run_id> --out ./out
python -m radar correct --entity-id <entity_id> --reason "manual fix" \
  --patch '{"primary_industry":"Robotics"}' --store ~/.local/share/awesome-vc/radar.sqlite3
```

</details>

## From lead to memo

```mermaid
flowchart LR
    A[Source<br/>PH, YC, manual] --> B[Screen<br/>20 minutes]
    B --> C[Enrich<br/>site, GitHub, Form D]
    C --> D[Score<br/>50 / 35 / 15]
    D --> E[Memo<br/>12 sections]
    E --> F[Red team]
    F --> G{Pursue<br/>Track<br/>Pass}
```

These steps are manual playbooks that an agent follows, separate from the radar. One company is one row, keyed by domain, and its history is only ever appended to. The full procedure is in the [triage workflow](pipeline/triage_workflow.md).

They are older than the radar and do not share its protected fetching, budget ledger or private store.

<details>
<summary><b>Sourcing skills</b></summary>

| Skill | What it does | Source caveat |
|---|---|---|
| [`vc-ph-snapshot`](skills/vc-ph-snapshot/) | Pulls a PH weekly/monthly leaderboard, resolves company domains, classifies launches | Uses a community mirror because producthunt.com is Cloudflare-protected; grade documented in the skill. **Product Hunt commercial use requires written permission from hello@producthunt.com + attribution; no scraping/mirror to bypass.** |
| [`vc-yc-batch`](skills/vc-yc-batch/) | Ingests a YC batch into one-liners, site, tags, team size | Static mirror + public YC company pages; historical example only |
| [`vc-company-enrich`](skills/vc-company-enrich/) | Builds an evidence-graded company profile | Paid adapters (Harmonic/Crunchbase) are **unimplemented stubs** — they return `NOT FOUND` and do **not** call those services even when a key/price is configured. They are placeholders, not working integrations. |

</details>

<details>
<summary><b>Adapted analyst skills, with credits</b></summary>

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

</details>

## What works today

| Part | Status |
|---|---|
| Offline sample run | Works, on simulated and sanitized data |
| arXiv, GitHub and Hacker News adapters | Written, off by default. They parsed real samples in October 2026; the current version has not been re-tested live |
| [64 discovery channels](skills/vc-project-radar/SKILL.md#基础设施与信息源--infrastructure--sources) | A curated reading list for your agent, not 64 integrations |
| Search and LLM providers | Configurable, not tested live here |
| Harmonic and Crunchbase | Placeholders that return `NOT FOUND` |
| Scheduling | Templates only; nothing is switched on |

## Spending and privacy

- **Unknown prices block the call.** If no price is configured for a paid provider, the radar refuses to use it instead of assuming it is free.
- **Budgets have a hard stop.** Requests, tokens and cost are capped by day and week.
- **Contacts are redacted.** Publicly posted contact details stay in the private store and are removed from reports.
- **Nothing is sent.** No outreach, no CAPTCHA bypassing. The radar will not write its store or reports inside the repository.

<details>
<summary><b>Going live: configuration, keys and prices</b></summary>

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

</details>

<details>
<summary><b>Optional social signals (last30days)</b></summary>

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

</details>

<details>
<summary><b>Install as agent skills</b></summary>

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

</details>

<details>
<summary><b>Scheduling templates</b></summary>

| Job | Cadence | Note |
|---|---|---|
| radar daily | manual / your own cron | see disabled `integrations/radar/cron_examples.disabled.md` |
| legacy PH digest | Mondays 08:00 CST | historical template `integrations/doubao/cron_ph_daily.md` — not installed |
| legacy YC batch ingest | 4 Demo-Day windows/year | historical; verify dates each cycle |

No scheduler ships enabled. Claude Code/Cursor users can drive the same scripts
from cron or GitHub Actions themselves.

</details>

<details>
<summary><b>Repository layout and tests</b></summary>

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

```bash
python -m pytest tests/ radar/tests/ -q               # full suite; needs pytest
python -m unittest discover -s tests -p 'test_*.py'   # standard library only, tests/ suite
```

The target architecture is drawn in [`docs/architecture.svg`](docs/architecture.svg); it is a plan, not a deployed system.

</details>

## Next

- [ ] `vc-thesis-sourcing`: match a written thesis across X, GitHub, HN and arXiv
- [ ] Backtest: score at a cutoff date, then compare with what happened
- [ ] Official Product Hunt adapter, only after written commercial permission
- [ ] GitHub Actions workflows with human approval

## License

MIT for the original kit. Adapted vendor portions retain their upstream
licenses — see each package's `NOTICE` / `LICENSE` and
[`SKILLS_AUDIT.md`](SKILLS_AUDIT.md). Data sources remain property of their
operators; use public data responsibly.
