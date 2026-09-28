#!/usr/bin/env python3
"""fetch_batch.py — pull a full YC batch into the candidate pool.

DATA SOURCE (free, no key):
  1. https://yc-oss.github.io/api/meta.json                — batch directory
  2. https://yc-oss.github.io/api/batches/<slug>.json      — one file / batch
     (a daily static mirror rebuilt from YC's own public search index;
      same approach as alantgoff/Scout; see references/source_provenance.md)
  3. https://www.ycombinator.com/companies/<slug>         — founder detail.
     The company page embeds a quoted JSON blob (full_name / title /
     linkedin_url / twitter_url / founder_bio). Polite single-threaded fetch.

Batch token mapping (user shorthand -> mirror name):
  W26 -> Winter 2026   S26 -> Summer 2026
  F25 -> Fall 2025     X25 -> X 2025 (YC's own naming; mirrored as-is when present)

Usage:
    python fetch_batch.py --batch S25
    python fetch_batch.py --batch X25 --limit 40 --enrich --tag-buzz
    python fetch_batch.py --list-batches
"""
from __future__ import annotations

import argparse
import datetime as dt
import html as html_mod
import json
import os
import re
import sys
import time
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MIRROR = "https://yc-oss.github.io/api"
YC_COMPANY = "https://www.ycombinator.com/companies/{slug}"
TIMEOUT = 25

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "pipeline"))
from pool import Pool, normalized_domain  # noqa: E402


def http_get(url: str, accept: str = "application/json", timeout: int = TIMEOUT) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def get_json(url: str):
    return json.loads(http_get(url).decode("utf-8", errors="replace"))


SEASON_PREFIX = {"W": "Winter", "S": "Summer", "F": "Fall", "X": "X"}


def expand_batch(token: str) -> str:
    """S25 -> 'Summer 2025'. Full names pass through."""
    token = token.strip()
    m = re.fullmatch(r"([WSFX])\s?(\d{2})", token, re.I)
    if not m:
        return token  # already 'Summer 2025'
    season, year = m.group(1).upper(), m.group(2)
    return f"{SEASON_PREFIX[season]} 20{year}"


def batch_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


def list_batches() -> list[str]:
    meta = get_json(f"{MIRROR}/meta.json")
    batches = meta.get("batches", {})
    names = list(batches.keys()) if isinstance(batches, dict) else [
        b.get("name") for b in batches if isinstance(b, dict)
    ]

    def key(n: str):
        mm = re.match(r"(winter|spring|summer|fall|x)\s*(\d{4})", n or "", re.I)
        order = {"winter": 1, "spring": 2, "summer": 3, "fall": 4, "x": 5}
        return (int(mm.group(2)), order.get(mm.group(1).lower(), 0)) if mm else (0, 0)

    return sorted([n for n in names if n], key=key, reverse=True)


def parse_founders(page_html: str) -> list[dict]:
    """Extract the embedded founders array from a YC company page."""
    marker = "&quot;founders&quot;:"
    i = page_html.find(marker)
    if i < 0:
        return []
    decoded = html_mod.unescape(page_html[i:])
    j = decoded.find("[")
    if j < 0:
        return []
    try:
        arr, _ = json.JSONDecoder().raw_decode(decoded[j:])
    except json.JSONDecodeError:
        return []
    out = []
    for f in arr:
        out.append({
            "name": f.get("full_name"),
            "title": f.get("title"),
            "linkedin": f.get("linkedin_url") or None,
            "twitter": f.get("twitter_url") or None,
            "bio": (f.get("founder_bio") or "").strip() or None,
            "yc_people_url": f"https://www.ycombinator.com/people/{f.get('user_id')}"
            if f.get("user_id") else None,
        })
    return out


def fetch_founders(slug: str, retries: int = 1) -> list[dict]:
    url = YC_COMPANY.format(slug=slug)
    for attempt in range(retries + 1):
        try:
            page = http_get(url, accept="text/html", timeout=TIMEOUT).decode("utf-8", errors="replace")
            founders = parse_founders(page)
            time.sleep(0.7)  # polite throttle
            return founders
        except Exception as exc:  # noqa: BLE001 — record absence, keep batch moving
            if attempt == retries:
                print(f"  [warn] founder page failed for {slug}: {type(exc).__name__}", file=sys.stderr)
                time.sleep(0.7)
                return []
            time.sleep(1.5)
    return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", help="shorthand (S25/W26/F25/X25) or full 'Summer 2025'")
    ap.add_argument("--list-batches", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="cap companies (founder pages are slow)")
    ap.add_argument("--with-founders", action="store_true", default=True)
    ap.add_argument("--no-founders", dest="with_founders", action="store_false")
    ap.add_argument("--enrich", action="store_true", help="hand each company to vc-company-enrich")
    ap.add_argument("--tag-buzz", action="store_true", help="search TechCrunch/VB mentions")
    ap.add_argument("--out-dir", default="data/snapshots/yc")
    ap.add_argument("--pool", default="data/candidates/candidates.jsonl")
    args = ap.parse_args()

    if args.list_batches:
        for n in list_batches()[:12]:
            print(n)
        return 0
    if not args.batch:
        ap.error("--batch or --list-batches required")

    name = expand_batch(args.batch)
    slug = batch_slug(name)
    url = f"{MIRROR}/batches/{slug}.json"
    print(f"[yc] batch '{name}' <- {url}", file=sys.stderr)
    try:
        records = get_json(url)
    except Exception as exc:  # noqa: BLE001
        print(f"[yc] batch file unavailable ({exc}); try one of: {list_batches()[:6]}", file=sys.stderr)
        return 2
    if not isinstance(records, list):
        print("[yc] unexpected payload shape", file=sys.stderr)
        return 2
    if args.limit:
        records = records[: args.limit]

    DONE = {"acquired", "inactive", "public"}
    companies, skipped = [], 0
    for r in records:
        if str(r.get("status") or "").lower() in DONE:
            skipped += 1
            continue
        site = (r.get("website") or "").strip()
        founders = fetch_founders(r["slug"]) if args.with_founders and r.get("slug") else []
        companies.append({
            "name": r.get("name"),
            "yc_slug": r.get("slug"),
            "one_liner": (r.get("one_liner") or "").strip(),
            "website": site or None,
            "yc_url": r.get("url"),
            "batch": r.get("batch"),
            "status": r.get("status"),
            "tags": r.get("tags") or [],
            "industries": r.get("industries") or [],
            "regions": r.get("regions") or [],
            "team_size": r.get("team_size"),
            "is_hiring": bool(r.get("isHiring")),
            "launched_at": dt.datetime.fromtimestamp(r["launched_at"], dt.timezone.utc).date().isoformat()
            if r.get("launched_at") else None,
            "founders": founders,
        })

    os.makedirs(args.out_dir, exist_ok=True)
    stamp = re.sub(r"[^a-zA-Z0-9]+", "-", name.lower())
    out_json = os.path.join(args.out_dir, f"{stamp}.json")
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump({"batch": name, "source": url,
                   "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                   "count": len(companies), "skipped_done": skipped,
                   "companies": companies}, fh, ensure_ascii=False, indent=2)

    # markdown digest
    md = [f"# YC {name} — {len(companies)} companies", "",
          f"_Source: yc-oss static mirror + YC company pages. Fetched {dt.date.today()}._", ""]
    for c in companies:
        fnames = ", ".join(f["name"] or "?" for f in c["founders"]) or "NOT FOUND"
        tags = ", ".join(c["tags"][:4])
        lines = [f"## {c['name']}",
                 f"- One-liner: {c['one_liner'] or 'NOT FOUND'}",
                 f"- Site: {c['website'] or 'NOT FOUND'} | [YC]({c['yc_url']})",
                 f"- Founders: {fnames}",
                 f"- Tags: {tags or '—'} | Team size: {c['team_size'] or '—'}"]
        md.append("\n".join(lines) + "\n")
    with open(out_json.replace(".json", ".md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))

    # push to pool
    candidates = []
    for c in companies:
        candidates.append({
            "name": c["name"], "website": c["website"],
            "domain": normalized_domain(c["website"] or ""),
            "yc_slug": c["yc_slug"], "batch": c["batch"],
            "one_liner": c["one_liner"], "source": "yc",
            "categories": c["tags"][:6],
            "source_detail": {"rank": None, "upvotes": None, "comments": None,
                              "featured_at": c["launched_at"], "url": c["yc_url"]},
            "classification": "indie_startup",
            "classification_reason": "YC directory company (launched + seed-funded by definition)",
        })
    pool = Pool(args.pool)
    new_n, upd_n = pool.upsert_many(candidates)
    print(f"[yc] {len(companies)} companies ({skipped} acquired/inactive skipped); "
          f"pool {new_n} new / {upd_n} updated -> {out_json}", file=sys.stderr)

    if args.enrich or args.tag_buzz:
        print("[yc] --enrich/--tag-buzz are orchestrated by SKILL.md (LLM web tools); "
              "CLI run stops here with structured output.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
