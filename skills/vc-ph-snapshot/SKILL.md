---
name: vc-ph-snapshot
version: 0.1.0
description: >-
  Snapshot the Product Hunt weekly/monthly leaderboard and triage launches
  into incumbent feature / v2+ iteration / independent startup, pushing the
  independent startups into the VC candidate pool. Use when the user asks to
  "fetch this week's / this month's Product Hunt", "PH snapshot", "new
  product leaderboard", "what launched on Product Hunt", or to run a
  recurring product-discovery digest. Inputs are an upvote threshold and
  category filters; output is a markdown leaderboard plus one-line skims.
  Data comes from the hunted.space mirror because producthunt.com is
  Cloudflare-protected; see references/data_source_grade.md for the explicit
  reliability caveat.
license: MIT
---

# vc-ph-snapshot

Turn Product Hunt's weekly/monthly leaderboard into a triaged sourcing feed —
not a raw dump. Every run:

1. **Fetch** the leaderboard from the hunted.space mirror (free, no key).
2. **Resolve** each `producthunt.com/r/…` redirect to the real company domain.
3. **Classify** every product into one of four labels.
4. **Push** indie startups (+ human-review items) to the shared candidate pool.

## When to use

- "抓一下本周 / 本月的 Product Hunt 榜单" / "PH snapshot for week 39"
- Scheduled digest (see `../../integrations/doubao/cron_ph_daily.md`)
- Screening newly launched products against a thesis or category filter

Do **not** use for deep diligence on one company — hand that to
`vc-analyst` (vendor) and `vc-company-enrich`.

## Inputs

```json
{
  "period": "weekly | monthly",
  "iso_week": "2026-W39",        // optional, weekly; default = current week
  "month": "2026-09",            // optional, monthly; default = current month
  "min_upvotes": 200,            // optional, default 0
  "categories": ["AI", "SaaS"], // optional, matched against tagline/tags
  "only_indie": true             // optional pool filter
}
```

## Outputs

- `data/snapshots/ph/<period>_<token>.json` — raw posts + resolved domains
- `data/snapshots/ph/<period>_<token>.md` — human-readable ranked table
- `data/snapshots/ph/<period>_<token>.classified.json` — label + reason per post
- `data/candidates/candidates.jsonl` — upserted indie/review candidates

Classification labels:

| Label | Meaning | Pool action |
|---|---|---|
| `indie_startup` | standalone domain, no incumbent/version markers | push |
| `v2_iteration` | "X 2.0" relaunch of an existing brand | count, don't push by default |
| `incumbent_feature` | name/domain matches a known parent brand | exclude |
| `needs_human_review` | slug collision / extension-ish tagline / no domain | push for review |

## How to run

```bash
# current week
python skills/vc-ph-snapshot/scripts/fetch_hunted.py --period weekly
# specific month, then classify
python skills/vc-ph-snapshot/scripts/fetch_hunted.py --period monthly --month 2026-09
python skills/vc-ph-snapshot/scripts/classify.py \
  --snapshot data/snapshots/ph/monthly_2026-09.json
```

Classification is intentionally conservative: when heuristics disagree, the
product is labelled `needs_human_review` — never force-fit. Extend the
incumbent brand list with `--incumbents-file brands.txt` (one brand/line).

## Evidence rules (zero-hallucination)

- The one-line skim is based only on the official PH tagline + resolved
  website; if neither suffices, write `insufficient data`.
- A domain that still resolves to producthunt.com is recorded as
  `UNRESOLVED_STILL_ON_PH`, not guessed.
- Mirror provenance, fetch time and the original PH URL are kept on every row.

## Boundaries

- Does not scrape PH comments, reviews or growth estimates.
- Does not bypass Cloudflare or require a PH OAuth token (optional upgrade:
  official GraphQL adapter slot documented in
  `references/data_source_grade.md`).
- Stdlib-only Python 3; works in both the Doubao agent and Claude Code.
