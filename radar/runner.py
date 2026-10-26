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
from datetime import datetime, timezone
from types import SimpleNamespace

from . import report as _report


def _expand(p: str) -> str:
    return os.path.abspath(os.path.expanduser(str(p)))


def _repo_root() -> str:
    # this file lives at <repo>/radar/runner.py
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_collab() -> SimpleNamespace:
    from . import budget, config, security, timewindows
    from . import research, sources
    from . import store as store_mod

    return SimpleNamespace(
        config=config,
        timewindows=timewindows,
        budget=budget,
        security=security,
        store=store_mod,
        sources=sources,
        research=research,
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
    fp = {
        "sources": enabled,
        "search_provider": research.get("search_provider"),
        "llm_provider": research.get("llm_provider"),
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

    # ---- enrich / research queue (B) --------------------------------------
    enrich = c.research.enrich(observations, cfg, budget) or {}
    handoffs = enrich.get("handoffs") or []
    enrich_errors = enrich.get("errors") or []

    rid = run_id or _make_run_id(mode, window, _config_fingerprint(cfg))
    existing = store.load_checkpoint(rid)
    redelivered = bool(existing and existing.get("deliver_status") == "delivered")

    budget_summary = budget.summary() or {}
    research_cfg = cfg.get("research") or {}

    bundle = {
        "meta": {
            "run_id": rid,
            "mode": cfg.get("mode", "offline"),
            "as_of": as_of,
            "baseline": baseline,
            "generated_at": now or _utcnow(),
            "period": period,
        },
        "window": window,
        "buckets": buckets,
        "pending": pending,
        "handoffs": handoffs,
        "errors": list(collect_errors) + list(enrich_errors),
        "sources": sources_meta,
        "budget": budget_summary,
        "providers": {
            "search_provider": research_cfg.get("search_provider"),
            "llm_provider": research_cfg.get("llm_provider"),
        },
    }

    # scrub contacts / secrets / private identifiers recursively
    public = c.security.public_record(bundle)
    json_str = _report.render_json(public)
    content_sha = hashlib.sha256(json_str.encode("utf-8")).hexdigest()

    out_root = _expand(cfg["output"].get("dir", "~/.local/share/awesome-vc/out"))
    c.security.ensure_private_path(out_root, repo=repo)
    os.makedirs(out_root, exist_ok=True)
    json_path = os.path.join(out_root, rid + ".json")
    html_path = os.path.join(out_root, rid + ".html")
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(json_str)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(_report.render_html(public))

    # advance cursors only after outputs are durably written
    for src, cur in new_cursors.items():
        try:
            store.set_cursor(src, cur)
        except Exception:
            pass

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
        "pending": len(pending),
        "handoffs": len(handoffs),
        "errors": len(collect_errors) + len(enrich_errors),
        "out_dir": out_root,
        "json": json_path,
        "html": html_path,
        "content_sha256": content_sha,
        "redelivered": redelivered,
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
