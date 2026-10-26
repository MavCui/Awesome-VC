"""Record models, normalization and deterministic identity helpers (module A).

Everything here is pure, stdlib-only and offline-testable. No network,
no model judgement: keywords drive normalization, never verdicts.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

ENTITY_TYPES = ("company", "project", "paper", "dataset", "software")

# Evidence row contract (frozen): url, retrieved_at, claim, status,
# independence_group. Status vocabulary per frozen observation contract.
EVIDENCE_STATUSES = ("confirmed", "unknown", "contradicted")

# Failure / missing reason codes (design 6.3). Missing is never a negative.
FAILURE_REASONS = (
    "no_result",
    "unauthorized",
    "permission_denied",
    "rate_limited",
    "parse_failed",
    "timeout",
    "network_error",
)

# Strong identity anchors, in priority order. Display-name similarity alone is
# never a merge key.
ANCHOR_KEYS = ("doi", "arxiv", "github", "domain")

_REQUIRED_OBSERVATION = (
    "source",
    "url",
    "title",
    "entity_type",
    "observed_at",
    "evidence",
)

_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_TOKEN_RE = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|ghp_[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9._\-]{8,})")


def utcnow_iso() -> str:
    """Current instant as RFC3339 UTC ('Z'). Only for bookkeeping timestamps."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_dt(value) -> str | None:
    """Normalize a timestamp to RFC3339 UTC with offset.

    Accepts 'Z', offsets, and naive strings (naive treated as UTC).
    Returns None for None/'' (unknown timing is never invented).
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + "+00:00"


def parse_dt(value: str) -> datetime:
    """Parse an RFC3339-ish string into an aware datetime."""
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


def normalize_observation(record: dict) -> dict:
    """Validate and normalize one observation. Raises ValueError on contract
    violations. Source timing (source_updated/source_published) is preserved
    verbatim and never inferred from observed_at."""
    if not isinstance(record, dict):
        raise ValueError("observation must be a dict")
    missing = [f for f in _REQUIRED_OBSERVATION if record.get(f) in (None, "")]
    if missing:
        raise ValueError(f"observation missing required fields: {missing}")
    if record["entity_type"] not in ENTITY_TYPES:
        raise ValueError(f"unknown entity_type: {record['entity_type']!r}")

    evidence = record.get("evidence") or []
    if not isinstance(evidence, list):
        raise ValueError("evidence must be a list")
    for ev in evidence:
        for f in ("url", "retrieved_at", "claim", "status", "independence_group"):
            if ev.get(f) in (None, ""):
                raise ValueError(f"evidence row missing {f}: {ev!r}")
        if ev["status"] not in EVIDENCE_STATUSES:
            raise ValueError(f"unknown evidence status: {ev['status']!r}")

    out = {
        "source": str(record["source"]).strip(),
        "native_id": (str(record["native_id"]).strip() if record.get("native_id") else None),
        "url": str(record["url"]).strip(),
        "title": str(record["title"]).strip(),
        "entity_type": record["entity_type"],
        "source_updated": normalize_dt(record.get("source_updated")),
        "source_published": normalize_dt(record.get("source_published")),
        "observed_at": normalize_dt(record["observed_at"]),
        "canonical_url": (str(record["canonical_url"]).strip() if record.get("canonical_url") else None),
        "identifiers": dict(record.get("identifiers") or {}),
        "payload": dict(record.get("payload") or {}),
        "evidence": [dict(ev) for ev in evidence],
        "primary_industry": record.get("primary_industry"),
        "tags": list(record.get("tags") or []),
    }
    return out


def content_hash(record: dict) -> str:
    """Stable hash of observation content (excludes first-seen bookkeeping)."""
    body = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(body.encode("utf-8")).hexdigest()


def strong_anchor(obs: dict) -> str | None:
    """Deterministic strong anchor from identifiers. None when the record has
    no confirmed anchor -> identity stays ambiguous (pending)."""
    ids = obs.get("identifiers") or {}
    for key in ANCHOR_KEYS:
        val = ids.get(key)
        if val:
            return f"{key}:{str(val).strip().lower()}"
    return None


def entity_id_for(entity_type: str, anchor: str) -> str:
    return f"{entity_type}:{anchor}"


def event_date_key(ev: dict) -> str:
    """Date bucket honoring declared precision (day/month/year)."""
    occurred = ev.get("occurred_at") or ""
    precision = ev.get("occurred_precision") or "day"
    text = str(occurred)[:10]
    if precision == "year":
        return text[:4]
    if precision == "month":
        return text[:7]
    return text


def canonical_event_id(entity_id: str, ev: dict) -> str:
    """Cross-source event identity. source_url is only evidence, never the
    identity. Date/subject/round uncertainty => distinct ids stay pending."""
    disc = "|".join(
        str(ev.get(k) or "") for k in ("event_type", "round", "product", "version", "amount", "currency")
    )
    base = f"{entity_id}|{event_date_key(ev)}|{disc}"
    return "evt_" + hashlib.sha1(base.encode("utf-8")).hexdigest()[:24]


def deep_merge(base: dict, overlay: dict) -> dict:
    """Non-destructive recursive merge: overlay fills missing keys only;
    lists are appended (versioned), scalars never overwrite existing values.
    Returns a new dict."""
    out = dict(base)
    for key, ov in overlay.items():
        if key not in out:
            out[key] = ov
            continue
        cur = out[key]
        if isinstance(cur, dict) and isinstance(ov, dict):
            out[key] = deep_merge(cur, ov)
        elif isinstance(cur, list) and isinstance(ov, list):
            merged = list(cur)
            for item in ov:
                if item not in merged:
                    merged.append(item)
            out[key] = merged
        # scalar/conflicting types: keep existing value (non-destructive)
    return out


def looks_like_secret(text: str) -> bool:
    if not isinstance(text, str):
        return False
    return bool(_EMAIL_RE.search(text) or _TOKEN_RE.search(text))
