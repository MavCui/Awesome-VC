"""Source adapters for radar.

Ownership: B. Public entry point: collect(config, window, cursors, budget).

Design invariants (from frozen contract + design HTML):
- Real source dates are preserved; observed_at is OUR fetch time, never used as source timing.
- Cursors are per-source and advanced only after successful parse.
- Offline mode (config['mode'] != 'live') only runs local/fixture sources.
- Every network call goes through A's security.safe_fetch (GET) / safe_request (POST).
- Budget ledger is consulted (authorize/settle) around every call.
- Errors are {source, reason, message}; reason in
  no_result/unauthorized/permission_denied/rate_limited/parse_failed/timeout/network_error.
- No keyword-made diligence. No invented contacts. PH stays permission_required.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from . import registry as _registry

# --- A-module imports (defensive: fallbacks for B-only offline tests) --------
try:  # pragma: no cover - depends on A landing
    from .security import safe_fetch, safe_request  # type: ignore
except ImportError:  # pragma: no cover
    safe_fetch = None  # type: ignore
    safe_request = None  # type: ignore

try:  # pragma: no cover
    from .budget import PriceNotConfigured, BudgetExceeded, BudgetSoftHold  # type: ignore
except ImportError:  # pragma: no cover
    class PriceNotConfigured(Exception):
        pass

    class BudgetExceeded(Exception):
        pass

    class BudgetSoftHold(Exception):
        pass


_ERROR_REASONS = {
    "no_result", "unauthorized", "permission_denied", "rate_limited",
    "parse_failed", "timeout", "network_error",
}

_ATOM_NS = {"a": "http://www.w3.org/2005/Atom",
            "arxiv": "http://arxiv.org/schemas/atom"}


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _classify_http_status(status: int) -> Optional[str]:
    if status == 429:
        return "rate_limited"
    if status == 401:
        return "unauthorized"
    if status in (403,):
        return "permission_denied"
    if status == 408:
        return "timeout"
    if 500 <= status < 600:
        return "network_error"
    return None


def _is_offline(config: dict) -> bool:
    return config.get("mode", "offline") != "live"


# ---------------------------------------------------------------------------
# Budgeted HTTP helper (uses A's safe_fetch; never urllib directly)
# ---------------------------------------------------------------------------
def _budgeted_get(url: str, config: dict, budget, *, headers: Optional[dict] = None) -> dict:
    """Call safe_fetch around a budgeted GET. Returns {body,status,url,headers}.

    Raises the classified reason as a ValueError subclass so collect() can map.
    """
    sec = config.get("security", {}) or {}
    timeout = int(sec.get("timeout", 20))
    max_bytes = int(sec.get("max_bytes", 2_000_000))
    ua = sec.get("user_agent") or "awesome-vc-radar/0.1"
    h = {"User-Agent": ua, "Accept": "application/json, application/atom+xml;q=0.9, */*;q=0.1"}
    if headers:
        h.update(headers)

    if safe_fetch is None:
        raise RuntimeError("security.safe_fetch not available (A module missing)")

    reservation = None
    try:
        reservation = budget.authorize("discovery", "fetch", {
            "requests": 1, "input_tokens": 0, "output_tokens": 0,
            "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 0.0,
        })
    except (PriceNotConfigured, BudgetExceeded, BudgetSoftHold):
        raise
    resp = safe_fetch(url, headers=h, timeout=timeout, max_bytes=max_bytes)
    try:
        budget.settle(reservation, {
            "requests": 1, "input_tokens": 0, "output_tokens": 0,
            "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 0.0,
        }, status="success")
    except Exception:
        pass
    return resp


# ---------------------------------------------------------------------------
# Observation factory
# ---------------------------------------------------------------------------
def _observation(*, source: str, native_id: str, url: str, title: str,
                 entity_type: str, source_updated: Optional[str],
                 source_published: Optional[str], identifiers: dict,
                 payload: dict, independence_group: str,
                 canonical_url: Optional[str] = None,
                 primary_industry: Optional[str] = None,
                 tags: Optional[list] = None) -> dict:
    title = (title or "").strip()
    if not title:
        raise ValueError("observation title is required")
    retrieved_at = _now_utc_iso()
    return {
        "source": source,
        "native_id": str(native_id),
        "url": url,
        "title": title,
        "entity_type": entity_type,
        "source_updated": source_updated,
        "source_published": source_published,
        "observed_at": retrieved_at,
        "canonical_url": canonical_url,
        "identifiers": identifiers or {},
        "payload": payload or {},
        "evidence": [{
            "url": url,
            "retrieved_at": retrieved_at,
            "claim": f"observed via {source} adapter",
            "status": "confirmed",
            "independence_group": independence_group,
        }],
        "primary_industry": primary_industry,
        "tags": tags or [],
    }


# ---------------------------------------------------------------------------
# Adapter: arxiv
# ---------------------------------------------------------------------------
def _adapter_arxiv(row: dict, cfg: dict, window: dict, cursor: Optional[dict],
                   budget, config: dict) -> tuple:
    max_results = int(cfg.get("max_results", 15))
    categories = cfg.get("categories") or ["cs.AI", "cs.CL", "cs.LG", "cs.CV", "cs.MA"]
    cat_query = "+OR+".join(f"cat:{c}" for c in categories)
    # submittedDate range: [lookback_start, end). arxiv expects YYYYMMDDHHMM.
    def _arxiv_dt(iso: str) -> str:
        return iso[:10].replace("-", "")  # arxiv uses date precision for range
    start_q = _arxiv_dt(window["lookback_start"])
    end_q = _arxiv_dt(window["end"])
    search_query = f"({cat_query})+AND+submittedDate:[{start_q}+TO+{end_q}]"
    url = ("https://export.arxiv.org/api/query?"
           f"search_query={search_query}&sortBy=submittedDate&sortOrder=descending"
           f"&start=0&max_results={max_results}")
    resp = _budgeted_get(url, config, budget)
    status = resp["status"]
    if status >= 400:
        reason = _classify_http_status(status) or "network_error"
        err = RuntimeError(f"arxiv http {status}")
        err.reason = reason
        raise err
    body = resp["body"] if isinstance(resp["body"], bytes) else resp["body"].encode("utf-8")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        err = RuntimeError(f"arxiv parse: {e}")
        err.reason = "parse_failed"
        raise err

    obs: list = []
    last_updated = None
    for entry in root.findall("a:entry", _ATOM_NS):
        eid = (entry.findtext("a:id", default="", namespaces=_ATOM_NS) or "").strip()
        # e.g. http://arxiv.org/abs/2401.12345v2
        native = eid.rsplit("/abs/", 1)[-1] or eid
        title = (entry.findtext("a:title", default="", namespaces=_ATOM_NS) or "").strip()
        title = re.sub(r"\s+", " ", title)
        published = (entry.findtext("a:published", default="", namespaces=_ATOM_NS) or "").strip() or None
        updated = (entry.findtext("a:updated", default="", namespaces=_ATOM_NS) or "").strip() or None
        summary = (entry.findtext("a:summary", default="", namespaces=_ATOM_NS) or "").strip()
        authors = [
            (a.findtext("a:name", default="", namespaces=_ATOM_NS) or "").strip()
            for a in entry.findall("a:author", _ATOM_NS)
        ]
        doi = (entry.findtext("arxiv:doi", default="", namespaces=_ATOM_NS) or "").strip() or None
        primary_cat = (entry.findtext("a:primary_category", default="", namespaces=_ATOM_NS) or "")
        arxiv_id = native.split("v")[0] if native else native
        identifiers = {"arxiv": arxiv_id}
        if doi:
            identifiers["doi"] = doi
        abs_url = f"https://arxiv.org/abs/{arxiv_id}"
        obs.append(_observation(
            source="arxiv", native_id=native, url=abs_url, title=title,
            entity_type="paper", source_updated=updated, source_published=published,
            identifiers=identifiers,
            payload={
                "authors": authors, "summary": summary[:1200],
                "primary_category": primary_cat,
            },
            independence_group="arxiv",
        ))
        if updated and (last_updated is None or updated > last_updated):
            last_updated = updated
    new_cursor = {"last_updated": last_updated, "count": len(obs)}
    return obs, new_cursor, {"sample_n": len(obs)}


class _Reason(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------------------
# Adapter: github_search
# ---------------------------------------------------------------------------
def _adapter_github(row: dict, cfg: dict, window: dict, cursor: Optional[dict],
                    budget, config: dict) -> tuple:
    queries = cfg.get("queries") or ["topic:llm agent", "topic:aigc"]
    max_per_q = int(cfg.get("max_per_query", 10))
    since = window["lookback_start"][:10]
    obs: list = []
    seen: set = set()
    for q in queries:
        q_full = f"{q} created:>{since}"
        params = urllib.parse.urlencode({
            "q": q_full, "sort": "updated", "order": "desc", "per_page": max_per_q,
        })
        url = f"https://api.github.com/search/repositories?{params}"
        resp = _budgeted_get(url, config, budget)
        status = resp["status"]
        if status == 403 and "rate limit" in (resp["body"][:200].decode("utf-8", "ignore") if isinstance(resp["body"], bytes) else ""):
            err = RuntimeError("github rate limited")
            err.reason = "rate_limited"
            raise err
        if status >= 400:
            reason = _classify_http_status(status) or "network_error"
            err = RuntimeError(f"github http {status}")
            err.reason = reason
            raise err
        try:
            data = json.loads(resp["body"])
        except Exception as e:
            err = RuntimeError(f"github parse: {e}")
            err.reason = "parse_failed"
            raise err
        for item in data.get("items", []):
            rid = item.get("id")
            if rid in seen:
                continue
            seen.add(rid)
            full = item.get("full_name") or ""
            obs.append(_observation(
                source="github_search", native_id=str(rid),
                url=item.get("html_url") or f"https://github.com/{full}",
                title=full, entity_type="software",
                source_updated=item.get("pushed_at"),
                source_published=item.get("created_at"),
                identifiers={"github": full},
                payload={
                    "description": item.get("description"),
                    "language": item.get("language"),
                    "topics": item.get("topics", []),
                    "stars_cumulative": item.get("stargazers_count"),
                    "stars_is_cumulative_not_delta": True,
                    "fork": item.get("fork", False),
                    "license": (item.get("license") or {}).get("spdx_id") if item.get("license") else None,
                    "homepage": item.get("homepage"),
                },
                independence_group="github",
                canonical_url=item.get("html_url"),
            ))
    new_cursor = {"last_pushed": None, "count": len(obs)}
    return obs, new_cursor, {"sample_n": len(obs)}


# ---------------------------------------------------------------------------
# Adapter: hackernews
# ---------------------------------------------------------------------------
def _adapter_hackernews(row: dict, cfg: dict, window: dict, cursor: Optional[dict],
                        budget, config: dict) -> tuple:
    query = cfg.get("query") or "Show HN"
    tags = cfg.get("tags") or "show_hn"
    since_unix = int(_dt_unix(window["lookback_start"]))
    params = urllib.parse.urlencode({
        "query": query, "tags": tags,
        "numericFilters": f"created_at_i>{since_unix}",
        "hitsPerPage": int(cfg.get("max_results", 15)),
    })
    url = f"https://hn.algolia.com/api/v1/search_by_date?{params}"
    resp = _budgeted_get(url, config, budget)
    status = resp["status"]
    if status >= 400:
        reason = _classify_http_status(status) or "network_error"
        err = RuntimeError(f"hn http {status}")
        err.reason = reason
        raise err
    try:
        data = json.loads(resp["body"])
    except Exception as e:
        err = RuntimeError(f"hn parse: {e}")
        err.reason = "parse_failed"
        raise err
    obs = []
    for hit in data.get("hits", []):
        oid = str(hit.get("objectID") or "")
        if not oid:
            continue
        title = hit.get("title") or ""
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={oid}"
        created = hit.get("created_at")
        obs.append(_observation(
            source="hackernews", native_id=oid, url=url, title=title,
            entity_type="project", source_updated=created, source_published=created,
            identifiers={"hn": oid},
            payload={
                "points": hit.get("points"),
                "author": hit.get("author"),
                "num_comments": hit.get("num_comments"),
                "points_are_cumulative_not_delta": True,
            },
            independence_group="hackernews",
        ))
    return obs, {"count": len(obs)}, {"sample_n": len(obs)}


def _dt_unix(iso: str) -> float:
    """Parse RFC3339-ish timestamp (Z or offset) to unix epoch seconds."""
    text = str(iso)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


# ---------------------------------------------------------------------------
# Adapter: fixture (offline)
# ---------------------------------------------------------------------------
def _adapter_fixture(row: dict, cfg: dict, window: dict, cursor: Optional[dict],
                     budget, config: dict) -> tuple:
    path = cfg.get("path")
    if not path:
        # default relative to repo root
        path = str(Path(__file__).resolve().parent / "tests" / "fixtures" / "fixture_observations.json")
    p = Path(path)
    if not p.is_absolute():
        p = Path(__file__).resolve().parent.parent.parent / p
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)
    obs = data.get("observations", [])
    # Re-stamp observed_at to now but preserve source_* dates
    out = []
    for o in obs:
        o = dict(o)
        o["observed_at"] = _now_utc_iso()
        out.append(o)
    return out, {"count": len(out)}, {"sample_n": len(out), "local": True}


_ADAPTERS = {
    "arxiv": _adapter_arxiv,
    "github_search": _adapter_github,
    "hackernews": _adapter_hackernews,
    "fixture": _adapter_fixture,
}


# ---------------------------------------------------------------------------
# Public entry
# ---------------------------------------------------------------------------
def collect(config: dict, window: dict, cursors: dict, budget) -> dict:
    """Collect observations across enabled sources.

    Returns: {observations, errors, sources, cursors}
    """
    registry = _registry.load_sources_registry()
    sources_cfg = config.get("sources", {}) or {}
    default_enabled = bool(sources_cfg.get("default_enabled", False))
    per_source = sources_cfg.get("per_source", {}) or {}
    offline = _is_offline(config)

    observations: list = []
    errors: list = []
    sources_status: list = []
    new_cursors: dict = dict(cursors or {})

    for row in registry["sources"]:
        name = row["source"]
        cfg = per_source.get(name, {}) or {}
        enabled = bool(cfg.get("enabled", default_enabled))
        adapter = _ADAPTERS.get(name)

        if not enabled:
            sources_status.append({
                "source": name, "status": "disabled",
                "live_tested": bool(row.get("live_tested")), "note": row.get("note", ""),
            })
            continue
        if adapter is None:
            sources_status.append({
                "source": name, "status": row.get("status", "manual_handoff"),
                "live_tested": bool(row.get("live_tested")),
                "note": row.get("handoff") or row.get("note", ""),
            })
            continue
        is_local = row.get("family") == "offline_test"
        if offline and not is_local:
            sources_status.append({
                "source": name, "status": "skipped_offline",
                "live_tested": bool(row.get("live_tested")),
                "note": "mode=offline; enable mode=live + per_source." + name + ".enabled=true to run",
            })
            continue
        # In live mode, offline fixture/test sources are excluded from real reports
        # unless explicitly opted in via per_source.<name>.include_in_live=true.
        if (not offline) and is_local and not bool(cfg.get("include_in_live", False)):
            sources_status.append({
                "source": name, "status": "skipped_in_live",
                "live_tested": bool(row.get("live_tested")),
                "note": "mode=live; offline_test source excluded from real report. "
                        "Set per_source." + name + ".include_in_live=true only for tests.",
            })
            continue
        if row.get("permission") == "commercial_license_required":
            errors.append({
                "source": name, "reason": "permission_denied",
                "message": row.get("handoff") or "commercial license required; not auto-invoked",
            })
            continue

        try:
            obs_list, new_cursor, meta = adapter(row, cfg, window, cursors.get(name), budget, config)
            observations.extend(obs_list)
            new_cursors[name] = new_cursor
            sources_status.append({
                "source": name, "status": "ok",
                "live_tested": bool(row.get("live_tested")),
                "note": f"sample_n={meta.get('sample_n', 0)}",
            })
        except (PriceNotConfigured, BudgetExceeded, BudgetSoftHold) as e:
            errors.append({"source": name, "reason": "budget_exceeded", "message": str(e)})
            sources_status.append({
                "source": name, "status": "blocked_budget",
                "live_tested": bool(row.get("live_tested")), "note": str(e)[:200],
            })
        except Exception as e:
            reason = getattr(e, "reason", None)
            if reason not in _ERROR_REASONS:
                reason = "network_error"
            errors.append({"source": name, "reason": reason, "message": str(e)[:300]})
            sources_status.append({
                "source": name, "status": "error",
                "live_tested": bool(row.get("live_tested")), "note": str(e)[:200],
            })

    return {
        "observations": observations,
        "errors": errors,
        "sources": sources_status,
        "cursors": new_cursors,
    }
