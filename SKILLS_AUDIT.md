# Skills audit — vendor assets vs. local user-skills

Audit date: 2026-09-28. Every external asset was fetched and read before any
file was written.

## External assets — disposition

| Asset | License | What it really is | Disposition |
|---|---|---|---|
| anthropics/financial-services | Apache-2.0 | Plugin marketplace; PE vertical has 10 skills; the rest is PE/IB/ER modelling + paid MCP connectors | Re-authored 4 relevant methods into `vendor/pe-sourcing-baseline` |
| yoitsyoung/vc-analyst-skill | not stated upstream | Multi-agent DD orchestration (7 research tracks), strong zero-hallucination discipline | Method re-authored into `vendor/vc-analyst`; unavailable MCPs removed; security note in NOTICE |
| shawnpang/startup-founder-skills | MIT | 48 founder-facing skills sharing one context skill | VC-diagnostic subset (6) re-authored into `vendor/founder-lens` |
| ferdinandobons/startup-skill | MIT | 4 skills (design/competitors/positioning/pitch) | 3-wave CI method + pre-flight into `vendor/startup-competitors` |
| alantgoff/Scout | open-source | **Full Python/Streamlit app + CLI**, not a skill | Not installed; architecture ideas (identity model, 35/50/15 scoring, Form D, yc-oss mirror, evidence validator) adopted |

## Local user-skills — coexistence rules

| Local skill | Kept as | Boundary vs new kit |
|---|---|---|
| `private-equity-investment-dd` | DD main skill once a data room exists | Kit covers pre-data-room early stage only |
| `ic-memo` / `ic-memo-drafter` | Memo main skill from Series A / full financials | Kit's 12-section memo is pre-seed/seed; triggers are mutually exclusive by stage |
| `competitor-analysis` | 15-minute quick CI | `vendor/startup-competitors` is the cited, multi-wave deep version |
| `market-map-builder` | unique, retained | Deep CI feeds the map; no competing skill installed |
| `thesis-red-team` | mandatory pre-PURSUE gate | Runs on the kit's memo output |
| `market-sizing`, `unit-economics` | retained | Anthropic equivalents deliberately not duplicated |
| `expert-call-synthesis`, `customer-research` | DD inputs | Called by vc-analyst reference track |

## Trigger hygiene

- Memo skills state their stage trigger explicitly to avoid collisions.
- `competitor-analysis` (quick) vs `startup-competitors` (deep) name each
  other in their descriptions.
- Vendor skills live under `skills/vendor/` with `x-audit` frontmatter.

## Security checklist applied

- Read every upstream SKILL.md / NOTICE before adapting.
- No install hooks, no credential reads, no curl|sh, no auto-egress.
- Scripts use urllib with identifying User-Agents; single-threaded + delays.
- Untracked secrets: `.env` is gitignored; paid keys read from environment.
