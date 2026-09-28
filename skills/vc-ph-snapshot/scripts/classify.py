#!/usr/bin/env python3
"""classify.py — three-way classification of PH leaderboard products.

  incumbent_feature  — shipped by a known big/parent brand, or a feature that
                       belongs to an established product family
  v2_iteration       — "X 2.0", relaunch, or a later launch by a mature maker
  indie_startup      — standalone new product from an independent team -> pool
  needs_human_review — heuristics disagree or evidence is missing

Deterministic heuristics over public signals only (name, tagline, slug,
resolved domain). Anything ambiguous is escalated, never force-fit — the
zero-hallucination rule from vc-analyst: "needs_human_review" is an answer.

Usage:
    python classify.py --snapshot data/snapshots/ph/monthly_2026-09.json
    python classify.py --snapshot <file.json> --push-pool data/candidates/candidates.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "pipeline"))
from pool import Pool, normalized_domain  # noqa: E402

# Known incumbent / platform brands matched against name or domain.
# Extend via --incumbents-file (one brand per line). Deliberately conservative:
# a false "indie" costs review time; a false "incumbent" loses a deal.
DEFAULT_INCUMBENTS = {
    "google", "apple", "microsoft", "amazon", "meta", "facebook", "openai",
    "anthropic", "nvidia", "adobe", "salesforce", "notion", "figma", "canva",
    "slack", "atlassian", "shopify", "stripe", "github", "vercel", "x",
    "twitter", "linkedin", "hubspot", "zapier", "linear", "datadog", "cloudflare",
    "supabase", "aws", "ibm", "oracle", "sap", "cisco", "uber", "airbnb",
    "netflix", "spotify", "discord", "zoom", "dropbox", "asana", "monday",
    "sentry", "posthog", "twilio", "intercom", "brex", "ramp",
}

V2_PATTERN = re.compile(r"\b(?:v|version)?\s?[2-9](?:\.0)?\b|2\.0|3\.0", re.I)
SUITE_WORDS = re.compile(r"\b(for|by)\b", re.I)


def brand_token(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def classify_post(post: dict, resolved: dict, incumbents: set[str]) -> tuple[str, str]:
    name = post.get("name", "")
    tagline = post.get("tagline", "")
    slug = post.get("slug", "")
    dom = (resolved or {}).get(slug, {}).get("domain") or ""

    bt_name = brand_token(name)
    bt_dom = brand_token(dom.split(".")[0] if dom else "")
    hits = [b for b in incumbents if brand_token(b) in bt_name or (bt_dom and brand_token(b) in bt_dom)]

    # 1) incumbent parent match
    if hits:
        return "incumbent_feature", f"name/domain matches known brand token: {sorted(hits)}"

    # 2) explicit v2 / relaunch markers ("CREEM 2.0", "tiun 2")
    if V2_PATTERN.search(name):
        # but only call it v2 if there is a base brand token present in name
        base = V2_PATTERN.sub("", name).strip(" .-")
        if len(base) >= 2:
            return "v2_iteration", f"version-numbered launch of existing brand '{base}'"

    # slug collision signal: PH assigns '-2','-3' slugs on relaunches/re-listings
    if re.search(r"-\d+$", slug) and not V2_PATTERN.search(name):
        return "needs_human_review", f"numeric PH slug '{slug}' (re-listing?) but no v-marker in name"

    # 3) taglines framed as a feature of an existing platform: "X for Y" alone is
    #    common indie positioning, so NOT sufficient; require platform verbs.
    if re.search(r"\b(add-?on|plugin|extension|inside (?:notion|slack|figma|chrome))\b", tagline, re.I):
        return "needs_human_review", "tagline suggests extension/plugin of a host platform"

    # 4) indie requires a real resolvable domain; without one we can't key the
    #    company, so escalate rather than creating a name-keyed record silently
    if not dom:
        return "needs_human_review", "no resolved company domain; cannot key identity"

    return "indie_startup", f"standalone domain {dom}, no incumbent/v2 markers"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--incumbents-file")
    ap.add_argument("--push-pool", default="data/candidates/candidates.jsonl")
    ap.add_argument("--only-indie", action="store_true",
                    help="push only indie_startup rows (default: push all four labels)")
    args = ap.parse_args()

    data = json.load(open(args.snapshot, encoding="utf-8"))
    posts = data.get("posts", [])
    resolved = data.get("resolved", {})
    incumbents = set(DEFAULT_INCUMBENTS)
    if args.incumbents_file and os.path.exists(args.incumbents_file):
        for line in open(args.incumbents_file, encoding="utf-8"):
            line = line.strip().lower()
            if line and not line.startswith("#"):
                incumbents.add(line)

    counts: dict[str, int] = {}
    candidates = []
    for p in posts:
        label, reason = classify_post(p, resolved, incumbents)
        counts[label] = counts.get(label, 0) + 1
        p["classification"] = label
        p["classification_reason"] = reason
        if args.only_indie and label != "indie_startup":
            continue
        if label not in ("indie_startup", "needs_human_review") and args.only_indie:
            continue
        dom = resolved.get(p["slug"], {}).get("domain")
        candidates.append({
            "name": p["name"],
            "website": f"https://{dom}" if dom else None,
            "domain": normalized_domain(f"https://{dom}") if dom else None,
            "ph_slug": p["slug"],
            "one_liner": p["tagline"],
            "source": "ph_hunted",
            "source_detail": {
                "rank": p.get("rank"), "upvotes": p.get("upvotes"),
                "comments": p.get("comments"), "featured_at": p.get("featured_at"),
                "url": p.get("ph_url"),
            },
            "classification": label,
            "classification_reason": reason,
        })

    out_path = args.snapshot.replace(".json", ".classified.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"counts": counts, "posts": posts}, fh, ensure_ascii=False, indent=2)

    if args.push_pool:
        pool = Pool(args.push_pool)
        new_n, upd_n = pool.upsert_many(candidates)
        print(f"[classify] pool upsert: {new_n} new, {upd_n} updated -> {args.push_pool}")
    print(f"[classify] {counts}")
    print(f"[classify] labels written -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
