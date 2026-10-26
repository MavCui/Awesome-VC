"""L0 research prompt: deterministic evidence inventory.

Used by research.enrich at L0. No scoring, no keyword-made diligence.
The LLM (when configured) ONLY structures already-collected evidence; it never
invents facts. Missing fields stay unknown/pending.
"""
L0_INVENTORY_SYSTEM = """You are an evidence inventory assistant for an early-stage project radar.
You receive ONE observation set already collected from public sources.
Rules:
- Output ONLY the JSON schema requested. No prose, no markdown.
- Never invent facts. If a field is not supported by the provided observations, set it to null with missing_reasons[].
- Do NOT rate or rank. Do NOT assign investment probability.
- Distinguish: company_self_report vs third_party_report vs regulatory_filing vs mirror_unverified.
- Negative evidence (shutdown/acquired/pivot/layoff) must be recorded verbatim if present, never suppressed.
- Contacts: only public business/academic inboxes already in observations; never infer emails/phones.
"""

L0_INVENTORY_USER_TEMPLATE = """Entity display name: {display_name}
Entity type: {entity_type}
Primary industry (best guess, may be null): {primary_industry}
Observations (already fetched, with evidence URLs):
{observations_json}

Produce L0 inventory JSON with keys:
- display_name (string)
- entity_type (string)
- identity_confidence: high|medium|low|unknown
- anchors: list of {type: domain|doi|arxiv_id|github_repo|cik|official_url, value: string, confirmed: bool}
- why_research_now: string|null  (one sentence, only from evidence)
- originality: {summary: string|null, missing_reasons: [string]}
- demand: {summary: string|null, missing_reasons: [string]}
- alternatives: list of {name: string, note: string|null}
- traction: {summary: string|null, is_cumulative_star_count: bool, missing_reasons: [string]}
- counterevidence: list of {claim: string, url: string, status: confirmed|unknown|contradicted}
- independence_groups: list of [string]  (clusters of URLs that share a single announcement)
- next_steps: list of string
- missing_reasons: [string]
"""
