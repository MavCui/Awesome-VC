<div align="center">

<img src="assets/cover.png" alt="Awesome VC — open-source deal-flow operating kit" width="100%"/>

# Awesome VC

**An open-source deal-flow operating kit for finding founders, triaging launches, and diligence-ing early-stage startups with AI agents — not spreadsheets.**

一款开源的早期投资「找项目 → 筛选 → 打分 → 尽调 → IC memo」Agent Skills 工具包。

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](#license)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-SKILL.md-success)](skills/)
[![Python stdlib](https://img.shields.io/badge/scripts-stdlib%20only-orange)]()
[![Evidence policy](https://img.shields.io/badge/evidence-CONFIRMED%20%2F%20ESTIMATED%20%2F%20NOT%20FOUND-critical)]()

</div>

---

## Why this exists

Early-stage sourcing is a **repetitive information pipeline** dressed up as taste:
scan Product Hunt every week, hand-review every YC Demo Day batch, chase
funding filings, open ten browser tabs per company, and still write a memo
full of politely rounded numbers.

**Awesome VC turns the repeatable part into agent skills and keeps the
judgment with you.** It is one domain-keyed candidate pool, a set of
portable `SKILL.md` playbooks, and small auditable scripts that run the same
way in the Doubao agent, Claude Code, Codex or Cursor.

> All outputs are **research drafts for human decision-making**. This kit
> does not make investment recommendations and never fabricates a fact:
> every figure is `CONFIRMED` (with a source URL), `ESTIMATED` (with
> reasoning), or explicitly `NOT FOUND`.

## The pipeline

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

## What's inside

### 🔭 Private sourcing skills (built here, free data sources)

| Skill | What it does | Live source |
|---|---|---|
| [`vc-ph-snapshot`](skills/vc-ph-snapshot/) | Pulls the PH weekly/monthly leaderboard, resolves real company domains, classifies launches as **incumbent feature / v2+ iteration / indie startup**, pushes indies to the pool | hunted.space mirror (PH itself is Cloudflare-protected — grade documented in the skill) |
| [`vc-yc-batch`](skills/vc-yc-batch/) | Ingests a whole YC batch (`S26`, `W26`, `F25`, `X25`): one-liner, site, tags, regions, team size, **founder name/LinkedIn/X/bio** | yc-oss static mirror + public YC company pages |
| [`vc-company-enrich`](skills/vc-company-enrich/) | Builds one evidence-graded company profile: positioning, socials, **GitHub org + 90-day velocity**, **SEC Form D** filings; paid adapters (Harmonic/Crunchbase) slot in when keys exist | company site · GitHub API · SEC EDGAR |

### 🧭 Curated vendor skills (audited & adapted, not blindly installed)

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

## 60-second demo (real data, 2026-09)

```bash
# Product Hunt monthly top → resolved domains → classified → candidate pool
python skills/vc-ph-snapshot/scripts/fetch_hunted.py --period monthly --month 2026-09
python skills/vc-ph-snapshot/scripts/classify.py \
  --snapshot data/snapshots/ph/monthly_2026-09.json
#   {'indie_startup': 5, 'needs_human_review': 2, 'incumbent_feature': 1}

# YC Summer 2025 → companies + founders
python skills/vc-yc-batch/scripts/fetch_batch.py --batch S25 --limit 5
#   Stormy · stormy.ai · Robert Lukoszko (linkedin.com/in/karmedge) …

# Enrich any company → website, GitHub 90-day velocity, SEC Form D
python skills/vc-company-enrich/scripts/enrich.py --domain mastra.ai --name Mastra
#   grade=medium · 100 repos · 27 active in 90d · ~28.8k stars on active repos
```

A complete worked memo (Mastra, verdict **TRACK**, every gap stated as NOT
FOUND): [`data/memos/example-mastra.md`](data/memos/example-mastra.md).

## Install

No build step, Python 3 standard library only.

```bash
git clone https://github.com/ZhanlinCui/Awesome-VC.git
cd Awesome-VC
python -m py_compile skills/vc-*/scripts/*.py pipeline/*.py   # optional smoke
```

### As agent skills

The kit follows the open [Agent Skills](https://agentskills.sh) convention
(`SKILL.md` + YAML frontmatter), so it is portable across hosts:

- **Claude Code / Codex / Cursor** — symlink the skill directories:
  ```bash
  mkdir -p ~/.claude/skills
  for d in skills/vc-*; do ln -s "$(pwd)/$d" ~/.claude/skills/; done
  # vendor skills if you want them too:
  for d in skills/vendor/*; do ln -s "$(pwd)/$d" ~/.claude/skills/; done
  ```
- **Doubao agent** — copy / symlink the same directories into your user
  skills directory; the Python scripts and schemas work unchanged. Host-only
  pieces (scheduled jobs) live under `integrations/doubao/`.

Optional environment:

```bash
cp .env.example .env        # GITHUB_TOKEN (5000 req/h), HARMONIC_API_KEY, CRUNCHBASE_API_KEY
```

Everything works without keys at reduced rate limits / with paid fields
returning `NOT FOUND`.

## Scheduling

| Job | Cadence | Notes |
|---|---|---|
| PH weekly digest | Mondays 08:00 CST | `integrations/doubao/cron_ph_daily.md` |
| PH monthly digest | 1st of month 08:00 CST | same skill, `--period monthly` |
| YC batch ingest | 4 Demo-Day windows/year | `integrations/doubao/cron_yc_quarterly.md`; verify exact dates each cycle |
| Tracked-company refresh | daily 07:30 CST (optional) | longlisted+ companies re-enriched; changes surface in the digest |

Claude Code/Cursor users can drive the same scripts from cron or GitHub
Actions instead — the scheduling layer is deliberately not in the skills.

## Repository layout

```
skills/
  vc-ph-snapshot/          # PH leaderboard → triage (scripts + reference + examples)
  vc-yc-batch/             # full YC batch → founder-linked candidates
  vc-company-enrich/       # unified evidence-graded profile + paid adapters stub
  vendor/                  # 4 audited, adapted upstream packages (NOTICE/LICENSE)
pipeline/
  triage_workflow.md       # the canonical sourcing→decide SOP
  candidate_pool.schema.json
  pool.py                  # append-only, domain-deduped candidate ledger
data/                      # example outputs from real runs (gitignorable)
integrations/doubao/       # cron query templates + runbook
assets/                    # cover artwork
```

## Evidence & safety contract

- Every external fact carries a source URL, access date and a state; two
  conflicting figures are both kept, never averaged.
- "No GitHub / no Form D / no press" is recorded — **absence is signal**.
- Scripts identify themselves via User-Agent, are single-threaded with polite
  delays, read only public data, never bypass CAPTCHAs, and never auto-send
  outreach.
- Every vendor skill has `x-audit` frontmatter; the unlicensed personal
  project was method-re-authored rather than copied.

## Roadmap

- [ ] `vc-thesis-sourcing`: thesis.yaml + X/GitHub/HN/arXiv cross-source matcher
- [ ] Backtest harness (score at cutoff date vs outcomes)
- [ ] Optional official Product Hunt GraphQL adapter
- [ ] GitHub Actions workflow pack

## License

MIT for the original kit. Adapted vendor portions retain their upstream
licenses — see each package's `NOTICE` / `LICENSE` and
[`SKILLS_AUDIT.md`](SKILLS_AUDIT.md). Data sources remain property of their
operators; use public data responsibly.

<div align="center">

**If this saves your Monday morning, a ⭐ is the cheapest LP commitment ever.**

</div>
