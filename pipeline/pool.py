#!/usr/bin/env python3
"""candidate pool store — append-only JSONL ledger.

Shared by vc-ph-snapshot, vc-yc-batch and vc-company-enrich so every source
lands on one row per company (domain-keyed), exactly like Scout's identity
model: a company seen via PH and via the YC batch is one record with two
sources of corroboration, not two leads.

Usage:
    from pool import Pool
    pool = Pool("data/candidates/candidates.jsonl")
    record = pool.upsert({...})   # merges by domain key, keeps status history
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Iterable
from urllib.parse import urlparse

_DOMAIN_PREFIX_RE = re.compile(r"^www\d*\.")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalized_domain(url_or_domain: str) -> str | None:
    """aisdr.com from https://www.aisdr.com/..., lowercased, no path."""
    if not url_or_domain:
        return None
    v = url_or_domain.strip()
    if "://" not in v:
        v = "https://" + v
    host = urlparse(v).netloc.lower().split(":")[0]
    host = _DOMAIN_PREFIX_RE.sub("", host)
    if not host or "." not in host:
        return None
    # producthunt.com redirect URLs are not a company domain
    if host.endswith("producthunt.com"):
        return None
    return host


def domain_id(domain: str | None, name: str = "") -> str:
    if domain:
        return "co_" + hashlib.sha1(domain.encode()).hexdigest()[:12]
    return "manual_" + hashlib.sha1(name.strip().lower().encode()).hexdigest()[:12]


class Pool:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)

    def _load(self) -> list[dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        rows = []
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows

    def _write_all(self, rows: Iterable[dict[str, Any]]) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)

    def get_by_domain(self) -> dict[str, dict[str, Any]]:
        return {r["domain"]: r for r in self._load() if r.get("domain")}

    def upsert_many(self, candidates: list[dict[str, Any]]) -> tuple[int, int]:
        """Return (new_count, updated_count). Merges by normalized domain."""
        rows = self._load()
        index = {r["id"]: i for i, r in enumerate(rows)}
        new_n = upd_n = 0
        now = utc_now_iso()
        for c in candidates:
            domain = c.get("domain") or normalized_domain(c.get("website", ""))
            if domain:
                c["domain"] = domain
            cid = c.get("id") or domain_id(domain, c.get("name", ""))
            c["id"] = cid
            if cid in index:
                i = index[cid]
                merged = {**rows[i], **c}
                # protect immutable provenance
                merged["discovered_at"] = rows[i].get("discovered_at", c.get("discovered_at", now))
                merged["status"] = rows[i].get("status", "sourced")
                hist = list(rows[i].get("status_history", []))
                merged["status_history"] = hist
                merged["updated_at"] = now
                # merge categories / sources of corroboration
                cats = list(dict.fromkeys(rows[i].get("categories", []) + c.get("categories", [])))
                merged["categories"] = cats
                rows[i] = merged
                upd_n += 1
            else:
                c.setdefault("discovered_at", now)
                c["updated_at"] = now
                c.setdefault("status", "sourced")
                c.setdefault("status_history", [{"status": c["status"], "at": c["discovered_at"]}])
                rows.append(c)
                index[cid] = len(rows) - 1
                new_n += 1
        self._write_all(rows)
        return new_n, upd_n

    def transition(self, cid: str, new_status: str, note: str = "") -> bool:
        rows = self._load()
        for r in rows:
            if r["id"] == cid and r.get("status") != new_status:
                r["status"] = new_status
                r.setdefault("status_history", []).append(
                    {"status": new_status, "at": utc_now_iso(), "note": note}
                )
                r["updated_at"] = utc_now_iso()
                self._write_all(rows)
                return True
        return False
