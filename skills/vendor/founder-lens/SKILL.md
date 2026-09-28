---
name: founder-lens
version: 0.1.0
description: >-
  View a candidate THROUGH THE FOUNDER'S EYES (adapted, VC-side selection
  from shawnpang/startup-founder-skills, MIT): use a startup team's own
  playbooks — competitive analysis, review mining, launch digest, competitor
  monitoring, pitch narrative, accelerator-application logic — as a
  diagnostic to spot teams that have not answered their own basic questions
  on GTM, positioning, distribution and hiring. Use at shortlist stage as a
  mandatory section of the memo, and when asked "would a good founder have
  shipped this yet / answered this already".
license: MIT (adapted subset)
x-audit:
  audited_on: "2026-09-28"
  provenance: "https://github.com/shawnpang/startup-founder-skills"
  upstream_license: "MIT"
  network_access: none
  data_egress: none
  adaptation: "VC-side re-authored subset (6 of 48 skills); full MIT text in LICENSE"
---

# founder-lens — judge the team by the questions they have answered

A strong team's public surface reveals which founder fundamentals they have
already solved. Run these six lenses against any shortlisted company. Each
lens produces: what a competent team should show / what the candidate shows
/ gap severity (none / minor / red flag).

## 1. Competitive clarity (from competitive-analysis)

Can the founders name 5 real direct competitors with a crisp differentiated
view? Red flags: only "we have no competitors", only Gartner-tier logos as
"competitors", or positioning identical to three other PH launches.

## 2. Voice-of-customer evidence (from review-mining)

Search G2/Capterra/Trustpilot/app-store reviews and forums of adjacent
products. A team worth backing quotes *user language* about the pain; a weak
one describes pain in investor vocabulary. No evidence the founders have
read their users' words = red flag.

## 3. Launch discipline (from daily-product-digest + launch-strategy)

Did launch show a distribution plan (community seeding, press, PH timing) or
just "we shipped"? Check launch post quality, comment engagement and whether
founders respond to criticism in public.

## 4. Competitor monitoring maturity (from competitor-monitoring)

Does the team visibly track pricing/feature/hiring moves in their space
(changelog, comparison pages kept current)? Absent at early stage is normal;
absent at growth stage is a warning.

## 5. Pitch narrative (from pitch-deck)

Read their deck/site with the founder pitch rubric: problem → insight only
they have → proof → ask. If the narrative is feature-list-driven with no
distinct point of view, that predicts weak fundraising AND weak selling.

## 6. Accelerator-readiness (from accelerator-application)

Apply the YC application's implicit questions: how big, why now, why you,
what is the fastest evidence path this week. Teams that cannot answer these
crisply have not found the core loop yet — valuable diligence signal, not
coaching homework for the investor.

## How it fits the funnel

Applied once per shortlisted company, immediately before the memo's
recommendation. Output feeds the "Team / founder fundamentals" section and
is an input to `thesis-red-team` (an unanswered basic question is often the
falsifiable assumption).

> Attribution: condensed and re-authored for the investor side from
> shawnpang/startup-founder-skills (MIT). The full project ships 48
> founder-facing skills; only the six with diagnostic value to an investor
> are adapted here. See LICENSE + NOTICE.
