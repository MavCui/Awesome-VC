"""last30days engine adapter (optional external signal layer).

Contract
--------
The engine is called as a subprocess and consumed through its pinned, versioned
agent JSON export (``--emit=json``, ``schema_version`` 1.4):

    python <engine>/scripts/last30days.py "<entity>" \
        --emit=json --as-of <window end - 1d> --days <window days - 1> \
        --search <keyless lanes> --plan - --save-dir "" --no-browser-cookies

Design invariants
-----------------
* **Attach-only.** A signal record must already carry a radar ``entity_id``.
  This module never inserts entities, never touches the three buckets and
  never writes to ``pending_review``.
* **Process boundary.** The engine is not imported and its SQLite store is not
  used. Only stdout JSON is consumed. It runs with a clean HOME, an env
  allowlist and a wall-clock timeout.
* **Keyless lanes only.** Paid or consent-gated lanes returning items are a
  contract violation and the whole run is discarded (``lane_violation``).
* **Pinned schema.** Any change of ``schema_version`` fails closed as
  ``schema_drift``; fields are never guessed into place.
* **Signal date is not event date.** ``published_at`` is stored as the signal's
  own date; the funding/launch event date still has to be read from the body
  (radar's existing rule).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from .. import models, security

PINNED_SCHEMA_VERSION = "1.4"
ENGINE_SCRIPT = os.path.join("scripts", "last30days.py")
ENGINE_DOCS = "https://github.com/mvanhorn/last30days-skill"

DEFAULT_LANES = ("reddit", "grounding", "jobs", "polymarket", "techmeme", "digg",
                 "devto", "github")
DEFAULT_MODES = ("weekly", "on_demand")

# Lanes that either spend provider credits or need a logged-in browser session.
# A clean run must never return items from these lanes.
PAID_OR_CONSENT_LANES = {
    "x", "tiktok", "instagram", "threads", "pinterest", "linkedin",
    "meta_ads", "amazon", "trustpilot", "telegram", "xiaohongshu",
    "perplexity", "xquik",
}
# Keyless lanes the engine may keep on by default; harmless when not requested.
NEUTRAL_LANES = {"hackernews", "polymarket", "github"}

DISCUSSION_LANES = {
    "reddit", "x", "youtube", "hackernews", "tiktok", "instagram", "threads",
    "bluesky", "truthsocial", "telegram", "xiaohongshu", "pinterest",
    "stocktwits", "linkedin",
}
ISSUER_LANES = {"jobs", "patents", "careers"}
AGGREGATOR_LANES = {"digg", "techmeme", "dripstack", "arxiv", "devto"}

_ENGAGEMENT_NON_ADDITIVE = {"rank", "rank_score", "trustScore", "rating", "relevance"}


class SchemaDrift(Exception):
    """The engine JSON contract no longer matches the pinned schema."""


class SignalParseError(Exception):
    """The engine output could not be parsed or violated field expectations."""


# ---------------------------------------------------------------------------
# settings / status
# ---------------------------------------------------------------------------

def _settings(config: dict) -> dict:
    return (((config or {}).get("signals") or {}).get("last30days") or {})


def _expand(path: Any) -> str:
    if not path:
        return ""
    return os.path.abspath(os.path.expanduser(str(path)))


def _engine_paths(config: dict) -> tuple[str, str, str]:
    cfg = _settings(config)
    engine_dir = _expand(cfg.get("engine_dir") or "")
    python = str(cfg.get("python") or sys.executable)
    script = ""
    run_dir = engine_dir
    if engine_dir:
        # Accept both a bare skill checkout (scripts/last30days.py) and the
        # upstream repo root (skills/last30days/scripts/last30days.py).
        for rel in (ENGINE_SCRIPT, os.path.join("skills", "last30days", ENGINE_SCRIPT)):
            cand = os.path.join(engine_dir, rel)
            if os.path.isfile(cand):
                script = cand
                run_dir = os.path.dirname(os.path.dirname(cand))
                break
        if not script:
            script = os.path.join(engine_dir, ENGINE_SCRIPT)
    return run_dir, python, script


def status(config: dict) -> dict:
    """Cheap, read-only readiness check. Never starts a research run."""
    engine_dir, python, script = _engine_paths(config)
    base = {
        "provider": "last30days",
        "configured": False,
        "engine_dir": engine_dir,
        "python": python,
        "pinned_schema": PINNED_SCHEMA_VERSION,
    }
    if not engine_dir or not os.path.isdir(engine_dir):
        return {**base, "reason": "engine_missing", "handoff": {
            "action": "Install the last30days skill or point signals.last30days.engine_dir at a checkout.",
            "docs": ENGINE_DOCS,
        }}
    if not os.path.isfile(script):
        return {**base, "reason": "engine_script_missing", "handoff": {
            "action": f"Expected {ENGINE_SCRIPT} under the configured engine_dir.",
            "docs": ENGINE_DOCS,
        }}
    try:
        proc = subprocess.run(
            [python, "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"],
            capture_output=True, text=True, timeout=10,
            env=_clean_env(_settings(config), os.path.expanduser("~")),
        )
    except Exception as exc:  # pragma: no cover - environment dependent
        return {**base, "reason": "python_unavailable", "detail": str(exc)[:160]}
    if proc.returncode != 0:
        return {**base, "reason": "python_unavailable", "detail": (proc.stderr or "")[:160]}
    try:
        major, minor = (int(x) for x in proc.stdout.split()[:2])
    except Exception:
        return {**base, "reason": "python_unavailable", "detail": "unparseable version output"}
    if (major, minor) < (3, 12):
        return {**base, "reason": "python_too_old", "version": f"{major}.{minor}",
                "handoff": {"action": "last30days requires Python 3.12+.", "docs": ENGINE_DOCS}}
    return {**base, "configured": True, "version": f"{major}.{minor}"}


# ---------------------------------------------------------------------------
# candidate selection (deterministic; engagement never votes here)
# ---------------------------------------------------------------------------

_BUCKET_WEIGHT = {"new_entity": 3.0, "new_event": 2.0, "source_advanced": 1.0}


def _anchor_weight(entity: dict) -> float:
    url = str(entity.get("canonical_url") or "")
    evidence_urls = [
        str(e.get("url") or "") for e in (entity.get("evidence") or []) if isinstance(e, dict)
    ]
    all_urls = [u for u in [url] + evidence_urls if u]
    if any("github.com" in u for u in all_urls):
        return 0.6
    if any("arxiv.org" in u for u in all_urls):
        return 0.4
    if url:
        return 1.0
    return 0.3


def _evidence_groups(entity: dict) -> set:
    return {
        str(e.get("independence_group"))
        for e in (entity.get("evidence") or [])
        if isinstance(e, dict) and e.get("independence_group")
    }


def _priority(entity: dict, focus_industries: list) -> float:
    reason = str(entity.get("bucket_reason") or "")
    score = _BUCKET_WEIGHT.get(reason, 1.0)
    score += _anchor_weight(entity)
    if len(_evidence_groups(entity)) >= 2:
        score += 0.3
    industry = str(entity.get("primary_industry") or "")
    if industry and any(
        industry.casefold() == str(f).casefold() or str(f).casefold() in industry.casefold()
        for f in focus_industries
    ):
        score += 0.5
    return round(score, 4)


def select_candidates(buckets: dict, config: dict, limit: int | None = None) -> list:
    """Pick the entities worth an external lookup, in deterministic order.

    Only entity-level buckets are eligible. Historical backfills are event rows
    and intentionally excluded: they are not new research leads for this run.
    """
    cfg = _settings(config)
    cap = int(limit if limit is not None else cfg.get("max_entities_per_run", 5))
    focus = list(cfg.get("focus_industries") or [])
    seen: set = set()
    rows: list = []
    for key in ("new_discoveries", "major_updates"):
        for entity in buckets.get(key) or []:
            if not isinstance(entity, dict):
                continue
            eid = str(entity.get("entity_id") or "")
            if not eid or eid in seen:
                continue
            name = str(entity.get("name") or "").strip()
            if not name:
                continue
            seen.add(eid)
            rows.append({**entity, "priority": _priority(entity, focus)})
    rows.sort(key=lambda e: (-float(e["priority"]), str(e["entity_id"])))
    return rows[:max(0, cap)]


# ---------------------------------------------------------------------------
# query plan
# ---------------------------------------------------------------------------

def _lane_subset(preferred: tuple, lanes: list) -> list:
    chosen = [lane for lane in preferred if lane in lanes]
    return chosen or list(lanes)


def build_plan(candidate: dict, config: dict) -> dict:
    """Build the per-entity query plan passed on stdin via ``--plan -``.

    The engine refuses agent-hosted named-entity runs without a plan (exit 2).
    Keeping the plan here also pins the retrieval intent: event, launch, voice.
    """
    cfg = _settings(config)
    lanes = list(cfg.get("lanes") or DEFAULT_LANES)
    max_sq = max(1, int(cfg.get("max_subqueries_per_entity", 3)))
    name = str(candidate.get("name") or "").strip()
    industry = str(candidate.get("primary_industry") or "").strip()
    industry_term = f" {industry}" if industry and industry.casefold() not in name.casefold() else ""

    templates = [
        (
            "funding",
            f'"{name}"{industry_term} funding OR 融资 OR round OR 天使轮',
            f"{name} 最近是否完成新一轮融资，金额、轮次与投资方是什么",
            ("grounding", "reddit", "polymarket", "techmeme"),
        ),
        (
            "launch",
            f'"{name}"{industry_term} launch OR 发布 OR product OR release',
            f"{name} 最近发布了什么产品或版本",
            ("grounding", "github", "devto", "digg"),
        ),
        (
            "voice",
            f'"{name}" review OR 体验 OR 评价 OR 讨论',
            f"社区和用户如何评价 {name}，有哪些真实使用反馈",
            ("reddit", "techmeme", "digg", "devto", "grounding"),
        ),
    ]
    subqueries = []
    for label, search_query, ranking_query, preferred in templates[:max_sq]:
        sources = _lane_subset(preferred, lanes)
        subqueries.append({
            "label": label,
            "search_query": search_query,
            "ranking_query": ranking_query,
            "sources": sources,
            "weight": {"funding": 1.0, "launch": 0.8, "voice": 0.6}.get(label, 0.6),
        })
    return {
        "intent": "breaking_news",
        "freshness_mode": "strict_recent",
        "cluster_mode": "story",
        "source_weights": {lane: 1.0 for lane in lanes},
        "subqueries": subqueries,
    }


# ---------------------------------------------------------------------------
# process boundary
# ---------------------------------------------------------------------------

def _clean_env(cfg: dict, home: str) -> dict:
    isolation = cfg.get("isolation") or {}
    allow = list(isolation.get("env_allowlist") or ["PATH", "HOME", "TMPDIR", "LANG", "TZ"])
    env = {key: os.environ[key] for key in allow if key in os.environ}
    if isolation.get("clean_home", True):
        env["HOME"] = home
        env["TMPDIR"] = home
    env.setdefault("PATH", os.defpath)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _first_json_object(text: str, required_key: Optional[str] = None) -> dict:
    """Extract the first top-level JSON object from engine stdout.

    The engine prints a human banner before the payload; JSON may also be
    followed by notes. Scanning line-start objects keeps log braces out.
    """
    decoder = json.JSONDecoder()
    offset = 0
    while True:
        idx = text.find("{", offset)
        if idx < 0:
            break
        if idx == 0 or text[idx - 1] == "\n":
            try:
                obj, _ = decoder.raw_decode(text[idx:])
            except json.JSONDecodeError:
                obj = None
            if isinstance(obj, dict) and (required_key is None or required_key in obj):
                return obj
        offset = idx + 1
    raise SignalParseError("no JSON object found on engine stdout")


def _engine_as_of(window: dict, cfg: dict) -> tuple[str, int]:
    """Map radar's half-open [start, end) window onto engine flags.

    Engine range is ``[as_of - days, as_of]`` by calendar date, so
    ``as_of = end - 1d`` and ``days = span - 1`` covers the same N dates.
    """
    tz = ZoneInfo(str(window.get("timezone") or "Asia/Shanghai"))
    start = _parse_bound(window["start"], tz)
    end = _parse_bound(window["end"], tz)
    offset = int((cfg.get("window") or {}).get("as_of_offset_days", 1))
    as_of = (end - timedelta(days=offset)).strftime("%Y-%m-%d")
    span = max(1, int((end - start).days))
    return as_of, max(0, span - 1)


def _run_engine(candidate: dict, plan: dict, window: dict, config: dict, home: str) -> tuple[Optional[dict], dict]:
    cfg = _settings(config)
    engine_dir, python, script = _engine_paths(config)
    as_of, lookback_days = _engine_as_of(window, cfg)
    lanes = list(cfg.get("lanes") or DEFAULT_LANES)
    cmd = [
        python, script, str(candidate.get("name") or ""),
        "--emit=json",
        "--as-of", as_of,
        "--days", str(lookback_days),
        "--search", ",".join(lanes),
        "--plan", "-",
        "--save-dir", "",
        "--no-browser-cookies",
    ]
    depth = str(cfg.get("depth") or "")
    if depth == "quick":
        cmd.append("--quick")
    elif depth == "deep":
        cmd.append("--deep")

    timeout = int((cfg.get("budget") or {}).get("max_seconds_per_entity", 90))
    max_bytes = int((cfg.get("budget") or {}).get("max_output_bytes", 4_194_304))
    try:
        proc = subprocess.run(
            cmd,
            input=json.dumps(plan, ensure_ascii=False) + "\n",
            capture_output=True, text=True, timeout=timeout,
            cwd=engine_dir, env=_clean_env(cfg, home),
        )
    except subprocess.TimeoutExpired:
        return None, {"reason": "timeout", "message": f"engine exceeded {timeout}s"}
    except Exception as exc:  # pragma: no cover - environment dependent
        return None, {"reason": "engine_error", "message": str(exc)[:200]}

    if proc.returncode != 0:
        reason = "plan_rejected" if proc.returncode == 2 else "engine_error"
        return None, {
            "reason": reason,
            "returncode": proc.returncode,
            "message": (proc.stderr or proc.stdout or "").strip()[:200],
        }
    stdout = proc.stdout or ""
    if len(stdout.encode("utf-8")) > max_bytes:
        return None, {"reason": "output_too_large", "message": f">{max_bytes} bytes"}
    try:
        payload = _first_json_object(stdout, required_key="schema_version")
    except SignalParseError as exc:
        return None, {"reason": "parse_failed", "message": str(exc)}
    return payload, {"returncode": 0}


def diagnose(config: dict, home: str) -> tuple[Optional[dict], dict]:
    """Preflight availability probe (no research run)."""
    cfg = _settings(config)
    engine_dir, python, script = _engine_paths(config)
    try:
        proc = subprocess.run(
            [python, script, "--diagnose"],
            capture_output=True, text=True, timeout=int(cfg.get("preflight_timeout", 25)),
            cwd=engine_dir, env=_clean_env(cfg, home),
        )
    except Exception as exc:
        return None, {"reason": "preflight_failed", "message": str(exc)[:200]}
    if proc.returncode != 0:
        return None, {"reason": "preflight_failed", "message": (proc.stderr or "")[:200]}
    try:
        payload = _first_json_object(proc.stdout or "")
    except SignalParseError as exc:
        return None, {"reason": "preflight_failed", "message": str(exc)}
    return payload, {}


# ---------------------------------------------------------------------------
# lane enforcement
# ---------------------------------------------------------------------------

def _state(raw: Any) -> str:
    if isinstance(raw, str):
        return raw.strip().lower()
    if isinstance(raw, dict):
        for key in ("state", "outcome", "status"):
            if isinstance(raw.get(key), str):
                return raw[key].strip().lower()
    return ""


def isolation_violations(diag: Any) -> list:
    """Credential/cookie leaks that prove the clean-HOME isolation failed.

    ``available_sources`` is deliberately NOT used here: the engine lists every
    lane it *can* support (including keyless public scrapers), not every lane
    that will actually run or that holds a paid credential.
    """
    d = diag if isinstance(diag, dict) else {}
    out: list = []
    if d.get("bird_authenticated") or d.get("x_pending_browser_auth"):
        out.append("x_auth")
    if d.get("brightdata_authenticated") or d.get("has_scrapecreators"):
        out.append("paid_scraper")
    cookies = d.get("browser_cookies")
    if isinstance(cookies, dict) and (cookies.get("browsers") or cookies.get("reads_values")):
        out.append("browser_cookies")
    return out


def lane_violations(source_status: Any, allowed: list) -> list:
    """Return lanes that returned items while outside the keyless whitelist."""
    if not isinstance(source_status, dict):
        return []
    allowed_set = set(allowed)
    out = []
    for lane, raw in source_status.items():
        state = _state(raw)
        if state not in ("ok", "partial"):
            continue
        if lane in PAID_OR_CONSENT_LANES:
            out.append({"lane": lane, "state": state, "reason": "paid_or_consent_lane"})
        elif lane not in allowed_set and lane not in NEUTRAL_LANES:
            out.append({"lane": lane, "state": state, "reason": "lane_not_whitelisted"})
    return out


# ---------------------------------------------------------------------------
# normalization
# ---------------------------------------------------------------------------

def _parse_published(value: Any, tz: ZoneInfo) -> Optional[datetime]:
    if value in (None, ""):
        return None
    text = str(value).strip()
    try:
        if len(text) == 10:
            return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=tz)
        dt = models.parse_dt(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.astimezone(tz)
    except Exception:
        return None


def _parse_bound(value: str, tz: ZoneInfo) -> datetime:
    dt = models.parse_dt(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def _domain(url: Any) -> str:
    try:
        from urllib.parse import urlparse
        return (urlparse(str(url)).hostname or "").lower()
    except Exception:
        return ""


def _entity_domain(candidate: dict) -> str:
    if candidate.get("canonical_url"):
        host = _domain(candidate["canonical_url"])
        if host:
            return host
    for ev in candidate.get("evidence") or []:
        if isinstance(ev, dict) and ev.get("url"):
            host = _domain(ev["url"])
            if host:
                return host
    return ""


def family_of(lane: str, url: Any) -> str:
    """Independence family for a signal row.

    Discussion of a publisher story is derivative, not independent evidence;
    the family keeps radar's existing repost rule intact at the signal layer.
    """
    lane = str(lane or "unknown").lower()
    if lane in DISCUSSION_LANES:
        return f"discussion:{lane}"
    if lane in ISSUER_LANES:
        return f"issuer:{_domain(url) or lane}"
    if lane == "grounding":
        return f"publisher:{_domain(url) or 'unknown'}"
    if lane in AGGREGATOR_LANES:
        return f"aggregator:{lane}"
    return f"other:{lane}"


def _engagement_total(engagement: Any) -> float:
    if not isinstance(engagement, dict):
        return 0.0
    total = 0.0
    for key, value in engagement.items():
        if str(key) in _ENGAGEMENT_NON_ADDITIVE:
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            total += float(value)
    return round(total, 2)


def _normalize_status(verdict: Optional[str], url: str, entity_domain: str) -> str:
    if verdict == "contradicted":
        return "contradicted"
    host = _domain(url)
    if verdict == "current" and entity_domain and (
            host == entity_domain or host.endswith("." + entity_domain)):
        return "confirmed"
    return "unknown"


def normalize_export(
    payload: dict,
    candidate: dict,
    window: dict,
    config: dict,
    run_id: str,
    query_label: str = "",
) -> tuple[list, dict]:
    """Convert one agent JSON export into attach-only signal rows."""
    if not isinstance(payload, dict):
        raise SignalParseError("engine payload is not an object")
    if str(payload.get("schema_version")) != PINNED_SCHEMA_VERSION:
        raise SchemaDrift(
            f"schema_version {payload.get('schema_version')!r} != pinned {PINNED_SCHEMA_VERSION}")

    cfg = _settings(config)
    tz = ZoneInfo(str(window.get("timezone") or "Asia/Shanghai"))
    started = _parse_bound(window["start"], tz)
    ended = _parse_bound(window["end"], tz)
    observed = str(payload.get("generated_at") or models.utcnow_iso())
    entity_id = str(candidate["entity_id"])
    entity_domain = _entity_domain(candidate)

    results = payload.get("results") if isinstance(payload.get("results"), list) else []
    clusters = payload.get("clusters") if isinstance(payload.get("clusters"), list) else []
    verdicts = {
        str(v.get("candidate_id")): str(v.get("verdict") or "")
        for v in (payload.get("freshness_verdicts") or [])
        if isinstance(v, dict) and v.get("candidate_id")
    }

    # Group results by engine cluster, then derive a stable cluster key from
    # the URL set so a repeated story keeps the same identity across runs.
    grouped: dict = {}
    for row in results:
        if not isinstance(row, dict):
            continue
        cid = row.get("cluster")
        key = int(cid) if isinstance(cid, int) else row.get("candidate_id") or row.get("url")
        grouped.setdefault(key, []).append(row)

    cluster_meta: dict = {}
    for key, rows in grouped.items():
        urls = sorted({str(r.get("url") or r.get("candidate_id") or "") for r in rows})
        cluster_key = "cl_" + hashlib.sha1("|".join(urls).encode("utf-8")).hexdigest()[:24]
        idx = key if isinstance(key, int) and 0 <= key < len(clusters) else None
        meta = clusters[idx] if idx is not None and isinstance(clusters[idx], dict) else {}
        sources = meta.get("sources") if isinstance(meta.get("sources"), list) else []
        cluster_meta[key] = {
            "cluster_key": cluster_key,
            "cluster_title": str(meta.get("title") or rows[0].get("title") or ""),
            "cluster_sources": [str(s) for s in sources],
            "engagement_total": float(meta.get("engagement_total") or 0.0),
            "score": max(
                [float(meta.get("engagement_total") or 0.0)]
                + [float(r.get("relevance_score") or 0.0) for r in rows]
            ),
        }

    keep_clusters = int(cfg.get("max_signals_per_entity", 3))
    max_items = int(cfg.get("max_items_per_cluster", 3))
    ranked = sorted(
        grouped.items(),
        key=lambda kv: (-cluster_meta[kv[0]]["score"], cluster_meta[kv[0]]["cluster_key"]),
    )[:max(1, keep_clusters)]

    stats = {"input_results": len(results), "out_of_window": 0, "undated": 0,
             "clusters": len(ranked), "signals": 0}
    records: list = []
    for key, rows in ranked:
        rows_sorted = sorted(rows, key=lambda r: -float(r.get("relevance_score") or 0.0))[:max_items]
        meta = cluster_meta[key]
        for row in rows_sorted:
            row_key = str(row.get("candidate_id") or row.get("url") or "")
            if not row_key:
                continue
            published_dt = _parse_published(row.get("published_at"), tz)
            window_status = "in_window"
            if published_dt is None:
                window_status = "undated"
                stats["undated"] += 1
            elif not (started <= published_dt < ended):
                stats["out_of_window"] += 1
                continue

            url = str(row.get("url") or "")
            lane = str(row.get("source") or "unknown").lower()
            title = security.sanitize_signal_text(str(row.get("title") or ""))
            summary = security.sanitize_signal_text(str(row.get("summary") or ""))
            signal_id = "sig_" + hashlib.sha1(
                f"{entity_id}|{row_key}".encode("utf-8")).hexdigest()[:24]
            engagement = row.get("engagement") if isinstance(row.get("engagement"), dict) else {}
            records.append({
                "signal_id": signal_id,
                "entity_id": entity_id,
                "run_id": run_id,
                "query": query_label,
                "lane": lane,
                "family": family_of(lane, url),
                "title": title[:300],
                "url": url,
                "summary": summary[:400],
                "published_at": str(row.get("published_at") or "") or None,
                "observed_at": observed,
                "cluster_key": meta["cluster_key"],
                "cluster_title": meta["cluster_title"][:300],
                "cluster_sources": meta["cluster_sources"],
                "engagement": engagement,
                "engagement_total": _engagement_total(engagement),
                "relevance": float(row.get("relevance_score") or 0.0),
                "signal_status": _normalize_status(verdicts.get(row_key), url, entity_domain),
                "window_status": window_status,
                "first_seen_run": run_id,
                "last_seen_run": run_id,
            })
    stats["signals"] = len(records)
    return records, stats


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

def _runs_used(store: Any, window: dict) -> int:
    if store is None or not hasattr(store, "signal_runs_since"):
        return 0
    try:
        return int(store.signal_runs_since(window.get("start")) or 0)
    except Exception:
        return 0


def _coverage(status_row: dict, cfg: dict, lanes: list, window: dict) -> dict:
    return {
        "provider": "last30days",
        "configured": bool(status_row.get("configured")),
        "reason": status_row.get("reason"),
        # Never publish a local engine path in the public bundle.
        "schema_version": PINNED_SCHEMA_VERSION,
        "lanes_requested": lanes,
        "window": {"start": window.get("start"), "end": window.get("end")},
    }


def collect(
    candidates: list,
    window: dict,
    config: dict,
    budget: Any,
    store: Any = None,
    run_id: str = "",
) -> dict:
    """Run the engine for each candidate. Returns rows; never writes entities."""
    cfg = _settings(config)
    lanes = list(cfg.get("lanes") or DEFAULT_LANES)
    st = status(config)
    coverage = _coverage(st, cfg, lanes, window)
    result = {
        "status": st,
        "signals": [],
        "pending": [],
        "runs": [],
        "errors": [],
        "coverage": coverage,
    }
    if not st.get("configured"):
        return result

    modes = list(cfg.get("modes") or DEFAULT_MODES)
    if str(window.get("mode")) not in modes:
        coverage["skipped"] = "mode_not_enabled"
        return result

    cap = int((cfg.get("budget") or {}).get("max_runs_per_period", 20))
    used = _runs_used(store, window)
    if used >= cap:
        coverage["blocked"] = "max_runs_per_period"
        result["errors"].append({"source": "last30days", "reason": "budget_exceeded",
                                 "message": f"run cap reached ({used}/{cap})"})
        return result

    clean_home = bool((cfg.get("isolation") or {}).get("clean_home", True))
    home = tempfile.mkdtemp(prefix="radar-l30-") if clean_home else os.path.expanduser("~")
    try:
        if (cfg.get("isolation") or {}).get("assert_lanes", True) and \
                (cfg.get("isolation") or {}).get("diagnose", True):
            diag, err = diagnose(config, home)
            if err:
                coverage["blocked"] = err.get("reason", "preflight_failed")
                result["errors"].append({"source": "last30days", "reason": "preflight_failed",
                                         "message": err.get("message", "")})
                return result
            leaks = isolation_violations(diag)
            if leaks:
                coverage["blocked"] = "isolation_violation"
                coverage["violations"] = leaks
                result["errors"].append({
                    "source": "last30days", "reason": "permission_denied",
                    "message": f"credentials/cookies present under isolated env: {sorted(leaks)}",
                })
                return result

        for candidate in candidates[:int(cfg.get("max_entities_per_run", 5))]:
            plan = build_plan(candidate, config)
            reservation = None
            try:
                reservation = budget.authorize(
                    "signals", "subprocess",
                    {"requests": max(1, len(plan.get("subqueries") or [])), "cost_usd": 0.0},
                )
            except Exception as exc:
                result["errors"].append({"source": "last30days", "reason": "budget_exceeded",
                                         "message": str(exc)[:200]})
                coverage["blocked"] = "budget_exceeded"
                break

            payload, meta = _run_engine(candidate, plan, window, config, home)
            try:
                budget.settle(
                    reservation,
                    {"requests": max(1, len(plan.get("subqueries") or [])), "cost_usd": 0.0},
                    status="success" if payload else "failure",
                )
            except Exception:
                pass

            outcome = "ok"
            stats = {}
            records: list = []
            errors: list = []
            if payload is None:
                outcome = meta.get("reason", "engine_error")
                errors.append({"source": "last30days", "reason": outcome,
                               "message": meta.get("message", "")})
            else:
                violations = lane_violations(payload.get("source_status"), lanes)
                if violations:
                    outcome = "lane_violation"
                    errors.append({"source": "last30days", "reason": "permission_denied",
                                   "message": f"non-keyless lanes returned items: {violations}"})
                else:
                    try:
                        query_label = json.dumps(
                            [sq.get("label") for sq in plan.get("subqueries") or []],
                            ensure_ascii=False,
                        )
                        records, stats = normalize_export(
                            payload, candidate, window, config, run_id, query_label)
                        if not records:
                            outcome = "nothing_solid"
                    except SchemaDrift as exc:
                        outcome = "schema_drift"
                        errors.append({"source": "last30days", "reason": "schema_drift",
                                       "message": str(exc)})
                    except SignalParseError as exc:
                        outcome = "parse_failed"
                        errors.append({"source": "last30days", "reason": "parse_failed",
                                       "message": str(exc)})

            result["errors"].extend(errors)
            run_record = {
                "run_id": run_id,
                "entity_id": candidate.get("entity_id"),
                "query_label": ",".join(sq.get("label", "") for sq in plan.get("subqueries") or []),
                "schema_version": str((payload or {}).get("schema_version") or ""),
                "outcome": outcome,
                "source_status": json.dumps((payload or {}).get("source_status") or {}, ensure_ascii=False),
                "usage": json.dumps((payload or {}).get("usage") or {}, ensure_ascii=False),
                "cost_usd": 0.0,
                "started_at": models.utcnow_iso(),
                "finished_at": models.utcnow_iso(),
            }
            result["runs"].append(run_record)
            if store is not None and hasattr(store, "record_signal_run"):
                try:
                    store.record_signal_run(run_record)
                except Exception:
                    pass
            if records:
                result["signals"].extend(records)
            coverage.setdefault("entities", []).append({
                "entity_id": candidate.get("entity_id"),
                "name": candidate.get("name"),
                "outcome": outcome,
                "signals": len(records),
                **({"stats": stats} if stats else {}),
            })

    finally:
        if clean_home:
            shutil.rmtree(home, ignore_errors=True)

    outcomes: dict = {}
    for run in result["runs"]:
        outcomes[run["outcome"]] = outcomes.get(run["outcome"], 0) + 1
    coverage["outcomes"] = outcomes
    coverage["signals"] = len(result["signals"])
    coverage["entities_selected"] = len(candidates)
    if result["errors"]:
        coverage["status"] = "partial"
    else:
        coverage["status"] = "ok"
    return result
