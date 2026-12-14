"""Orchestration runner for the VC project radar (module C).

This module owns the *flow*: load config -> fixed window -> budget ledger ->
source collect -> store bucketing -> enrichment -> scrubbed public report ->
checkpoint. It never re-implements A/B logic; it imports A (config, timewindows,
store, budget, security) and B (sources, research) at call time so unit tests can
inject deterministic test doubles.

Operational guarantees (frozen contract):
  * daily/weekly use a persistent SQLite store OUTSIDE the repo.
  * fixed ``as_of`` window; no silent "now".
  * one stable run_id per (mode, as_of, timezone, window) -> idempotent delivery.
  * partial source/enrich failures still produce a partial report.
  * weekly buckets are computed by the store over the 7-day window (dedup),
    never by concatenating daily runs.
  * checkpointed state lets ``replay`` re-render offline without re-collecting.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from . import company as _company, report as _report


def _expand(p: str) -> str:
    return os.path.abspath(os.path.expanduser(str(p)))


def _repo_root() -> str:
    # this file lives at <repo>/radar/runner.py
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_collab() -> SimpleNamespace:
    from . import budget, config, security, timewindows
    from . import research, sources, signals
    from . import store as store_mod

    return SimpleNamespace(
        config=config,
        timewindows=timewindows,
        budget=budget,
        security=security,
        store=store_mod,
        sources=sources,
        research=research,
        signals=signals,
    )


def _config_fingerprint(cfg: dict) -> str:
    """Compact fingerprint of the inputs that change what a run discovers.

    Two runs with the same window but a different enabled-source set (or
    different research providers) MUST get different run_ids, otherwise the
    second run would falsely reuse the old checkpoint and suppress newly
    discovered entries. Paths/timeouts/budget caps are intentionally excluded.
    """
    sources_cfg = (cfg.get("sources") or {})
    per_source = sources_cfg.get("per_source") or {}
    enabled = sorted(
        name for name, row in per_source.items()
        if isinstance(row, dict) and row.get("enabled")
    )
    research = cfg.get("research") or {}
    sig = ((cfg.get("signals") or {}).get("last30days") or {})
    fp = {
        "mode": cfg.get("mode", "offline"),
        "company_rubric": _company.RUBRIC_VERSION,
        "sources": enabled,
        "search_provider": research.get("search_provider"),
        "llm_provider": research.get("llm_provider"),
        "signals": {
            "enabled": bool(sig.get("enabled")),
            "lanes": sorted(sig.get("lanes") or []),
        },
    }
    return hashlib.sha1(json.dumps(fp, sort_keys=True).encode("utf-8")).hexdigest()[:8]


def _make_run_id(mode: str, window: dict, config_fp: str = "") -> str:
    payload = json.dumps(
        {
            "mode": mode,
            "as_of": window.get("as_of"),
            "timezone": window.get("timezone"),
            "start": window.get("start"),
            "end": window.get("end"),
            "fp": config_fp,
        },
        sort_keys=True,
    )
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]
    return f"radar-{mode}-{window.get('as_of', '')}-{digest}"


_EMPTY_SIGNALS = {
    "signals": [], "pending": [], "runs": [], "errors": [],
    "candidates": 0,
    "coverage": {"configured": False, "status": "disabled"},
}


def _collect_signals(c, cfg: dict, store, buckets: dict, window: dict,
                     budget, run_id: str) -> dict:
    """Optional external signal layer. Never allowed to break the core run."""
    sig_cfg = ((cfg.get("signals") or {}).get("last30days") or {})
    if not sig_cfg.get("enabled"):
        return dict(_EMPTY_SIGNALS)
    mod = getattr(c, "signals", None)
    if mod is None:
        return {**_EMPTY_SIGNALS,
                "errors": [{"source": "last30days", "reason": "not_configured",
                            "message": "signals module unavailable in this runtime"}],
                "coverage": {"configured": False, "status": "not_configured"}}
    try:
        candidates = mod.select_candidates(buckets, cfg)
        out = mod.collect(candidates, window, cfg, budget, store=store, run_id=run_id) or {}
        out.setdefault("candidates", len(candidates))
        return out
    except Exception as exc:  # fail soft: signals are an enhancement, not the core
        return {**_EMPTY_SIGNALS,
                "errors": [{"source": "last30days", "reason": "error",
                            "message": str(exc)[:200]}],
                "coverage": {"configured": False, "status": "error"}}


def _write_report(c, bundle: dict, repo: str, out_root: str, rid: str) -> dict:
    c.security.ensure_private_path(out_root, repo=repo)
    os.makedirs(out_root, exist_ok=True)
    json_path = os.path.join(out_root, rid + ".json")
    html_path = os.path.join(out_root, rid + ".html")
    json_str = _report.render_json(bundle)
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(json_str)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(_report.render_html(bundle))
    return {"out_dir": out_root, "json": json_path, "html": html_path,
            "content_sha256": hashlib.sha256(json_str.encode("utf-8")).hexdigest()}


def execute(
    mode: str,
    as_of: str,
    timezone: str | None = None,
    config_path: str | None = None,
    store_path: str | None = None,
    out_dir: str | None = None,
    live: bool = False,
    collab: SimpleNamespace | None = None,
    run_id: str | None = None,
    now: str | None = None,
) -> dict:
    c = collab or _default_collab()
    cfg = c.config.load_config(config_path) or {}
    if live:
        cfg["mode"] = "live"

    tz = timezone or cfg.get("timezone", "Asia/Shanghai")
    cfg.setdefault("store", {})
    if store_path:
        cfg["store"]["path"] = store_path
    cfg.setdefault("output", {})
    if out_dir:
        cfg["output"]["dir"] = out_dir

    repo = _repo_root()
    spath = _expand(cfg["store"].get("path", "~/.local/share/awesome-vc/radar.sqlite3"))
    c.security.ensure_private_path(spath, repo=repo)

    lookback = cfg.get("lookback_days", 3)
    window = c.timewindows.make_window(mode, as_of, tz, lookback)
    period = window.get("mode", mode)

    budget = c.budget.BudgetLedger(cfg, period=period)
    store = c.store.RadarStore(spath)
    cursors = store.cursors() or {}
    rid = run_id or _make_run_id(mode, window, _config_fingerprint(cfg))
    existing = store.load_checkpoint(rid)
    redelivered = bool(existing and existing.get("deliver_status") == "delivered")
    prior = (existing or {}).get("bundle")
    if redelivered and isinstance(prior, dict) and "company_profiles" in prior:
        # A completed snapshot is a no-op: don't erase its profiles or re-spend budget.
        out_root = _expand(cfg["output"].get("dir", "~/.local/share/awesome-vc/out"))
        paths = _write_report(c, prior, repo, out_root, rid)
        return {"run_id": rid, "mode": mode, "as_of": as_of, "window": window,
                "baseline": (prior.get("meta") or {}).get("baseline", False),
                "counts": existing["bucket_counts"], "signals": existing["signal_counts"],
                "pending": len(prior.get("pending") or []), "handoffs": len(prior.get("handoffs") or []),
                "errors": len(prior.get("errors") or []), "redelivered": True, **paths}

    # ---- collect (B) -------------------------------------------------------
    collect = c.sources.collect(cfg, window, cursors, budget) or {}
    observations = collect.get("observations") or []
    collect_errors = collect.get("errors") or []
    sources_meta = collect.get("sources") or []
    new_cursors = collect.get("cursors") or {}

    # ---- bucket in durable store (A) --------------------------------------
    proc = store.process(observations, window) or {}
    baseline = bool(proc.get("baseline"))
    buckets = {
        "new_discoveries": proc.get("new_discoveries") or [],
        "major_updates": proc.get("major_updates") or [],
        "historical_backfills": proc.get("historical_backfills") or [],
    }
    pending = proc.get("pending") or []

    # ---- external signals (optional, attach-only) -------------------------
    # Runs after bucketing so only entities already in the store receive
    # signals. Signals never create entities or enter pending_review.
    sig = _collect_signals(c, cfg, store, buckets, window, budget, rid)
    signal_attach = {}
    if sig.get("signals") and hasattr(store, "attach_signals"):
        try:
            signal_attach = store.attach_signals(sig["signals"]) or {}
        except Exception as exc:
            sig.setdefault("errors", []).append(
                {"source": "last30days", "reason": "store_error", "message": str(exc)[:200]})
    for item in sig.get("pending") or []:
        if hasattr(store, "save_signal_pending"):
            try:
                store.save_signal_pending(
                    str(item.get("signal_id") or ""),
                    str(item.get("reason") or "unresolved"),
                    item,
                )
            except Exception:
                pass
    signal_summary = {}
    if hasattr(store, "signal_summary"):
        try:
            signal_summary = store.signal_summary() or {}
        except Exception:
            signal_summary = {}
    signal_groups = {}
    sig_cfg = ((cfg.get("signals") or {}).get("last30days") or {})
    if sig_cfg.get("enabled") and hasattr(store, "signals_by_entity"):
        ids = [
            e.get("entity_id")
            for key in ("new_discoveries", "major_updates")
            for e in (buckets.get(key) or [])
            if isinstance(e, dict) and e.get("entity_id")
        ]
        try:
            signal_groups = store.signals_by_entity(
                ids,
                max_clusters=int(sig_cfg.get("max_signals_per_entity", 3)),
                max_items=int(sig_cfg.get("max_items_per_cluster", 3)),
            )
        except Exception:
            signal_groups = {}

    # ---- enrich / research queue (B) --------------------------------------
    # Resolve eligible observations via the same identity used for the report.
    # Backfill rows share a profile; ambiguous candidates do not reach L1.
    profile_entities = {}
    research_observations = []
    if hasattr(store, "research_observations"):
        for row in (buckets["new_discoveries"] + buckets["major_updates"] + buckets["historical_backfills"]):
            eid = row.get("entity_id")
            if not eid or eid in profile_entities:
                continue
            ent = row if row.get("entity_type") else store.get_entity(eid)
            if not ent:
                continue
            profile_entities[eid] = ent
            eligible = store.research_observations(eid, window["end"])
            focus = _company.window_focus(ent, window)
            research_observations.extend({**obs, "_focus_event": focus} for obs in eligible)
    else:
        research_observations = observations
    enrich = c.research.enrich(research_observations, cfg, budget) or {}
    profiles = {r["entity_key"]: r["company_profile"] for r in (enrich.get("results") or [])
                if r.get("company_profile") and r.get("entity_key")}
    handoffs = enrich.get("handoffs") or []
    for eid, ent in profile_entities.items():
        if eid not in profiles and ent.get("entity_type") == "company":
            profiles[eid] = _company.build_profile([], None, "insufficient_evidence")
            handoffs.append({"provider": "company_review", "reason": "evidence_gaps", "entity_id": eid,
                             "title": ent.get("name"), "note": "先核实业务方向及客户体量的公开原文。"})
    enrich_errors = enrich.get("errors") or []

    budget_summary = budget.summary() or {}
    research_cfg = cfg.get("research") or {}
    signal_errors = sig.get("errors") or []

    # A redelivered run with no new candidates reuses the signals already
    # delivered in its checkpoint instead of re-rendering an empty layer.
    carried = {}
    sig_on = bool(((cfg.get("signals") or {}).get("last30days") or {}).get("enabled"))
    if sig_on and existing and not sig.get("candidates") and not sig.get("signals"):
        prior = existing.get("bundle") or {}
        carried = {
            "signals": prior.get("signals") or [],
            "signal_runs": prior.get("signal_runs") or [],
            "signal_coverage": prior.get("signal_coverage") or {},
            "signals_by_entity": prior.get("signals_by_entity") or {},
            "signal_pending": prior.get("signal_pending") or [],
            "signal_attach": prior.get("signal_attach") or {},
            "signal_summary": prior.get("signal_summary") or {},
        }
    signals_rows = carried.get("signals") if carried else (sig.get("signals") or [])
    signal_runs_rows = carried.get("signal_runs") if carried else (sig.get("runs") or [])
    signal_cov = carried.get("signal_coverage") if carried else (sig.get("coverage") or {})
    signal_pending_rows = carried.get("signal_pending") if carried else (sig.get("pending") or [])
    signal_groups_out = carried.get("signals_by_entity") if carried else signal_groups
    signal_attach_out = carried.get("signal_attach") if carried else signal_attach
    signal_summary_out = signal_summary or (carried.get("signal_summary") or {})

    bundle = {
        "meta": {
            "run_id": rid,
            "mode": cfg.get("mode", "offline"),
            "as_of": as_of,
            "baseline": baseline,
            "simulated_sample": cfg.get("mode", "offline") == "offline",
            "generated_at": now or _utcnow(),
            "period": period,
        },
        "window": window,
        "buckets": buckets,
        "pending": pending,
        "signals": signals_rows or [],
        "signal_pending": signal_pending_rows or [],
        "signal_runs": signal_runs_rows or [],
        "signal_coverage": signal_cov or {},
        "signal_summary": signal_summary_out,
        "signal_attach": signal_attach_out,
        "signals_by_entity": signal_groups_out,
        "company_profiles": profiles,
        "handoffs": handoffs,
        "errors": list(collect_errors) + list(enrich_errors) + list(signal_errors),
        "sources": sources_meta,
        "budget": budget_summary,
        "providers": {
            "search_provider": research_cfg.get("search_provider"),
            "llm_provider": research_cfg.get("llm_provider"),
        },
    }

    # New team/leadership source rows are private. The profile publishes only
    # controlled company-level indicators, even if the original row has a name.
    for row in buckets["new_discoveries"] + buckets["major_updates"]:
        if isinstance(row.get("evidence"), list):
            row["evidence"] = [e for e in row["evidence"]
                               if not isinstance(e.get("dimension"), str)
                               or e["dimension"] not in _company.EXECUTION_SIGNALS]
    # scrub contacts / secrets / private identifiers recursively
    public = c.security.public_record(bundle)
    out_root = _expand(cfg["output"].get("dir", "~/.local/share/awesome-vc/out"))
    paths = _write_report(c, public, repo, out_root, rid)
    content_sha = paths["content_sha256"]

    # advance cursors only after outputs are durably written
    for src, cur in new_cursors.items():
        try:
            store.set_cursor(src, cur)
        except Exception:
            pass

    signal_counts = {
        "signals": len(public.get("signals") or []),
        "runs": len(public.get("signal_runs") or []),
        "entities": len({s.get("entity_id") for s in (public.get("signals") or [])
                         if isinstance(s, dict) and s.get("entity_id")}),
        "pending": len(public.get("signal_pending") or []),
        "status": (public.get("signal_coverage") or {}).get("status"),
    }

    state = {
        "run_id": rid,
        "mode": mode,
        "as_of": as_of,
        "timezone": tz,
        "window": window,
        "deliver_status": "delivered",
        "content_sha256": content_sha,
        "redelivered": redelivered,
        "bucket_counts": {k: len(v) for k, v in buckets.items()},
        "signal_counts": signal_counts,
        "generated_at": now or _utcnow(),
        "bundle": public,
    }
    store.checkpoint(rid, state)

    return {
        "run_id": rid,
        "mode": mode,
        "as_of": as_of,
        "window": window,
        "baseline": baseline,
        "counts": {k: len(v) for k, v in buckets.items()},
        "signals": signal_counts,
        "pending": len(pending),
        "handoffs": len(handoffs),
        "errors": len(collect_errors) + len(enrich_errors) + len(signal_errors),
        "redelivered": redelivered,
        **paths,
    }


def replay(run_id: str, collab: SimpleNamespace | None = None,
           out_dir: str | None = None, config_path: str | None = None,
           store_path: str | None = None) -> dict:
    c = collab or _default_collab()
    cfg = c.config.load_config(config_path) or {}
    repo = _repo_root()
    if not store_path:
        store_path = cfg.get("store", {}).get("path", "~/.local/share/awesome-vc/radar.sqlite3")
    spath = _expand(store_path)
    c.security.ensure_private_path(spath, repo=repo)
    store = c.store.RadarStore(spath)
    state = store.load_checkpoint(run_id)
    if not state:
        raise KeyError(f"no checkpoint for run_id={run_id}")
    bundle = state.get("bundle") or {}

    out_root = _expand(out_dir or cfg.get("output", {}).get("dir", "~/.local/share/awesome-vc/out"))
    c.security.ensure_private_path(out_root, repo=repo)
    os.makedirs(out_root, exist_ok=True)
    html = _report.render_html(bundle)
    js = _report.render_json(bundle)
    p = os.path.join(out_root, run_id + ".replay.html")
    q = os.path.join(out_root, run_id + ".replay.json")
    with open(p, "w", encoding="utf-8") as f:
        f.write(html)
    with open(q, "w", encoding="utf-8") as f:
        f.write(js)
    return {
        "run_id": run_id,
        "replayed": True,
        "html": p,
        "json": q,
        "content_sha256": state.get("content_sha256"),
    }


def correct(entity_id: str, patch: dict, reason: str,
            collab: SimpleNamespace | None = None, config_path: str | None = None,
            store_path: str | None = None) -> dict:
    c = collab or _default_collab()
    cfg = c.config.load_config(config_path) or {}
    repo = _repo_root()
    base = store_path or cfg.get("store", {}).get("path", "~/.local/share/awesome-vc/radar.sqlite3")
    spath = _expand(base)
    c.security.ensure_private_path(spath, repo=repo)
    store = c.store.RadarStore(spath)
    store.correct(entity_id, patch, reason)
    return {"corrected": entity_id, "reason": reason, "patch": patch,
            "store": spath}


def _adhoc_window(as_of: str, days: int, tz_name: str) -> dict:
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(tz_name)
    anchor = datetime.fromisoformat(str(as_of))
    if anchor.tzinfo is None:
        anchor = anchor.replace(tzinfo=tz)
    anchor = anchor.astimezone(tz)
    end = anchor.replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=max(1, int(days)))
    iso = lambda dt: dt.isoformat(timespec="seconds")
    return {
        "mode": "on_demand",
        "as_of": iso(anchor),
        "timezone": tz_name,
        "start": iso(start),
        "end": iso(end),
        "lookback_start": iso(start),
    }


def signal_entity(
    entity_id: str,
    as_of: str,
    days: int = 7,
    timezone: str | None = None,
    config_path: str | None = None,
    store_path: str | None = None,
    out_dir: str | None = None,
    collab: SimpleNamespace | None = None,
) -> dict:
    """On-demand external signals for one existing entity (L2 prep)."""
    c = collab or _default_collab()
    cfg = c.config.load_config(config_path) or {}
    tz = timezone or cfg.get("timezone", "Asia/Shanghai")
    cfg.setdefault("store", {})
    if store_path:
        cfg["store"]["path"] = store_path
    repo = _repo_root()
    spath = _expand(cfg["store"].get("path", "~/.local/share/awesome-vc/radar.sqlite3"))
    c.security.ensure_private_path(spath, repo=repo)

    store = c.store.RadarStore(spath)
    entity = store.get_entity(entity_id) if hasattr(store, "get_entity") else None
    if not entity:
        raise ValueError(f"unknown entity_id: {entity_id}")

    window = _adhoc_window(as_of, days, tz)
    budget = c.budget.BudgetLedger(cfg, period="weekly")
    run_id = f"signal-{window['as_of'][:10]}-{days}d-{entity_id.replace(':', '_')}"
    candidate = {**entity, "bucket_reason": "on_demand", "priority": 0.0}

    mod = getattr(c, "signals", None)
    if mod is None:
        raise ValueError("signals module unavailable")
    result = mod.collect([candidate], window, cfg, budget, store=store, run_id=run_id)
    attach = store.attach_signals(result.get("signals") or []) if hasattr(store, "attach_signals") else {}
    clusters = store.signals_by_entity([entity_id]) if hasattr(store, "signals_by_entity") else {}

    out_root = _expand(out_dir or cfg.get("output", {}).get("dir", "~/.local/share/awesome-vc/out"))
    c.security.ensure_private_path(out_root, repo=repo)
    os.makedirs(out_root, exist_ok=True)
    path = os.path.join(out_root, f"signal-{entity_id.replace(':', '_')}-{window['as_of'][:10]}.json")
    payload = {
        "entity": entity,
        "window": window,
        "coverage": result.get("coverage"),
        "runs": result.get("runs"),
        "errors": result.get("errors"),
        "attach": attach,
        "signals": result.get("signals"),
        "clusters": clusters.get(entity_id, []),
    }
    payload = c.security.public_record(payload)
    with open(path, "w", encoding="utf-8") as f:
        f.write(_report.render_json(payload))
    return {"entity_id": entity_id, "run_id": run_id, "window": window,
            "signals": len(result.get("signals") or []),
            "attach": attach, "clusters": len(clusters.get(entity_id, [])),
            "out": path, "coverage": result.get("coverage")}
