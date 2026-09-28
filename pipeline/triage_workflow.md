# Triage workflow — sourcing → screen → score → decide

The canonical operating loop every skill in this kit plugs into. One
company = one row in `data/candidates/candidates.jsonl` (domain-keyed), no
matter how many sources discovered it.

```
 SOURCING                    SCREEN                     SCORE                     DECIDE
 ─────────────────────────  ─────────────────────────  ────────────────────────  ─────────────────────────
 vc-ph-snapshot   ──┐
 vc-yc-batch      ──┼──▶ candidates.jsonl ──▶ pe-sourcing-baseline   ──▶ three-component score ──▶ early IC memo
 manual add       ──┘    (domain-keyed        20-min pass/fail         Quality / Fit / Signal      12 sections
 (enrich.py               dedupe, append-      (PASS/DISCUSS/TRACK)     default weights 35/50/15    + tripwires
  --domain)               only history)                                                                   │
                          │                                                         │                       ▼
                          └──▶ vc-company-enrich (profile, Form D, GitHub) ◀──┘               thesis-red-team ──▶ PURSUE / TRACK / PASS
                                        ▲                                                                    │
                                        └──────────── refresh on schedule (longlisted+) ◀───────────────────┘
   founder-lens runs at SHORTLIST (founder fundamentals gap list becomes a memo section)
   startup-competitors runs before PURSUE (battle cards + feature matrix + pricing)
```

## Statuses

`sourced → longlisted → shortlisted → (pursued)` with `passed` reachable
from any state. Transitions append to `status_history`; they never erase it.

## Scoring (Scout-style, transparent)

| Component | Weight | What it measures |
|---|---:|---|
| Fit | 50 | how squarely the *product* matches the stated thesis (deliberately dominant — an excellent off-thesis company cannot outrank an on-thesis one) |
| Quality | 35 | stage-calibrated readiness scorecard (team, product, traction evidence) |
| Signal | 15 | momentum: GitHub velocity, launch traction, hiring, recent raise |

Multipliers: evidence-grounding, classifier confidence, stage match. Every
score names the thesis version it was scored against; changing the thesis
marks old scores stale rather than reinterpreting them.

## Early-stage IC memo (12 sections)

1. TL;DR + **VERDICT: PURSUE / TRACK / PASS**
2. Why now
3. Team
4. Product & differentiation
5. Technology & architecture
6. Traction & metrics (N/A used explicitly pre-product)
7. Competitive landscape
8. Market sizing
9. Strategic capital & acquisition dynamics
10. Deal terms & ownership
11. Risks — incl. founder-lens gaps
12. Recommendation, tripwires, first-call questions

From Series A with complete financials, route to the `ic-memo` user skill
instead (3-statement, sources & uses, QoE). When a data room exists, use
`private-equity-investment-dd`.

## Evidence contract (applies at every stage)

- CONFIRMED / ESTIMATED / NOT FOUND on every fact, with URL + date.
- Conflicting figures are both retained under `signals.conflicts`.
- "No GitHub / no Form D / no press" is reported as signal.
- No investment recommendations are made; outputs are research drafts for
  human decision.
