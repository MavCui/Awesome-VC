#!/usr/bin/env python3
"""fetch_hunted.py — Product Hunt weekly/monthly leaderboard via hunted.space.

WHY A MIRROR: producthunt.com sits behind aggressive Cloudflare bot
protection and its GraphQL API requires an OAuth token. hunted.space is an
official-looking third-party mirror that pulls the same leaderboard and
embeds the full structured `posts` array in its Next.js RSC payload. It is
free and needs no key, but it is a SECOND-HAND source — see
references/data_source_grade.md. Every output record keeps both the mirror
URL and, when resolvable, the real company website.

Stdlib only (urllib). Output: raw JSON of posts + a markdown digest.

Usage:
    python fetch_hunted.py --period weekly                 # current ISO week
    python fetch_hunted.py --period monthly                # current month
    python fetch_hunted.py --period weekly --week 2026-W39
    python fetch_hunted.py --period monthly --month 2026-09
    python fetch_hunted.py --period monthly --min-upvotes 200
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
BASE = "https://hunted.space/top-products/{period}/{tail}"
MONTHS = ["", "January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]

_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,\s*("(?:[^"\\]|\\.)*")\]\)')
_POSTS_RE = re.compile(r'"posts":\s*(\[.*?\])\s*,\s*"', re.S)


def current_iso_week() -> str:
    d = dt.date.today()
    return f"{d.isocalendar()[0]}-W{isocalendar_week(d):02d}"


def isocalendar_week(d: dt.date) -> int:
    return d.isocalendar()[1]


def build_url(period: str, token: str | None) -> tuple[str, str]:
    """Return (url, label). token: '2026-W39' / '2026-09' / None => latest."""
    if period == "monthly":
        if token:
            year, mon = token.split("-")
            tail = f"{year}/{MONTHS[int(mon)]}"
            label = f"{MONTHS[int(mon)]} {year}"
        else:
            tail, label = "latest", "latest"
    else:
        if token:
            year, wk = token.split("-W")
            tail = f"{year}/Week%20{int(wk)}"
            label = f"Week {int(wk)}, {year}"
        else:
            tail, label = "latest", "latest"
    return BASE.format(period=period, tail=tail), label


def http_get(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def extract_posts(html: str) -> list[dict]:
    """Pull the `posts` JSON array out of the streamed RSC payload."""
    payload = "".join(json.loads(m.group(1)) for m in _CHUNK_RE.finditer(html))
    match = _POSTS_RE.search(payload)
    if not match:
        return []
    raw = match.group(1)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # the array can be huge; use a streaming decoder to be safe
        dec = json.JSONDecoder()
        start = raw.find("[")
        posts, _ = dec.raw_decode(raw[start:])
        return posts


def normalize(post: dict, period: str) -> dict:
    thumb = post.get("thumbnail") or {}
    return {
        "name": (post.get("name") or "").strip(),
        "slug": post.get("slug"),
        "tagline": (post.get("tagline") or "").strip(),
        "rank": post.get("displayRank"),
        "upvotes": post.get("votesCount"),
        "comments": post.get("commentsCount"),
        "featured_at": post.get("featuredAt"),
        "ph_url": post.get("url"),
        "ph_redirect": post.get("website"),
        "thumbnail": thumb.get("url"),
        "period": period,
    }


def render_markdown(posts: list[dict], period: str, label: str, resolved: dict | None) -> str:
    title = "monthly" if period == "monthly" else "weekly"
    lines = [f"# Product Hunt {title} ranking — {label}", ""]
    lines.append(f"_Source: hunted.space mirror (second-hand). Fetched {dt.date.today().isoformat()}._")
    lines.append(f"_{len(posts)} products._")
    lines.append("")
    lines.append("| # | Product | Tagline | Upvotes | Comments | Resolved site |")
    lines.append("|---|---------|---------|--------:|---------:|---------------|")
    for p in posts:
        site = (resolved or {}).get(p["slug"], {}).get("domain") or "—"
        tagline = p["tagline"].replace("|", "\\|")
        lines.append(
            f"| {p['rank']} | **{p['name']}** | {tagline} | {p['upvotes']} "
            f"| {p['comments']} | {site} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=["weekly", "monthly"], default="weekly")
    ap.add_argument("--week", help="ISO week token, e.g. 2026-W39 (weekly)")
    ap.add_argument("--month", help="Month token, e.g. 2026-09 (monthly)")
    ap.add_argument("--min-upvotes", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0, help="0 = no cap")
    ap.add_argument("--out-dir", default="data/snapshots/ph")
    ap.add_argument("--no-resolve", action="store_true",
                    help="Skip resolving producthunt.com /r redirects to real domains")
    args = ap.parse_args()

    token = args.week if args.period == "weekly" else args.month
    url, label = build_url(args.period, token)
    print(f"[fetch_hunted] GET {url}", file=sys.stderr)
    html = http_get(url)
    posts = [normalize(p, args.period) for p in extract_posts(html)]
    if not posts:
        print("[fetch_hunted] WARNING: no posts parsed — mirror layout may have changed", file=sys.stderr)
    if args.min_upvotes:
        posts = [p for p in posts if (p.get("upvotes") or 0) >= args.min_upvotes]
    if args.limit:
        posts = posts[: args.limit]

    resolved = None
    if not args.no_resolve and posts:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "pipeline"))
        from resolve_redirects import resolve_many  # local import keeps --no-resolve cheap

        resolved = resolve_many({p["slug"]: p["ph_redirect"] for p in posts if p.get("ph_redirect")})

    os.makedirs(args.out_dir, exist_ok=True)
    stamp = token or "latest"
    json_path = os.path.join(args.out_dir, f"{args.period}_{stamp}.json")
    md_path = os.path.join(args.out_dir, f"{args.period}_{stamp}.md")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump({"period": args.period, "label": label, "source": url,
                   "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                   "resolved": resolved or {}, "posts": posts}, fh, ensure_ascii=False, indent=2)
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(posts, args.period, label, resolved))
    print(f"[fetch_hunted] {len(posts)} products -> {json_path} / {md_path}", file=sys.stderr)
    return 0 if posts else 2


if __name__ == "__main__":
    raise SystemExit(main())
