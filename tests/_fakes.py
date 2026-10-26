"""Deterministic test doubles for module C unit tests.

These implement the frozen A/B contract surface IN MEMORY so C's CLI/runner/report
logic can be exercised without network and without touching A/B-owned source
files. The final runtime uses the real modules; this package is only a test seam.
"""

from __future__ import annotations

import os
import re
from datetime import date, timedelta

DEFAULT_CFG = {
    "mode": "offline",
    "timezone": "Asia/Shanghai",
    "lookback_days": 3,
    "store": {"path": "~/.local/share/awesome-vc/radar.sqlite3"},
    "security": {"timeout": 20, "max_bytes": 2000000,
                 "user_agent": "awesome-vc-radar/0.1", "allow_private": False},
    "sources": {"default_enabled": False,
                "per_source": {"fixture": {"enabled": True, "status": "implemented"}}},
    "research": {"search_provider": "none", "llm_provider": "none", "llm_model": None},
    "output": {"dir": "~/.local/share/awesome-vc/out"},
    "budget": {
        "soft_pct": 80,
        "hold_stages": ["L1", "L2"],
        "daily": {"requests": 500, "input_tokens": 0, "output_tokens": 0,
                  "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 1.0},
        "weekly": {"requests": 2000, "input_tokens": 0, "output_tokens": 0,
                   "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 5.0},
        "prices": {
            "search": {"usd_per_request": None},
            "fetch": {"usd_per_request": 0.0},
            "model": {"input_per_1m_tokens": None, "output_per_1m_tokens": None,
                      "cache_read_per_1m_tokens": None, "cache_write_per_1m_tokens": None},
        },
    },
}


def make_window(mode, as_of, tz="Asia/Shanghai", lookback=3):
    d = date.fromisoformat(as_of)
    span = 1 if mode == "daily" else 7
    return {
        "mode": mode,
        "as_of": as_of,
        "timezone": tz,
        "start": (d - timedelta(days=span)).isoformat(),
        "end": d.isoformat(),
        "lookback_start": (d - timedelta(days=lookback)).isoformat(),
    }


class FakeBudget:
    def __init__(self, cfg, period="daily"):
        self.cfg = cfg
        self.period = period
        self.used = {"requests": 0}

    def authorize(self, stage, operation, estimated=None):
        return "res-1"

    def settle(self, reservation, actual=None, status="success"):
        self.used.update(actual or {})

    def summary(self):
        return {
            "period": self.period,
            "used_requests": self.used.get("requests", 0),
            "soft_pct": (self.cfg.get("budget") or {}).get("soft_pct"),
        }


class FakeStore:
    # class-level persistence keyed by path, mirroring a real on-disk store
    _REGISTRY: dict = {}

    def __init__(self, path):
        self.path = str(path)
        state = FakeStore._REGISTRY.get(self.path)
        if state is None:
            state = {"seen": {}, "ckpt": {}, "cursors": {}, "ever": False, "keys": set()}
            FakeStore._REGISTRY[self.path] = state
        self._seen = state["seen"]
        self._ckpt = state["ckpt"]
        self._cursors = state["cursors"]
        self._ever = state["ever"]
        self._keys = state["keys"]

    def _commit(self):
        FakeStore._REGISTRY[self.path] = {
            "seen": self._seen, "ckpt": self._ckpt, "cursors": self._cursors,
            "ever": self._ever, "keys": self._keys,
        }

    def cursors(self):
        return dict(self._cursors)

    def set_cursor(self, source, value):
        self._cursors[source] = value
        self._commit()

    def process(self, observations, window):
        buckets = {"new_discoveries": [], "major_updates": [], "historical_backfills": []}
        pending = []
        for o in observations:
            key = (o["source"], o["native_id"])
            if key in self._keys:
                continue  # idempotent no-op: already delivered
            self._keys.add(key)
            b = (o.get("payload") or {}).get("bucket", "new")
            eid = o["native_id"]
            ent = {
                "entity_id": eid,
                "entity_type": o.get("entity_type", "company"),
                "name": o["title"],
                "primary_industry": o.get("primary_industry", "AI"),
                "tags": o.get("tags", []),
                "canonical_url": o.get("url"),
                "first_seen_at": o["observed_at"],
                "events": o.get("events", []),
                "evidence": o.get("evidence", []),
                "bucket_reason": b,
                "pending_review": [],
            }
            if b == "pending":
                pending.append({
                    "pending_id": eid, "reason": "ambiguous identity", "title": o["title"],
                    "source_record_id": f'{o["source"]}:{o["native_id"]}', "note": "",
                    "entity_id": eid,
                })
            elif b == "update":
                buckets["major_updates"].append(ent)
            elif b == "backfill":
                buckets["historical_backfills"].append(ent)
            else:
                buckets["new_discoveries"].append(ent)
            self._seen[eid] = ent
        baseline = not self._ever
        self._ever = True
        self._commit()
        return {"baseline": baseline, **buckets, "pending": pending}

    def checkpoint(self, run_id, state):
        self._ckpt[run_id] = state
        self._commit()

    def load_checkpoint(self, run_id):
        return self._ckpt.get(run_id)

    def correct(self, entity_id, patch, reason):
        if entity_id in self._seen:
            self._seen[entity_id].update(patch)
            self._commit()
        return {"entity_id": entity_id, "reason": reason}


REDACT_KEYS = {
    "contact", "contacts", "person", "people", "founder", "founders",
    "linkedin", "twitter", "bio", "token", "api_key", "apikey", "bearer",
    "secret", "password", "credentials",
}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def public_record(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            lk = str(k).lower()
            if lk in REDACT_KEYS or any(s in lk for s in ("token", "secret", "bearer", "api_key")):
                continue
            out[k] = public_record(v)
        return out
    if isinstance(obj, list):
        return [public_record(x) for x in obj]
    if isinstance(obj, str):
        return _EMAIL.sub("[contact hidden]", obj)
    return obj


def ensure_private_path(path, repo=None):
    rp = os.path.realpath(str(path))
    rr = os.path.realpath(str(repo or "."))
    if rp == rr or rp.startswith(rr + os.sep):
        raise ValueError(f"path must be outside repo: {path}")
    return path


def _obs(native_id, title, bucket, url="https://example.com", **extra):
    o = {
        "source": "fixture",
        "native_id": native_id,
        "url": url,
        "title": title,
        "entity_type": "company",
        "observed_at": "2026-10-25T10:00:00+08:00",
        "source_updated": "2026-10-25T09:00:00+08:00",
        "source_published": None,
        "canonical_url": None,
        "identifiers": {},
        "payload": {"bucket": bucket},
        "evidence": [{
            "url": url, "retrieved_at": "2026-10-25T10:00:00+08:00",
            "claim": f"{title} public claim", "status": "confirmed",
            "independence_group": "self",
        }],
    }
    o.update(extra)
    return o


def collect(cfg, window, cursors, budget):
    observations = [
        _obs("acme-1", "Acme Robotics", "new", "https://acme.example",
             payload={"bucket": "new", "founder": "Jane Doe", "email": "jane@example.com",
                      "product": "industrial arms"}),
        _obs("beta-2", "Beta Labs", "update", "https://beta.example"),
        _obs("old-3", "OldCo", "backfill", "https://old.example"),
        _obs("amb-4", "Ambiguous SA", "pending", "https://amb.example"),
    ]
    return {
        "observations": observations,
        "errors": [{"source": "arxiv", "reason": "rate_limited", "message": "HTTP 429"}],
        "sources": [
            {"source": "fixture", "family": "fixture", "status": "implemented",
             "endpoint": "local", "live_tested": False,
             "note": "offline deterministic sample"},
            {"source": "arxiv", "family": "paper", "status": "untested",
             "endpoint": "https://export.arxiv.org/api/query", "live_tested": False,
             "note": "live endpoint checked separately by module B"},
        ],
        "cursors": {"fixture": {"last_seen": "2026-10-25T09:00:00+08:00"}},
    }


def enrich(observations, cfg, budget):
    return {
        "results": [],
        "handoffs": [
            {"title": "Beta Labs", "reason": "needs bilingual China/global deep research",
             "source_record_id": "fixture:beta-2", "note": "manual"}
        ],
        "errors": [],
    }


class FakeConfig:
    @staticmethod
    def load_config(path):
        import copy
        return copy.deepcopy(DEFAULT_CFG)

    @staticmethod
    def default_config():
        import copy
        return copy.deepcopy(DEFAULT_CFG)


def build_collab():
    from types import SimpleNamespace
    return SimpleNamespace(
        config=FakeConfig,
        timewindows=SimpleNamespace(make_window=make_window),
        budget=SimpleNamespace(BudgetLedger=FakeBudget),
        security=SimpleNamespace(public_record=public_record, ensure_private_path=ensure_private_path),
        store=SimpleNamespace(RadarStore=FakeStore),
        sources=SimpleNamespace(collect=collect),
        research=SimpleNamespace(enrich=enrich),
    )
