"""Research enrichment: L0 deterministic inventory, L1 light DD (LLM-optional), L2 handoff.

Ownership: B.

Contract:
- enrich(observations, config, budget) -> {results, handoffs, errors}
- L0 is DETERMINISTIC: groups observations by entity, collects anchors/evidence/
  independence groups. No model judgement from keywords.
- L1 uses the configured LLM (if any) with commercial vs academic rubric SEPARATE.
  If LLM is not configured, L1 stays null and a handoff is emitted.
- L2 is always manual_handoff (requires explicit human approval + budget release).
- Missing != negative. Unknown stays unknown.
- Negative evidence (shutdown/acquired/pivot/layoff) preserved verbatim if present.
- Contacts: only already-public entries; never inferred. Recursive redaction via
  A's security.public_record before export.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Optional

from . import company, providers as _providers

try:  # pragma: no cover
    from .security import public_record  # type: ignore
except ImportError:  # pragma: no cover
    def public_record(rec):  # type: ignore
        return rec  # no-op fallback for B-only tests

try:  # pragma: no cover
    from .budget import PriceNotConfigured, BudgetExceeded, BudgetSoftHold  # type: ignore
except ImportError:  # pragma: no cover
    class PriceNotConfigured(Exception): pass
    class BudgetExceeded(Exception): pass
    class BudgetSoftHold(Exception): pass


_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

_ACADEMIC_TYPES = {"paper", "dataset"}
_COMMERCIAL_TYPES = {"company"}
# software and project are AMBIGUOUS by default: a software repo may be a
# commercial product or a research artifact; a project may be non-commercial.
# We do NOT force a rubric track without evidence.


def _load_prompt(name: str) -> str:
    return (_PROMPTS_DIR / name).read_text(encoding="utf-8")


def _entity_key(obs: dict) -> str:
    """Stable key for grouping observations that refer to the same entity.

    Priority: explicit identifier (doi, arxiv, github, cik, domain) ->
    source + native_id. We do NOT fuzzy-merge by title (avoid wrong merges).
    """
    ident = obs.get("identifiers") or {}
    if obs.get("entity_id"):
        return obs["entity_id"]
    for k in ("doi", "arxiv", "github", "cik", "domain"):
        v = ident.get(k)
        if v:
            return f"{k}:{v}"
    return f"{obs.get('source')}:{obs.get('native_id')}"


def _detect_track(obs_group: list) -> str:
    """Pick commercial vs academic vs ambiguous.

    Rules:
    - paper / dataset -> academic (default, by entity type)
    - company        -> commercial (default, by entity type)
    - software / project -> 'ambiguous' by default. We do NOT infer commercial
      or non-commercial from license type, homepage, or other proxies.
      Only explicit payload.noncommercial=true / payload.commercial=true flips.
    """
    types = {o.get("entity_type") for o in obs_group}
    if "paper" in types or "dataset" in types:
        return "academic"
    if "company" in types:
        return "commercial"
    has_academic = any((o.get("payload") or {}).get("noncommercial") is True for o in obs_group)
    has_commercial = any((o.get("payload") or {}).get("commercial") is True for o in obs_group)
    if has_academic and not has_commercial:
        return "academic"
    if has_commercial and not has_academic:
        return "commercial"
    return "ambiguous"


def _l0_inventory(obs_group: list) -> dict:
    """Deterministic L0 inventory from a group of observations on one entity."""
    anchors = []
    urls = set()
    groups: dict = {}
    for o in obs_group:
        ident = o.get("identifiers") or {}
        for k, v in ident.items():
            anchors.append({"type": k, "value": v, "confirmed": True})
        url = o.get("url")
        if url:
            urls.add(url)
        ev = o.get("evidence") or []
        for e in ev:
            if e.get("url") and e.get("status") == "confirmed":
                urls.add(e["url"])
            ig = e.get("independence_group", "unknown")
            groups.setdefault(ig, set()).add(e.get("url"))
    independence = [[u for u in urls] for urls in groups.values()]
    # Counter-evidence: only surface what's literally in the observations.
    counter = []
    for o in obs_group:
        payload = o.get("payload") or {}
        title = (o.get("title") or "").lower()
        text = (payload.get("summary") or "").lower()
        for kw in ("shutdown", "acquired", "pivot", "layoff", "retract"):
            if kw in title or kw in text:
                counter.append({"claim": f"keyword '{kw}' present in source text",
                                "url": o.get("url"), "status": "unknown"})
                break
    return {
        "anchors": anchors,
        "evidence_urls": sorted(urls),
        "independence_groups": independence,
        "evidence_count": len(obs_group),
        "identity_confidence": "low",  # never auto-upgraded without human/regulatory confirmation
        "why_research_now": None,      # no keyword-made diligence
        "counterevidence": counter,
        "missing_reasons": [
            "why_research_now not auto-inferred from keywords",
            "identity_confidence defaults to low pending human/regulatory confirmation",
        ],
    }


_L1_SCHEMA = None
def _load_l1_schema():
    global _L1_SCHEMA
    if _L1_SCHEMA is None:
        import json as _json
        path = Path(__file__).parent / "registry" / "l1_schema.json"
        with open(path, "r", encoding="utf-8") as f:
            _L1_SCHEMA = _json.load(f)
    return _L1_SCHEMA


_FINANCING_RE = re.compile(
    r"\$\s*\d+(?:\.\d+)?\s*(?:million|billion|[mM](?=\b|illio)|[bB](?=\b|illio)|[kK])",
    re.IGNORECASE,
)


_COMMERCIAL_SECTIONS = ("originality", "demand", "alternatives", "validation",
                        "traction", "business_model", "license_compliance",
                        "partnership_truth")
_ACADEMIC_SECTIONS = ("originality", "demand", "alternatives", "validation",
                      "traction", "research_stage", "method_reproducibility",
                      "independent_reproduction", "project_continuity",
                      "open_license")


def _l1_schema_validate(l1: dict, track: str, l0: dict) -> list:
    """Strict runtime schema validation. Returns list of errors (empty = OK).

    - Per-track required sections (commercial vs academic differ).
    - Every section must be an assessment object: {summary, status, evidence}.
    - status=="confirmed" requires non-empty evidence list AND every evidence
      URL must be in L0 evidence_urls. L0 URL membership is necessary but NOT
      sufficient for semantic verification; confirmed claims are still flagged
      tentative pending human verification (see enrich post-processing).
    - rubric_track locked to caller track.
    - Numeric financing regex no longer needed: structured evidence check covers it.
    """
    errors = []

    # 1. rubric_track fixed.
    if l1.get("rubric_track") != track:
        errors.append(
            f"rubric_track must be '{track}', got '{l1.get('rubric_track')}' "
            "(model cannot override caller track)")

    # 2. Universal required fields.
    for k in ("counterevidence", "next_steps", "missing_reasons", "evidence"):
        if k not in l1:
            errors.append(f"missing required field: {k}")
        elif not isinstance(l1[k], list):
            errors.append(f"{k} must be an array")

    # 3. Per-track sections.
    sections = _COMMERCIAL_SECTIONS if track == "commercial" else _ACADEMIC_SECTIONS
    l0_urls = set(l0.get("evidence_urls") or [])
    for sec in sections:
        if sec not in l1:
            errors.append(f"missing required {track} rubric section: {sec}")
            continue
        node = l1[sec]
        if not isinstance(node, dict):
            errors.append(f"{sec} must be an assessment object")
            continue
        for req in ("summary", "status", "evidence"):
            if req not in node:
                errors.append(f"{sec} missing field: {req}")
        status = node.get("status")
        ev = node.get("evidence") or []
        if not isinstance(ev, list) or any(not isinstance(e, dict) or not isinstance(e.get("url"), str) for e in ev):
            errors.append(f"{sec}: evidence must be a list of URL objects")
            continue
        if status == "confirmed":
            if not ev:
                errors.append(
                    f"{sec} status=confirmed but evidence list is empty "
                    "(no source cited — downgrade to unverified_model_analysis)")
            else:
                for e in ev:
                    if isinstance(e, dict):
                        u = e.get("url")
                        if not u:
                            errors.append(f"{sec} confirmed evidence entry missing url")
                        elif u not in l0_urls:
                            errors.append(
                                f"{sec} confirmed cites url not in L0 evidence: {u}")

    if track == "commercial":
        dimensions = l1.get("company_dimensions")
        if not isinstance(dimensions, dict) or set(dimensions) != set(company.DIMENSIONS):
            errors.append("company_dimensions must contain exactly the five company dimensions")
        else:
            for key, node in dimensions.items():
                if not isinstance(node, dict) or not {"summary", "status", "evidence"} <= set(node):
                    errors.append(f"{key}: expected summary/status/evidence")
                    continue
                status = node["status"]
                evidence = node["evidence"]
                missing = node.get("missing_reasons", [])
                if (not isinstance(evidence, list) or not isinstance(missing, list)
                    or any(not isinstance(r, str) or not r.strip() for r in missing)):
                    errors.append(f"{key}: invalid evidence or missing_reasons")
                    continue
                if status == "unknown":
                    if not missing or node["summary"] is not None or evidence:
                        errors.append(f"{key}: unknown requires a null summary, no evidence and a missing reason")
                elif status == "confirmed":
                    if not evidence or any(not isinstance(e, dict) or not isinstance(e.get("url"), str)
                                           or e["url"] not in l0_urls for e in evidence):
                        errors.append(f"{key}: conclusion requires exact L0 evidence URLs")
                    if key in company.EXECUTION_SIGNALS:
                        signal = node.get("signal_kind")
                        if (node["summary"] is not None or not isinstance(signal, str)
                            or signal not in company.EXECUTION_SIGNALS[key]):
                            errors.append(f"{key}: requires an approved execution signal and no personal narrative")
                    elif not isinstance(node["summary"], str) or not node["summary"].strip():
                        errors.append(f"{key}: evidence-based summary required")
                else:
                    errors.append(f"{key}: must be confirmed or unknown")

    # 4. counterevidence: confirmed requires URL in L0.
    for ce in l1["counterevidence"] if isinstance(l1.get("counterevidence"), list) else []:
        if isinstance(ce, dict) and ce.get("status") == "confirmed":
            u = ce.get("url")
            if not u:
                errors.append("confirmed counterevidence without source url")
            elif not isinstance(u, str) or u not in l0_urls:
                errors.append("confirmed counterevidence cites a URL not in L0")

    # 5. evidence entries must be L0.
    for ev in l1["evidence"] if isinstance(l1.get("evidence"), list) else []:
        u = ev.get("url") if isinstance(ev, dict) else None
        if not isinstance(u, str) or u not in l0_urls:
            errors.append("evidence URL missing or not in L0 inventory")

    return errors


def _l1_call(obs_group: list, track: str, config: dict, budget) -> tuple:
    """Call LLM for L1, with bounded web search when configured.

    Returns (l1_dict|None, handoff|None, error|None).
    Search snippets are passed to the model as UNVERIFIED LEADS, not facts.
    """
    l0 = _l0_inventory(obs_group)
    system_file = "l1_commercial.md" if track == "commercial" else "l1_academic.md"
    sys_prompt = _load_prompt(system_file)
    user_prompt = _load_prompt("l0_inventory.md")
    display = obs_group[0].get("entity_name") or obs_group[0].get("title", "")

    # --- Bounded web search for independent evidence / counterevidence -----
    research_cfg = config.get("research", {}) or {}
    max_queries = int(research_cfg.get("max_search_queries_per_entity", 2))
    snippets = []
    search_handoff = None
    search_err = None
    sw = _providers.search_status(config)
    if not sw["configured"]:
        search_handoff = {"provider": "search", "reason": sw["reason"], "handoff": sw["handoff"]}
    else:
        queries = _build_search_queries(display, obs_group, max_queries)
        for q in queries:
            try:
                res = _providers.web_search(q, config, budget, stage="L1", num=3)
                for item in (res.get("organic") or [])[:3]:
                    snippets.append({
                        "query": q,
                        "title": item.get("title"),
                        "url": item.get("link"),
                        "snippet": (item.get("snippet") or "")[:400],
                        "verified": False,  # snippet is a lead, not a fetched fact
                    })
            except _providers.ProviderNotConfigured as e:
                search_handoff = {"provider": e.provider, "reason": e.reason, "handoff": e.handoff}
                break
            except (PriceNotConfigured, BudgetExceeded, BudgetSoftHold) as e:
                search_err = {"source": "search", "reason": "budget_exceeded", "message": str(e)}
                break
            except Exception as e:
                search_err = {"source": "search", "reason": "network_error", "message": str(e)[:200]}
                break

    payload = {
        "display_name": display,
        "entity_type": obs_group[0].get("entity_type"),
        "primary_industry": obs_group[0].get("primary_industry"),
        "business_stage": obs_group[0].get("business_stage"),
        "observations": [
            {"source": o.get("source"), "title": o.get("title"),
             "url": o.get("url"), "source_published": o.get("source_published"),
             "source_updated": o.get("source_updated"),
             "payload_summary": (o.get("payload") or {}).get("summary"),
             "source_evidence": o.get("evidence") or []}
            for o in obs_group
        ],
        "search_leads": snippets,
        "note_to_model": "search_leads are UNVERIFIED snippets from a web SERP; "
                         "treat as leads to be fetched/verified, not facts. "
                         "Do not cite a snippet as confirmed without its own evidence URL.",
    }
    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": (user_prompt + "\n\n" if track != "commercial" else "")
                                    + json.dumps(public_record(payload), ensure_ascii=False)},
    ]
    try:
        cap = int(research_cfg.get("max_output_tokens", 2200 if track == "commercial" else 1200))
        out = _providers.chat(messages, config, budget, stage="L1", max_output_tokens=cap)
    except _providers.ProviderNotConfigured as e:
        return None, {"provider": e.provider, "reason": e.reason, "handoff": e.handoff}, search_err
    except (PriceNotConfigured, BudgetExceeded, BudgetSoftHold) as e:
        return None, search_handoff, {"source": "llm", "reason": "budget_exceeded", "message": str(e)}
    except Exception as e:
        return None, search_handoff, {"source": "llm", "reason": "network_error", "message": str(e)[:300]}

    content = out.get("content", "")
    parsed = None
    parse_err = None
    try:
        s = content.strip() if isinstance(content, str) else ""
        if s.startswith("```"):
            s = s.split("```", 2)[1] if s.count("```") >= 2 else s.strip("`")
            if s.startswith("json"):
                s = s[4:]
        parsed = json.loads(s)
    except (TypeError, ValueError) as e:
        parse_err = f"llm did not return JSON: {e}"
    if parse_err or not isinstance(parsed, dict):
        return None, search_handoff, {"source": "llm", "reason": "parse_failed",
                                       "message": parse_err or "LLM response must be a JSON object"}
    l1 = {**parsed,
          "search_leads_used": len(snippets),
          "usage_unknown": out.get("usage_unknown", False),
          "tentative": True,
          "human_verification_required": True,
          "note": "L1 conclusions are model-assisted and tentative; full semantic "
                  "verification requires external human review. L0 URL membership "
                  "is necessary but not sufficient proof."}
    # Runtime schema validation: reject fake DD.
    val_errors = _l1_schema_validate(l1, track, l0)
    if val_errors:
        l1["schema_validation"] = {"status": "failed", "errors": val_errors}
        return None, search_handoff, {"source": "llm", "reason": "validation_failed",
                                       "message": "; ".join(val_errors)}
    l1["schema_validation"] = {"status": "ok", "errors": []}
    return l1, search_handoff, search_err


def _build_search_queries(display_name: str, obs_group: list, cap: int) -> list:
    """Build bounded discovery + counterevidence queries. No fabricated claims."""
    name = (display_name or "").strip()
    if not name:
        return []
    queries = [f'"{name}" funding OR launch OR announcement']
    if cap >= 2:
        queries.append(f'"{name}" shutdown OR acquired OR pivot OR layoff')
    return queries[:cap]


def enrich(observations: list, config: dict, budget) -> dict:
    """Enrich observations. Returns {results, handoffs, errors}."""
    groups: dict = {}
    for o in observations:
        key = _entity_key(o)
        groups.setdefault(key, []).append(o)

    results = []
    handoffs = []
    errors = []

    llm_st = _providers.llm_status(config)
    if not llm_st["configured"]:
        handoffs.append({"provider": "llm", "reason": llm_st["reason"],
                         "handoff": llm_st["handoff"]})

    research_cfg = config.get("research", {}) or {}
    track_overrides = research_cfg.get("track_overrides", {}) or {}

    for key, obs_group in groups.items():
        l0 = _l0_inventory(obs_group)
        track = track_overrides.get(key) or _detect_track(obs_group)
        l1 = None
        name = obs_group[0].get("entity_name") or obs_group[0].get("title")
        provider_state = "not_configured" if not llm_st["configured"] else "provider_error"
        if llm_st["configured"] and config.get("mode") == "offline":
            provider_state = "offline"
        if track == "ambiguous":
            # Do NOT force a rubric; ask a human to pick commercial vs academic.
            handoffs.append({
                "provider": "track_selection",
                "reason": "ambiguous_track",
                "handoff": {
                    "entity_key": key,
                    "display_name": obs_group[0].get("title"),
                    "action": "entity is software/project with no explicit commercial/academic signal; "
                               "set research.track_overrides." + key + "='commercial' or 'academic' to run L1.",
                },
            })
        elif llm_st["configured"] and config.get("mode") != "offline":
            l1, h, err = _l1_call(obs_group, track, config, budget)
            if h:
                handoffs.append(h)
            if err:
                errors.append({**err, "entity_id": key})
        if l1 is not None:
            provider_state = "complete"
        result = {
            "entity_key": key,
            "display_name": name,
            "entity_type": obs_group[0].get("entity_type"),
            "stage": "L0" if l1 is None else "L1",
            "track": track,
            "l0": l0,
            "l1": l1,
            "l2": {"status": "manual_handoff",
                   "reason": "L2 deep DD requires explicit human approval and budget release; not auto-run"},
            "next_steps": l0.get("missing_reasons", []),
            "contact_public": [],  # never inferred; public_record redacts before export
        }
        if track == "commercial" or result["entity_type"] == "company":
            profile = company.build_profile(obs_group, l1 if track == "commercial" else None,
                                            provider_state if track == "commercial" else "insufficient_evidence",
                                            focus_event=obs_group[0].get("_focus_event"))
            result["company_profile"] = profile
            if gap := profile["priority_gap_dimension"]:
                handoffs.append({"provider": "company_review", "reason": "evidence_gaps",
                                 "entity_id": key, "title": name,
                                 "note": "优先核实：" + profile["dimensions"][gap]["verify"]})
        results.append(public_record(result))

    return {"results": results, "handoffs": handoffs, "errors": errors}
