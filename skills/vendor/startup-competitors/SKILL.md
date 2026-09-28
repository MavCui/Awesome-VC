---
name: startup-competitors
version: 0.1.0
description: >-
  Deep competitive intelligence package (adapted, VC-side selection from
  ferdinandobons/startup-skill, MIT): a three-wave research method producing
  per-competitor battle cards, a feature matrix and a pricing landscape for
  5-8 competitors from reviews, forums and the open web; plus a pre-flight
  validation checklist used to judge whether a founding team's own
  assumptions survive basic scrutiny. Use for deep competitor work beyond
  the quick local competitor-analysis skill, and for market-map support.
  Trigger: "battle cards", "deep competitive analysis of X", "feature
  matrix", "pricing landscape", "validate whether this should exist".
license: MIT (adapted subset)
x-audit:
  audited_on: "2026-09-28"
  provenance: "https://github.com/ferdinandobons/startup-skill"
  upstream_license: "MIT"
  network_access: "via host agent web tools"
  data_egress: none
  adaptation: "VC-side re-authored subset (startup-competitors method + startup-design pre-flight); MIT text in LICENSE"
---

# startup-competitors — deep CI + founder pre-flight

Boundary with the local quick skill: `competitor-analysis` (user skills)
answers "who and so-what" in ~15 minutes; this package is the multi-wave,
evidence-cited version used before an investment recommendation.

## Three-wave research method

1. **Wave 1 — landscape** (web): identify 5-8 direct competitors + 2-3
   emergent/indirect. Company site, pricing page, docs, changelog, recent
   funding news. Every claim URL-cited.
2. **Wave 2 — user reality** (reviews/forums): G2, Capterra, Trustpilot,
   Reddit/HN/Indie Hackers, app-store reviews. Extract verbatim pain
   language, switching triggers, top complaints by frequency.
3. **Wave 3 — synthesis**: battle cards, feature matrix, pricing landscape,
   and the strategic answer — where is the target genuinely different, and
   which competitor is the actual threat (often not the category leader).

## Battle card (one per competitor)

```
Name / domain / stage & last round (source)
Core promise (their words, quoted)
Target buyer + typical price
3 strengths (with evidence)
3 weaknesses / complaints (with review source)
Distribution channel observed
Our target's defensible angle vs them
Kill-question a customer would ask
```

## Feature matrix

Rows = capabilities the buyer actually compares on (not vendor feature
names). Columns = target + 5-8 competitors. Cells = ✅ / ⚠️ partial / ❌ /
N/A, each with a source link or N/A; no guessed cells.

## Pricing landscape

Published tiers, seat/usage model, free-tier limits, contract signals;
private pricing is ESTIMATED with derivation, never quoted as fact.

## Pre-flight checklist (from startup-design, investor use)

Before declaring a market attractive, the target team should have answers:
named pain + who has it urgently today, fastest demand test this week,
dependencies/regulatory gates, why this team now, cheapest kill-criterion.
Missing answers are reported as founder-readiness gaps (see `founder-lens`).

> Attribution: adapted from ferdinandobons/startup-skill (MIT) — the
> startup-competitors method and the startup-design pre-flight gate.
> Positioning/pitch skills from the same project are not included.
> See LICENSE + NOTICE.
