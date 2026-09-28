---
name: pe-sourcing-baseline
version: 0.1.0
description: >-
  Official-baseline playbooks for the early-stage deal lifecycle adapted
  from Anthropic's open-source financial-services private-equity skill set
  (Apache-2.0): deal sourcing, inbound screening pass/fail, workstream
  diligence checklists, and IC memo structure. Use as the disciplined
  backbone behind Awesome-VC — invoke for founder outreach drafting,
  screening an inbound teaser/deck, building a diligence request list, or
  structuring an IC memo. The deep, parallel web research is delegated to
  vc-analyst; this skill carries the checklists and standards.
license: Apache-2.0 (adapted)
x-audit:
  audited_on: "2026-09-28"
  provenance: "https://github.com/anthropics/financial-services (Anthropic, official)"
  upstream_license: "Apache-2.0"
  network_access: none
  data_egress: none
  adaptation: "Condensed and re-authored for early-stage VC from the PE vertical skill list; see NOTICE"
---

# PE sourcing baseline (Anthropic-adapted)

Four plays that anchor the funnel. They are deliberately checklist-heavy —
the expensive part of early-stage work is skipping a question, not writing prose.

## 1. Deal sourcing (`/source`)

- Maintain a thesis-tagged target universe; every sourced company gets one
  row in `candidates.jsonl` with source URL and date.
- **Founder outreach** (first-touch email): one sentence of specific
  evidence you saw their product/post, one sentence on why it fits your
  thesis, one low-friction ask (15-min call / reply with a deck link).
  No attachments on cold mail, no calendar link pressure.
- Log every outreach and response; stale (>30 d no reply) closes itself.

## 2. Deal screening — 20-minute pass/fail

Run on every inbound teaser/deck before allocating research time:

- [ ] **Stage/check fit**: within fund stage, geography, check-size band?
- [ ] **Problem specificity**: named customer pain vs generic "AI for X"
- [ ] **Evidence of demand**: paying customers / pilots / waitlist quality
      (a number with a source, or explicitly NOT FOUND)
- [ ] **Founder fit**: relevant domain depth, technical ability to build it
- [ ] **Structural attractiveness**: can a winner in this space return the fund?
- [ ] **Instant kills**: regulated activity with no plan, two co-founders
      splitting 49/51 with no vesting, pure services revenue, pre-existing
      litigation — any one is a documented pass

Output: one paragraph verdict + PASS / DISCUSS / TRACK + the single biggest
open question. Never a silent no.

## 3. Diligence checklist (by workstream)

Kick off only after screening passes. Hand research to `vc-analyst`
sub-agents; this is the coverage contract:

- **Commercial**: ICP, sales cycle, win/loss, 5 reference calls incl. 2
  cold (not introduced), churn reasons, pricing power
- **Product/tech**: architecture, what is bought vs built, technical debt,
  security posture, AI-dependency risk (thin wrapper vs defensible)
- **Market**: TAM/SAM/SOM bottoms-up, category dynamics, competitor depth
- **Team**: founder references (5-10 back-channel), hiring bar, co-founder
  history, key-person risk
- **Financial/legal**: cap table cleanliness, IP assignment, revenue
  quality/cohort, runway, related-party deals, regulatory exposure
- **Unit economics**: CAC payback, LTV/CAC, gross margin, NRR — with the
  raw cohort attached; stage-adjust expectations (pre-revenue → N/A, not 0)

## 4. IC memo structure

Stage-route: pre-seed/seed uses the 12-section early memo in
`../../pipeline/triage_workflow.md` (with tripwires and first-call
questions); from Series A with full financials, the local `ic-memo` skill
takes over. Either way the memo closes with:

1. Recommendation: PURSUE / TRACK / PASS
2. Three thesis pillars, each with cited evidence
3. Top three risks + the specific evidence that would kill the deal
4. Proposed terms and ownership impact

> Attribution: adapted from the private-equity vertical of
> `anthropics/financial-services` (Apache License 2.0). No MCP data
> connectors are included — those require separate paid subscriptions.
> Full notice: `NOTICE`.
