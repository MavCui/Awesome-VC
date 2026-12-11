"""Durable private SQLite store (module A).

Responsibilities:
- entity / observation / event / evidence separation (design 6.1)
- strong-ID-only entity merge with nested non-destructive field merge
- source+native_id (or URL-hash) observation dedup; repeat delivery idempotent
- first-run baseline flag; incremental buckets:
    new_discoveries / major_updates / historical_backfills / pending
- half-open window enforcement: future-dated source data excluded;
  events older than window.start land in historical_backfills
- per-source cursors, run checkpoints, human corrections
The store itself is private data; it never lives inside the repo.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import models

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entities (
  entity_id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL,
  name TEXT NOT NULL,
  aliases TEXT NOT NULL DEFAULT '[]',
  official_domain TEXT,
  identifiers TEXT NOT NULL DEFAULT '{}',
  primary_industry TEXT,
  tags TEXT NOT NULL DEFAULT '[]',
  business_stage TEXT,
  anchor_source TEXT,
  status TEXT NOT NULL DEFAULT 'active',
  first_seen_at TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
  source_record_id TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  native_id TEXT,
  url TEXT NOT NULL,
  title TEXT,
  entity_id TEXT,
  source_updated_at TEXT,
  source_published_at TEXT,
  observed_at TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{}',
  evidence TEXT NOT NULL DEFAULT '[]',
  content_hash TEXT NOT NULL,
  first_seen_run TEXT,
  window_start TEXT,
  window_end TEXT
);
CREATE TABLE IF NOT EXISTS events (
  canonical_event_id TEXT PRIMARY KEY,
  entity_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  occurred_at TEXT,
  occurred_precision TEXT,
  announcement_at TEXT,
  amount REAL,
  currency TEXT,
  status TEXT,
  linked_observations TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cursors (
  source TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checkpoints (
  run_id TEXT PRIMARY KEY,
  state TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS corrections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_id TEXT NOT NULL,
  patch TEXT NOT NULL,
  reason TEXT NOT NULL,
  applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entity_anchors (
  entity_id TEXT NOT NULL,
  anchor TEXT NOT NULL,
  PRIMARY KEY (entity_id, anchor)
);
CREATE TABLE IF NOT EXISTS pending_review (
  pending_id TEXT PRIMARY KEY,
  reason TEXT NOT NULL,
  record TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signals (
  signal_id TEXT PRIMARY KEY,
  entity_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  query TEXT NOT NULL DEFAULT '',
  lane TEXT NOT NULL,
  family TEXT NOT NULL,
  title TEXT NOT NULL,
  url TEXT,
  summary TEXT,
  published_at TEXT,
  observed_at TEXT NOT NULL,
  cluster_key TEXT,
  cluster_title TEXT,
  cluster_sources TEXT NOT NULL DEFAULT '[]',
  engagement TEXT NOT NULL DEFAULT '{}',
  engagement_total REAL NOT NULL DEFAULT 0,
  relevance REAL NOT NULL DEFAULT 0,
  signal_status TEXT NOT NULL DEFAULT 'unknown',
  window_status TEXT NOT NULL DEFAULT 'in_window',
  first_seen_run TEXT NOT NULL,
  last_seen_run TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS signals_entity ON signals(entity_id, published_at DESC);
CREATE INDEX IF NOT EXISTS signals_cluster ON signals(entity_id, cluster_key);
CREATE TABLE IF NOT EXISTS signal_pending (
  signal_id TEXT PRIMARY KEY,
  reason TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signal_runs (
  run_id TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  query_label TEXT NOT NULL DEFAULT '',
  schema_version TEXT,
  outcome TEXT NOT NULL,
  source_status TEXT NOT NULL DEFAULT '{}',
  usage TEXT NOT NULL DEFAULT '{}',
  cost_usd REAL NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  PRIMARY KEY (run_id, entity_id, query_label)
);
"""


class RadarStore:
    def __init__(self, path: str):
        from .security import ensure_private_path
        p = ensure_private_path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.path = str(p)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(_SCHEMA)
        self.conn.commit()

    # ------------------------------------------------------------------
    # low-level helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _parse_dt(value):
        """Parse RFC3339 string to aware datetime in UTC; naive = UTC."""
        if not value:
            return None
        dt = models.parse_dt(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    @staticmethod
    def _dt_utc_iso(dt):
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

    def _save_pending(self, sr_id: str, reason: str, record: dict) -> str:
        pid = "pend_" + models.hashlib.sha1(sr_id.encode()).hexdigest()[:20]
        self.conn.execute(
            "INSERT OR REPLACE INTO pending_review (pending_id, reason, record, created_at)"
            " VALUES (?,?,?,?)",
            (pid, reason, json.dumps(record), models.utcnow_iso()),
        )
        return pid

    def _load_pending(self) -> list:
        rows = self.conn.execute(
            "SELECT * FROM pending_review ORDER BY created_at").fetchall()
        out = []
        for r in rows:
            rec = json.loads(r["record"])
            out.append({"pending_id": r["pending_id"], "reason": r["reason"], **rec})
        return out

    @staticmethod
    @staticmethod
    def _source_record_id(obs: dict) -> str:
        if obs.get("native_id"):
            return f"{obs['source']}|{obs['native_id']}"
        basis = obs.get("canonical_url") or obs["url"]
        return f"{obs['source']}|url:{models.hashlib.sha1(basis.encode()).hexdigest()[:24]}"

    @staticmethod
    def _all_anchors(obs: dict) -> list:
        """Canonical strong anchors only (doi/arxiv/github/domain).
        Non-canonical identifiers (e.g. hn) are observation identity, never
        cross-source canonical project identity."""
        ids = obs.get("identifiers") or {}
        out = []
        for key in models.ANCHOR_KEYS:
            val = ids.get(key)
            if val:
                out.append(f"{key}:{str(val).strip().lower()}")
        return out

    def _resolve_entity(self, anchors: list) -> tuple[str | None, str | None]:
        """Return (entity_id, anchor_used). Matches existing entities sharing ANY
        strong anchor. None when no shared anchor; ambiguous when >1."""
        if not anchors:
            return None, None
        q = ",".join("?" * len(anchors))
        rows = self.conn.execute(
            f"SELECT DISTINCT entity_id FROM entity_anchors WHERE anchor IN ({q})",
            anchors,
        ).fetchall()
        ids = [r["entity_id"] for r in rows]
        if len(ids) == 1:
            return ids[0], anchors[0]
        if len(ids) > 1:
            return None, "ambiguous"
        return None, None

    def _add_anchors(self, entity_id: str, anchors: list) -> None:
        for a in anchors:
            self.conn.execute(
                "INSERT OR IGNORE INTO entity_anchors (entity_id, anchor) VALUES (?, ?)",
                (entity_id, a),
            )

    def _get_observation(self, sr_id: str):
        row = self.conn.execute(
            "SELECT * FROM observations WHERE source_record_id=?", (sr_id,)).fetchone()
        return dict(row) if row else None

    def _get_entity(self, eid: str):
        row = self.conn.execute(
            "SELECT * FROM entities WHERE entity_id=?", (eid,)).fetchone()
        return dict(row) if row else None

    def _entity_events(self, eid: str) -> list:
        rows = self.conn.execute(
            "SELECT * FROM events WHERE entity_id=? ORDER BY occurred_at", (eid,)).fetchall()
        out = []
        for r in rows:
            out.append({
                "canonical_event_id": r["canonical_event_id"],
                "event_type": r["event_type"],
                "occurred_at": r["occurred_at"],
                "occurred_precision": r["occurred_precision"],
                "amount": r["amount"],
                "currency": r["currency"],
                "status": r["status"],
                "linked_observations": json.loads(r["linked_observations"]),
            })
        return out

    def _entity_evidence(self, eid: str) -> list:
        rows = self.conn.execute(
            "SELECT evidence FROM observations WHERE entity_id=?", (eid,)).fetchall()
        merged: list = []
        for r in rows:
            for ev in json.loads(r["evidence"]):
                if ev not in merged:
                    merged.append(ev)
        return merged

    def research_observations(self, entity_id: str, end: str, limit: int = 20) -> list:
        """Bounded evidence for an already resolved entity, as of the cutoff.

        Use the store's identity, not a second name/anchor merge. Neither a
        future publication nor a future version belongs in this snapshot.
        """
        cutoff = self._parse_dt(end)
        rows = self.conn.execute(
            "SELECT * FROM observations WHERE entity_id=?"
            " AND (source_published_at IS NULL OR source_published_at < ?)"
            " AND (source_updated_at IS NULL OR source_updated_at < ?)"
            " AND (source_published_at IS NOT NULL OR source_updated_at IS NOT NULL)"
            " ORDER BY COALESCE(source_updated_at, source_published_at) DESC, source_record_id LIMIT ?",
            (entity_id, self._dt_utc_iso(cutoff), self._dt_utc_iso(cutoff), limit),
        ).fetchall()
        ent = self._get_entity(entity_id)
        if not ent:
            return []
        return [{
            "entity_id": entity_id, "source": r["source"], "native_id": r["native_id"],
            "url": r["url"], "title": r["title"], "entity_type": ent["entity_type"],
            "entity_name": ent["name"], "primary_industry": ent["primary_industry"],
            "business_stage": ent["business_stage"],
            "source_published": r["source_published_at"], "source_updated": r["source_updated_at"],
            "observed_at": r["observed_at"], "identifiers": json.loads(ent["identifiers"]),
            "evidence": json.loads(r["evidence"]), "payload": json.loads(r["payload"]),
        } for r in rows]

    def _entity_summary(self, row: dict, bucket_reason: str, pending_review=None) -> dict:
        return {
            "entity_id": row["entity_id"],
            "entity_type": row["entity_type"],
            "name": row["name"],
            "primary_industry": row["primary_industry"],
            "tags": json.loads(row["tags"]),
            "canonical_url": (json.loads(row["identifiers"]).get("canonical_url")),
            "first_seen_at": row["first_seen_at"],
            "events": self._entity_events(row["entity_id"]),
            "evidence": self._entity_evidence(row["entity_id"]),
            "bucket_reason": bucket_reason,
            "pending_review": list(pending_review or []),
        }

    # ------------------------------------------------------------------
    # main ingestion
    # ------------------------------------------------------------------
    def process(self, observations: list, window: dict) -> dict:
        baseline = self.conn.execute("SELECT COUNT(*) c FROM entities").fetchone()["c"] == 0
        new_discoveries: list = []
        major_updates: list = []
        backfills: list = []
        pending: list = []
        now = models.utcnow_iso()
        touched_entities: dict = {}
        # Pre-parse window bounds in UTC for timezone-safe comparison.
        w_end = self._parse_dt(window["end"])
        w_start = self._parse_dt(window["start"])

        for raw in observations:
            obs = models.normalize_observation(raw)
            # Either dated source field can disqualify a future observation.
            su = self._parse_dt(obs.get("source_updated"))
            sp = self._parse_dt(obs.get("source_published"))
            if w_end and any(d is not None and d >= w_end for d in (su, sp)):
                continue
            sr_id = self._source_record_id(obs)
            existing = self._get_observation(sr_id)
            ch = models.content_hash(obs)
            if existing and existing["content_hash"] == ch:
                continue  # idempotent repeat delivery: no-op
            anchors = self._all_anchors(obs)
            is_new_observation = existing is None

            if not anchors:
                rec = {"title": obs["title"], "source_record_id": sr_id,
                       "note": "no confirmed identifier anchor (doi/arxiv/github/domain)",
                       "entity_id": None}
                self._save_pending(sr_id, "ambiguous_identity", rec)
                self._save_observation(obs, sr_id, ch, None, window, now)
                continue

            eid, anchor_status = self._resolve_entity(anchors)
            if anchor_status == "ambiguous":
                rec = {"title": obs["title"], "source_record_id": sr_id,
                       "note": "observation anchors to multiple existing entities",
                       "entity_id": None}
                self._save_pending(sr_id, "ambiguous_anchor_conflict", rec)
                self._save_observation(obs, sr_id, ch, None, window, now)
                continue

            if eid is None:
                primary = models.strong_anchor(obs)
                if primary is None:
                    raise ValueError("no canonical anchor — no-anchor observations must be pending")
                eid = models.entity_id_for(obs["entity_type"], primary)
                entity = self._insert_entity(eid, obs, now)
                self._add_anchors(eid, anchors)
                touched_entities[eid] = "new_entity"
            else:
                entity = self._get_entity(eid)
                self._merge_entity(entity, obs)
                self._add_anchors(eid, anchors)

            self._save_observation(obs, sr_id, ch, eid, window, now)

            # Canonical events from payload (cross-source dedup).
            for ev in obs.get("payload", {}).get("events", []):
                cev_id = models.canonical_event_id(eid, ev)
                row = self.conn.execute(
                    "SELECT 1 FROM events WHERE canonical_event_id=?", (cev_id,)).fetchone()
                if row:
                    continue  # event idempotence: repeated write is a no-op
                self._insert_event(cev_id, eid, ev, sr_id, now)
                occurred = self._parse_dt(ev.get("occurred_at"))
                if occurred and w_start and occurred < w_start:
                    backfills.append({
                        "kind": "event",
                        "entity_id": eid,
                        "title": obs["title"],
                        "event_type": ev.get("event_type"),
                        "occurred_at": ev.get("occurred_at"),
                        "source": obs["source"],
                    })
                elif touched_entities.get(eid) != "new_entity":
                    touched_entities[eid] = "new_event"

            # Source-published backfill (long-ago signal seen for the first time).
            if sp and w_start and sp < w_start and touched_entities.get(eid) == "new_entity":
                backfills.append({
                    "kind": "observation",
                    "entity_id": eid,
                    "title": obs["title"],
                    "event_type": None,
                    "occurred_at": obs["source_published"],
                    "source": obs["source"],
                })

            if is_new_observation and touched_entities.get(eid) not in (None, "new_entity", "new_event"):
                touched_entities[eid] = "source_advanced"

        for eid, reason in touched_entities.items():
            row = self._get_entity(eid)
            if reason == "new_entity":
                new_discoveries.append(self._entity_summary(row, "new_entity"))
            else:
                major_updates.append(self._entity_summary(row, reason))

        self.conn.commit()
        return {
            "baseline": baseline,
            "new_discoveries": new_discoveries,
            "major_updates": major_updates,
            "historical_backfills": backfills,
            "pending": self._load_pending(),
        }

    def _insert_entity(self, eid: str, obs: dict, now: str) -> dict:
        ids = dict(obs.get("identifiers") or {})
        self.conn.execute(
            "INSERT INTO entities (entity_id, entity_type, name, aliases, official_domain,"
            " identifiers, primary_industry, tags, anchor_source, status, first_seen_at,"
            " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, obs["entity_type"], obs["title"], json.dumps([]),
             ids.get("domain"), json.dumps(ids), obs.get("primary_industry"),
             json.dumps(list(obs.get("tags") or [])), obs["source"], "active",
             obs["observed_at"], now, now),
        )
        return self._get_entity(eid)

    def _merge_entity(self, entity: dict, obs: dict) -> None:
        """Nested, non-destructive merge: identifiers fill missing keys,
        tags/aliases union, scalars never overwritten."""
        ids = models.deep_merge(json.loads(entity["identifiers"]), obs.get("identifiers") or {})
        tags = sorted(set(json.loads(entity["tags"])) | set(obs.get("tags") or []))
        aliases = sorted(set(json.loads(entity["aliases"])) | {obs["title"]})
        self.conn.execute(
            "UPDATE entities SET identifiers=?, tags=?, aliases=?, updated_at=? WHERE entity_id=?",
            (json.dumps(ids), json.dumps(tags), json.dumps(aliases),
             models.utcnow_iso(), entity["entity_id"]),
        )

    def _save_observation(self, obs, sr_id, ch, eid, window, now) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO observations (source_record_id, source, native_id, url,"
            " title, entity_id, source_updated_at, source_published_at, observed_at, payload,"
            " evidence, content_hash, first_seen_run, window_start, window_end)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sr_id, obs["source"], obs.get("native_id"), obs["url"], obs["title"], eid,
             obs.get("source_updated"), obs.get("source_published"), obs["observed_at"],
             json.dumps(obs.get("payload") or {}), json.dumps(obs["evidence"]), ch,
             now, window["start"], window["end"]),
        )

    def _insert_event(self, cev_id, eid, ev, sr_id, now) -> None:
        self.conn.execute(
            "INSERT INTO events (canonical_event_id, entity_id, event_type, occurred_at,"
            " occurred_precision, announcement_at, amount, currency, status,"
            " linked_observations, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (cev_id, eid, ev.get("event_type"), ev.get("occurred_at"),
             ev.get("occurred_precision", "day"), ev.get("announced_at"),
             ev.get("amount"), ev.get("currency"), ev.get("status", "reported_unverified"),
             json.dumps([sr_id]), now),
        )

    # ------------------------------------------------------------------
    # cursors / checkpoints / corrections / queries
    # ------------------------------------------------------------------
    def cursors(self) -> dict:
        rows = self.conn.execute("SELECT source, value FROM cursors").fetchall()
        return {r["source"]: json.loads(r["value"]) for r in rows}

    def set_cursor(self, source: str, value: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO cursors (source, value, updated_at) VALUES (?,?,?)",
            (source, json.dumps(value), models.utcnow_iso()),
        )
        self.conn.commit()

    def checkpoint(self, run_id: str, state: dict) -> None:
        now = models.utcnow_iso()
        self.conn.execute(
            "INSERT OR REPLACE INTO checkpoints (run_id, state, created_at, updated_at)"
            " VALUES (?,?,COALESCE((SELECT created_at FROM checkpoints WHERE run_id=?),?),?)",
            (run_id, json.dumps(state), run_id, now, now),
        )
        self.conn.commit()

    def load_checkpoint(self, run_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT state FROM checkpoints WHERE run_id=?", (run_id,)).fetchone()
        return json.loads(row["state"]) if row else None

    def correct(self, entity_id: str, patch: dict, reason: str) -> None:
        """Human correction through a whitelist; non-destructive, audited."""
        allowed = {"primary_industry", "tags", "aliases", "business_stage"}
        unknown = set(patch) - allowed
        if unknown:
            raise ValueError(f"correction fields not allowed: {sorted(unknown)}")
        row = self.conn.execute(
            "SELECT * FROM entities WHERE entity_id=?", (entity_id,)).fetchone()
        if not row:
            raise ValueError(f"unknown entity_id: {entity_id}")
        fields = {k: v for k, v in patch.items() if k in allowed}
        sets, args = [], []
        for k, v in fields.items():
            sets.append(f"{k}=?")
            args.append(json.dumps(v) if isinstance(v, (list, dict)) else v)
        sets.append("updated_at=?")
        args.append(models.utcnow_iso())
        args.append(entity_id)
        self.conn.execute(f"UPDATE entities SET {', '.join(sets)} WHERE entity_id=?", args)
        self.conn.execute(
            "INSERT INTO corrections (entity_id, patch, reason, applied_at) VALUES (?,?,?,?)",
            (entity_id, json.dumps(patch), reason, models.utcnow_iso()),
        )
        self.conn.commit()

    def entities(self, window: dict | None = None) -> list:
        if window:
            # Compare in UTC ISO strings to avoid timezone offset string bugs.
            start_utc = self._dt_utc_iso(self._parse_dt(window["start"]))
            end_utc = self._dt_utc_iso(self._parse_dt(window["end"]))
            rows = self.conn.execute(
                "SELECT * FROM entities WHERE first_seen_at >= ? AND first_seen_at < ?"
                " ORDER BY first_seen_at", (start_utc, end_utc)).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM entities ORDER BY first_seen_at").fetchall()
        return [self._entity_summary(dict(r), "query") for r in rows]

    def close(self) -> None:
        self.conn.commit()
        self.conn.close()

    # ------------------------------------------------------------------
    # external signal layer (attach-only; never creates entities)
    # ------------------------------------------------------------------
    def get_entity(self, entity_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM entities WHERE entity_id=?", (entity_id,)).fetchone()
        return self._entity_summary(dict(row), "lookup") if row else None

    @staticmethod
    def _status_rank(status: str) -> int:
        return {"contradicted": 3, "confirmed": 2, "unknown": 1}.get(str(status), 0)

    def attach_signals(self, records: list) -> dict:
        """Idempotent upsert keyed on signal_id.

        Re-delivery updates ``last_seen_run`` and monotonic counters only;
        it never overwrites the first-seen identity or downgrades a status.
        """
        now = models.utcnow_iso()
        stats = {"inserted": 0, "updated": 0, "skipped": 0}
        for rec in records:
            sid = str(rec.get("signal_id") or "")
            eid = str(rec.get("entity_id") or "")
            if not sid or not eid:
                stats["skipped"] += 1
                continue
            row = self.conn.execute(
                "SELECT engagement_total, relevance, signal_status FROM signals"
                " WHERE signal_id=?", (sid,)).fetchone()
            if row is None:
                self.conn.execute(
                    "INSERT INTO signals (signal_id, entity_id, run_id, query, lane, family,"
                    " title, url, summary, published_at, observed_at, cluster_key, cluster_title,"
                    " cluster_sources, engagement, engagement_total, relevance, signal_status,"
                    " window_status, first_seen_run, last_seen_run, created_at, updated_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (sid, eid, str(rec.get("run_id") or ""), str(rec.get("query") or ""),
                     str(rec.get("lane") or "unknown"), str(rec.get("family") or "other"),
                     str(rec.get("title") or ""), rec.get("url"), rec.get("summary"),
                     rec.get("published_at"), str(rec.get("observed_at") or now),
                     rec.get("cluster_key"), rec.get("cluster_title"),
                     json.dumps(rec.get("cluster_sources") or [], ensure_ascii=False),
                     json.dumps(rec.get("engagement") or {}, ensure_ascii=False),
                     float(rec.get("engagement_total") or 0.0),
                     float(rec.get("relevance") or 0.0),
                     str(rec.get("signal_status") or "unknown"),
                     str(rec.get("window_status") or "in_window"),
                     str(rec.get("first_seen_run") or rec.get("run_id") or ""),
                     str(rec.get("last_seen_run") or rec.get("run_id") or ""),
                     now, now),
                )
                stats["inserted"] += 1
            else:
                total = max(float(row["engagement_total"] or 0.0),
                            float(rec.get("engagement_total") or 0.0))
                relevance = max(float(row["relevance"] or 0.0),
                                float(rec.get("relevance") or 0.0))
                status = str(rec.get("signal_status") or "unknown")
                if self._status_rank(status) < self._status_rank(row["signal_status"]):
                    status = row["signal_status"]
                self.conn.execute(
                    "UPDATE signals SET last_seen_run=?, engagement=?, engagement_total=?,"
                    " relevance=?, signal_status=?, updated_at=? WHERE signal_id=?",
                    (str(rec.get("last_seen_run") or rec.get("run_id") or ""),
                     json.dumps(rec.get("engagement") or {}, ensure_ascii=False),
                     total, relevance, status, now, sid),
                )
                stats["updated"] += 1
        self.conn.commit()
        return stats

    def signals_by_entity(self, entity_ids: list, max_clusters: int = 3,
                          max_items: int = 3) -> dict:
        """Group stored signals per entity, ordered by cluster attention then date."""
        ids = [str(e) for e in dict.fromkeys(entity_ids or []) if e]
        if not ids:
            return {}
        q = ",".join("?" * len(ids))
        rows = self.conn.execute(
            f"SELECT * FROM signals WHERE entity_id IN ({q})"
            " ORDER BY published_at DESC, signal_id", ids).fetchall()
        groups: dict = {}
        for row in rows:
            eid = row["entity_id"]
            key = row["cluster_key"] or row["signal_id"]
            group = groups.setdefault((eid, key), {
                "cluster_key": key,
                "title": row["cluster_title"] or row["title"],
                "sources": json.loads(row["cluster_sources"] or "[]"),
                "engagement_total": float(row["engagement_total"] or 0.0),
                "published_at": row["published_at"],
                "status": row["signal_status"],
                "items": [],
            })
            group["engagement_total"] = max(
                group["engagement_total"], float(row["engagement_total"] or 0.0))
            if group["published_at"] and row["published_at"]:
                group["published_at"] = max(group["published_at"], row["published_at"])
            elif row["published_at"]:
                group["published_at"] = row["published_at"]
            if self._status_rank(row["signal_status"]) > self._status_rank(group["status"]):
                group["status"] = row["signal_status"]
            group["items"].append({
                "lane": row["lane"],
                "title": row["title"],
                "url": row["url"],
                "summary": row["summary"],
                "published_at": row["published_at"],
                "relevance": float(row["relevance"] or 0.0),
                "status": row["signal_status"],
            })
        out: dict = {}
        for (eid, _key), group in groups.items():
            group["items"] = group["items"][:max(1, max_items)]
            out.setdefault(eid, []).append(group)
        for eid, clusters in out.items():
            clusters.sort(key=lambda c: (-c["engagement_total"], str(c["published_at"] or ""), c["cluster_key"]))
            out[eid] = clusters[:max(1, max_clusters)]
        return out

    def save_signal_pending(self, signal_id: str, reason: str, payload: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO signal_pending (signal_id, reason, payload, created_at)"
            " VALUES (?,?,?,?)",
            (signal_id, reason, json.dumps(payload, ensure_ascii=False),
             models.utcnow_iso()),
        )
        self.conn.commit()

    def load_signal_pending(self) -> list:
        rows = self.conn.execute(
            "SELECT * FROM signal_pending ORDER BY created_at").fetchall()
        return [{"signal_id": r["signal_id"], "reason": r["reason"],
                 "payload": json.loads(r["payload"]), "created_at": r["created_at"]}
                for r in rows]

    def record_signal_run(self, run: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO signal_runs (run_id, entity_id, query_label,"
            " schema_version, outcome, source_status, usage, cost_usd, started_at, finished_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (str(run.get("run_id") or ""), str(run.get("entity_id") or ""),
             str(run.get("query_label") or ""), run.get("schema_version"),
             str(run.get("outcome") or "error"),
             str(run.get("source_status") or "{}"), str(run.get("usage") or "{}"),
             float(run.get("cost_usd") or 0.0), str(run.get("started_at") or ""),
             run.get("finished_at")),
        )
        self.conn.commit()

    def signal_runs_since(self, start_iso: str) -> int:
        start = self._parse_dt(start_iso)
        rows = self.conn.execute("SELECT started_at FROM signal_runs").fetchall()
        count = 0
        for row in rows:
            try:
                if self._parse_dt(row["started_at"]) >= start:
                    count += 1
            except Exception:
                continue
        return count

    def signal_summary(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) c FROM signals").fetchone()["c"]
        entities = self.conn.execute(
            "SELECT COUNT(DISTINCT entity_id) c FROM signals").fetchone()["c"]
        clusters = self.conn.execute(
            "SELECT COUNT(DISTINCT entity_id || '|' || COALESCE(cluster_key, signal_id)) c"
            " FROM signals").fetchone()["c"]
        pending = self.conn.execute(
            "SELECT COUNT(*) c FROM signal_pending").fetchone()["c"]
        runs = self.conn.execute("SELECT COUNT(*) c FROM signal_runs").fetchone()["c"]
        outcomes = {
            r["outcome"]: r["c"] for r in self.conn.execute(
                "SELECT outcome, COUNT(*) c FROM signal_runs GROUP BY outcome").fetchall()
        }
        return {
            "signals": int(total),
            "entities": int(entities),
            "clusters": int(clusters),
            "pending": int(pending),
            "runs": int(runs),
            "outcomes": outcomes,
        }
