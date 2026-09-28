# Data source grade — Product Hunt via hunted.space

## Why a mirror at all

| Route | Status | Consequence |
|---|---|---|
| `producthunt.com/leaderboard/*` | Aggressive **Cloudflare bot protection**; JS-rendered | Not used by automated scripts. Agent browser/manual check only. |
| Official Product Hunt GraphQL API | Requires OAuth application + token | Optional adapter; not wired in v1 (no key). |
| **hunted.space** mirror | Public Next.js site; embeds the full structured `posts` array (id, slug, tagline, votesCount, commentsCount, rank, redirect URL) in its RSC payload | **Primary free source in v1.** |

## Grade: B− (usable, with caveats)

- **Second-hand.** hunted.space is not operated by Product Hunt. Numbers are
  whatever the mirror last synced (`syncedAt` field is kept on every record).
- **Rank ≠ raw votes.** The page says ranking follows PH's official order with
  upvote tie-breakers; a higher rank can show *fewer* votes than a lower rank
  (visible in the sample snapshot). Treat rank as primary, votes as signal.
- **Update lag.** Monthly pages say they reflect the month; a run on day 1 vs
  day 28 sees different completeness. Always record `fetched_at`; compare
  week over week, never treat one snapshot as final.
- **Redirect domains.** The real company site is behind a
  `producthunt.com/r/<token>` 301; resolution adds ~1 s/product and can fail.
  Failures stay `NOT RESOLVED`, they are never guessed.

## Health check (built into the workflow)

If a snapshot parses zero posts, or resolved-domain coverage drops below 60%,
flag the digest header `source_health: degraded` and fall back to:

1. re-run once (mirror redeploys can return a partial page);
2. manual review of producthunt.com leaderboard URLs listed in the JSON;
3. (future) official PH GraphQL adapter — add token to `.env` and implement
   the same `posts[]` shape so nothing downstream changes.

## What is explicitly NOT claimed

- We do not assert vote accuracy against PH's database.
- We do not use the mirror to infer revenue, users or growth.
- We do not store reviewer identity or scrape comments.
