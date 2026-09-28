#!/usr/bin/env python3
"""resolve_redirects.py — turn Product Hunt /r/<token> links into real domains.

producthunt.com/r/* redirects are 301s; one HEAD/GET per slug with a short
cache. Public redirect endpoints, no auth bypass. Failures are recorded as
NOT RESOLVED, never guessed.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from urllib.error import HTTPError, URLError

UA = "Mozilla/5.0 (compatible; awesome-vc-research/0.1; +research; single-threaded)"
CACHE_PATH = os.path.join("data", ".cache", "ph_redirects.json")
TIMEOUT = 12


def _load_cache() -> dict:
    if os.path.exists(CACHE_PATH):
        try:
            return json.load(open(CACHE_PATH, encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_cache(cache: dict) -> None:
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    tmp = CACHE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, CACHE_PATH)


def _resolve_one(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            final = resp.geturl()
    except HTTPError as exc:  # 4xx/5xx — record, don't crash the batch
        return {"domain": None, "status": f"HTTP {exc.code}"}
    except (URLError, TimeoutError) as exc:
        return {"domain": None, "status": f"ERROR {type(exc).__name__}"}
    from urllib.parse import urlparse
    import re
    host = urlparse(final).netloc.lower()
    host = re.sub(r"^www\d*\.", "", host)
    if host.endswith("producthunt.com"):
        return {"domain": None, "status": "UNRESOLVED_STILL_ON_PH", "final_url": final}
    return {"domain": host, "status": "OK", "final_url": final}


def resolve_many(slug_to_url: dict[str, str], sleep_s: float = 0.8) -> dict[str, dict]:
    cache = _load_cache()
    out: dict[str, dict] = {}
    changed = False
    for slug, url in slug_to_url.items():
        if slug in cache:
            out[slug] = cache[slug]
            continue
        result = _resolve_one(url)
        result["resolved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        cache[slug] = result
        out[slug] = result
        changed = True
        time.sleep(sleep_s)  # be polite: single-threaded, ~1 req/s
    if changed:
        _save_cache(cache)
    return out


if __name__ == "__main__":
    # quick manual test: python resolve_redirects.py <ph_redirect_url>
    if len(sys.argv) != 2:
        print("usage: resolve_redirects.py <url>")
        raise SystemExit(1)
    print(json.dumps(_resolve_one(sys.argv[1]), indent=2))
