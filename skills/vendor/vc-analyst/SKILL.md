---
name: vc-analyst
version: 0.1.0
description: >-
  Institutional-grade startup due diligence through a multi-agent
  orchestration pattern (adapted from yoitsyoung/vc-analyst-skill): a thin
  managing-partner agent fans out parallel research on product,
  competition, traction and tech, plus founder background, social influence
  and track record, then synthesizes a scored, stage-calibrated investment
  memo. Use whenever the user asks to "analyze/evaluate/DD this startup",
  "should I invest in", "analyze these founders", or passes a batch of
  company URLs/names to assess. Enforces a zero-hallucination policy:
  every claim is CONFIRMED, ESTIMATED or NOT FOUND with a source.
license: methodology adaptation (personal author; review NOTICE)
x-audit:
  audited_on: "2026-09-28"
  provenance: "https://skills.lc/yoitsyoung/vc-analyst-skill (personal author, third-party registry)"
  upstream_license: "not stated upstream — methodology re-authored, no upstream files redistributed"
  network_access: "via host agent web tools only (general_search/web_fetch)"
  data_egress: none
  security_review: "Removed upstream references to exa/brave MCPs not present here; prompts contain no hooks, env exfiltration or install commands"
---

# vc-analyst — multi-agent startup DD

The main agent is a thin orchestrator (managing partner). Each research
dimension runs in its own context window (a junior analyst), and only
structured summaries return. This keeps a batch DD from collapsing under
raw web content and lets dimensions run in parallel.

## Zero-hallucination policy (the core rule)

1. **If you didn't find it, write NOT FOUND** — and list what was searched.
   Never fill a plausible-looking blank.
2. Tag every fact:
   - `CONFIRMED` — specific data point from a named, citable source
   - `ESTIMATED` — derived from indirect evidence; show the reasoning
   - `NOT FOUND` — searched, empty; the absence itself is signal
3. **Every claim carries a source URL and access date.**
4. Confidence per dimension: high / medium / low.
5. Never round ambiguity up: "users unclear — bio says 10k+, no independent
   verification" beats a fake number.

## Stage detection (decides dispatch + scoring baseline)

| Stage | Signals | Analysis weight |
|---|---|---|
| 💡 Idea/pre-product | waitlist, no screenshots | skip traction; team ≈ 90% of thesis |
| 🔧 Building/pre-launch | GitHub active, alpha/beta | tech deep-dive high value |
| 🌱 Launched/early | live <12 mo, seed | growth rate > absolute numbers |
| 📈 Growth | A-round+, meaningful metrics | all dimensions; data gaps are red flags |
| 🏢 Mature | multi-year, institutional | unit economics & gaps decisive |

Scorecards must carry `stage_context`; a pre-product company is N/A on
traction, never 1/10.

## Dispatch plan (parallel sub-tasks)

**Project component**
- **Product scout** — what it does/for whom, philosophy, features vs
  roadmap, UX, docs quality, pricing/model
- **Competitive intel** — 3-5 direct competitors, moat, GTM/business-model
  differences, position (leader/challenger/niche), switching costs
- **Traction analyzer** — social growth, user/revenue evidence; crypto →
  on-chain; label every figure CONFIRMED/ESTIMATED/NOT FOUND
- **Tech deep dive** — GitHub org, repos, activity, stack signals, code
  cadence (use `vc-company-enrich` output first; add manual research)

**Founder component**
- **Background scout** — education, career, domain fit, prior builds
- **Social influence** — audience quality over follower count; thought
  leadership on the exact problem space
- **Track record** — past companies, exits, funding history; wealth signals
  only when publicly citable

Each returns a compact JSON: `{dimension, findings[], evidence[],
confidence, gaps[]}`. One blocked source never aborts the pipeline.

## Available tools in THIS environment

Use `general_search`, `web_fetch`, and the local `vc-company-enrich` /
`vc-yc-batch` outputs. The upstream skill referenced exa/brave MCP servers;
they are deliberately **not** required here. Never invent tool names.

## Synthesis

1. Cross-project comparison when input is a list (positioning matrix).
2. Score per stage; produce the 12-section early memo defined in
   `../../pipeline/triage_workflow.md`, closing with
   **VERDICT: PURSUE / TRACK / PASS**, tripwires and first-call questions.
3. Hand the memo to `thesis-red-team` before any PURSUE.

> Attribution: architecture adapted from yoitsyoung/vc-analyst-skill,
> distributed via skills.lc. Upstream declares no license; therefore this
> is a from-scratch re-authoring of the documented method, not a verbatim
> copy. See `NOTICE`.
