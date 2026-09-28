# Example: PH monthly snapshot classification (2026-09)

Real run against hunted.space, top 8 of the September 2026 monthly ranking.

| # | Product | Domain | Label | Why |
|---|---------|--------|-------|-----|
| 1 | Ami AI | aisdr.com | `indie_startup` | standalone domain, no markers |
| 2 | tiun. | tiun.io | `needs_human_review` | PH slug `tiun-2` (re-listing?) but no version marker in name |
| 3 | CREEM 2.0 | creem.io | `v2_iteration` | "2.0" launch of existing brand |
| 4 | Mastra Factory | mastra.ai | `indie_startup` | standalone domain |
| 5 | Switch | flintai.dev | `needs_human_review` | slug `switch-11` — brand/domain mismatch worth a human look |
| 6 | Clueso MCP | clueso.io | `indie_startup` | standalone domain |
| 7 | Voiskey | voiskey.ai | `indie_startup` | standalone domain |
| 8 | Kilo Code for JetBrains | kilo.ai | `indie_startup` | standalone domain; distribution via JetBrains marketplace |

Note the two deliberately conservative escalations: numeric PH slugs often
mean a re-launch or a name collision, and the classifier refuses to guess.
This is the expected output shape — the point of the skill is to keep those
out of the silent "indie" bucket until a person confirms.
