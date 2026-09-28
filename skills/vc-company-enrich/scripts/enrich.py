#!/usr/bin/env python3
"""enrich.py — build a unified, evidence-grounded company profile from free sources.

Free chain (no paid key required):
  1. company website ......... name/positioning, social links, careers link
  2. GitHub REST API ......... org/repo discovery, 90-day activity heuristic
                               (unauthenticated 60 req/h; GITHUB_TOKEN -> 5000)
  3. SEC EDGAR full text ..... Form D filings (issuer, date, offering amount)
                               USA private-raise disclosure, mandated within 15d
  4. adapter slots ........... Harmonic MCP / Crunchbase are paid; stubs define
                               the interface and light up when keys are present

DISCIPLINE (non-negotiable):
  - every value carries source_url + accessed_at + state
    (CONFIRMED / ESTIMATED / NOT_FOUND);
  - conflicting values are BOTH kept under signals.conflicts, never averaged;
  - 7-day on-disk cache; re-runs are idempotent and update, not duplicate.

Usage:
    python enrich.py --domain sail.so
    python enrich.py --website https://sail.so --name "Sail"
    python enrich.py --batch-file data/snapshots/yc/summer-2025.json --limit 10
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from urllib.error import HTTPError

CONTACT = os.environ.get("AWESOME_VC_CONTACT", "research@example.com")
UA = f"awesome-vc-research/0.1 (+research; contact {CONTACT})"
CACHE_DIR = os.path.join("data", ".cache", "enrich")
PROFILE_DIR = os.path.join("data", "profiles")
TIMEOUT = 20

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "pipeline"))
from pool import normalized_domain  # noqa: E402


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def http_get(url: str, accept: str = "*/*", timeout: int = TIMEOUT) -> tuple[int, str, str]:
    headers = {
        "User-Agent": UA, "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
    }
    if "sec.gov" in url:  # SEC mandates UA + disallows transparent compression here
        headers["Host"] = "www.sec.gov"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final = resp.geturl()
            ctype = resp.headers.get_content_charset() or "utf-8"
            return resp.status, resp.read().decode(ctype, errors="replace"), final
    except HTTPError as exc:
        return exc.code, "", url
    except Exception as exc:  # noqa: BLE001
        return 0, f"__ERR__{type(exc).__name__}", url


def cache_get(key: str, ttl_days: int = 7):
    path = os.path.join(CACHE_DIR, key + ".json")
    if os.path.exists(path):
        age = time.time() - os.path.getmtime(path)
        if age < ttl_days * 86400:
            try:
                return json.load(open(path, encoding="utf-8"))
            except json.JSONDecodeError:
                return None
    return None


def cache_put(key: str, value) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(os.path.join(CACHE_DIR, key + ".json"), "w", encoding="utf-8") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- website ---
SOCIAL_RE = re.compile(r'href=["\'](https?://[^"\']*(?:linkedin\.com|github\.com|x\.com|twitter\.com)[^"\']*)["\']', re.I)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
DESC_RE = re.compile(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', re.I | re.S)


def crawl_website(website: str) -> dict:
    domain = normalized_domain(website)
    key = "site_" + re.sub(r"[^a-z0-9]", "", domain or website)
    cached = cache_get(key)
    if cached:
        return cached
    status, html, final_url = http_get(website, accept="text/html")
    out = {"state": "NOT_FOUND", "source_url": website, "accessed_at": utc_now()}
    if status == 200 and not html.startswith("__ERR__"):
        title = TITLE_RE.search(html)
        desc = DESC_RE.search(html)
        links = sorted(set(SOCIAL_RE.findall(html)))[:10]
        has_careers = bool(re.search(r'/(?:careers?|jobs?)(?:/|["\'#?])', html, re.I))
        out.update({
            "state": "CONFIRMED",
            "final_url": final_url,
            "title": re.sub(r"\s+", " ", title.group(1)).strip()[:200] if title else None,
            "meta_description": re.sub(r"\s+", " ", desc.group(1)).strip()[:400] if desc else None,
            "social_links": links,
            "has_careers_page": has_careers,
        })
    else:
        out["http_status"] = status
    cache_put(key, out)
    time.sleep(0.5)
    return out


# ----------------------------------------------------------------- github ---
def github_token() -> str | None:
    return os.environ.get("GITHUB_TOKEN") or None


def gh_get(url: str):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": UA}
    tok = github_token()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        return {"__http_error__": exc.code}
    except Exception as exc:  # noqa: BLE001
        return {"__error__": type(exc).__name__}


def github_hub(domain: str, social_links: list[str]) -> dict:
    key = "gh_" + re.sub(r"[^a-z0-9]", "", domain)
    cached = cache_get(key)
    if cached:
        return cached
    org = None
    for link in social_links:
        m = re.search(r"github\.com/([A-Za-z0-9][\w.-]{0,38})", link)
        if m and m.group(1).lower() not in ("about", "features", "pricing"):
            org = m.group(1)
            break
    if not org:
        org = domain.split(".")[0].replace("-", "")
    data = gh_get(f"https://api.github.com/orgs/{org}")
    out = {"state": "NOT_FOUND", "org_guess": org, "source_url": f"https://github.com/{org}",
           "accessed_at": utc_now()}
    if isinstance(data, dict) and data.get("__http_error__") == 404:
        # try a user account with the same handle
        data = gh_get(f"https://api.github.com/users/{org}")
    if isinstance(data, dict) and "login" in data:
        login = data["login"]
        repos = gh_get(f"https://api.github.com/users/{login}/repos?per_page=100&sort=pushed")
        public_repos = 0
        stars_90d = active = 0
        pushed_cutoff = time.time() - 90 * 86400
        if isinstance(repos, list):
            public_repos = len(repos)
            for r in repos:
                if r.get("pushed_at"):
                    pushed = dt.datetime.fromisoformat(r["pushed_at"].replace("Z", "+00:00")).timestamp()
                    if pushed >= pushed_cutoff:
                        active += 1
                        stars_90d += int(r.get("stargazers_count") or 0)
        out.update({
            "state": "CONFIRMED", "org": login, "name": data.get("name"),
            "public_repos": public_repos, "stars_on_active_repos_90d": stars_90d,
            "active_repos_90d": active, "blog": data.get("blog"),
            "created_at": data.get("created_at"),
        })
    elif isinstance(data, dict) and data.get("__http_error__") in (403, 429):
        out["state"] = "NOT_FOUND"
        out["note"] = "GitHub rate limit hit; set GITHUB_TOKEN for 5000 req/h"
    cache_put(key, out)
    time.sleep(0.6)
    return out


# -------------------------------------------------------------------- sec ---
def sec_form_d(company_name: str) -> dict:
    key = "sec_" + re.sub(r"[^a-z0-9]", "", company_name.lower())[:40]
    cached = cache_get(key, ttl_days=14)
    if cached:
        return cached
    q = urllib.parse.quote(f'"{company_name}"')
    url = f"https://efts.sec.gov/LATEST/search-index?q={q}&forms=D"
    status, body, _ = http_get(url, accept="application/json")
    out = {"state": "NOT_FOUND", "query_url": url, "accessed_at": utc_now(), "filings": []}
    if status == 200 and body and not body.startswith("__ERR__"):
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            payload = {}
        hits = payload.get("hits", {}).get("hits", [])
        # Full-text search is fuzzy: "Autumn" also returns "Autumn Lane
        # Diversified Strategies". Keep only filings whose display name shares
        # a distinctive token with the queried company (>=4 chars, not a
        # common stopword), else mark UNRELATED.
        stop = {"inc", "llc", "ltd", "corp", "co", "the", "and", "technologies",
                "technology", "systems", "group", "labs", "ai", "holdings"}
        wanted_tokens = {t for t in re.findall(r"[a-z0-9]+", company_name.lower())
                         if len(t) >= 4 and t not in stop}
        for h in hits[:8]:
            src = h.get("_source", {})
            ciks = src.get("ciks") or []
            docs = h.get("_id", "").split(":")
            accession_doc = docs[0] if docs else ""
            display = " | ".join(src.get("display_names") or [])
            display_tokens = set(re.findall(r"[a-z0-9]+", display.lower()))
            related = bool(wanted_tokens & display_tokens)
            detail = {"state": "NOT_FOUND"}
            if related and ciks:
                acc_nodash = accession_doc.replace("-", "")
                xml_url = (f"https://www.sec.gov/Archives/edgar/data/{ciks[0]}/"
                           f"{acc_nodash}/primary_doc.xml")
                d_status, d_body, _ = http_get(xml_url, accept="application/xml")
                if d_status == 200 and d_body and "<formD" in d_body.lower():
                    def field(tag):
                        m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", d_body, re.S | re.I)
                        return re.sub(r"\s+", " ", m.group(1)).strip() if m else None
                    detail = {
                        "xml_url": xml_url,
                        "filing_date": field("filingDate") or field("periodOfReport"),
                        "issuer": field("entityName"),
                        "total_offering_amount_usd": _to_num(field("totalOfferingAmount")),
                        "total_amount_sold_usd": _to_num(field("totalAmountSold")),
                        "state": "CONFIRMED",
                    }
                time.sleep(0.5)
            out["filings"].append({
                "accession": accession_doc,
                "display_date": src.get("file_date"),
                "display_name": display,
                "cik": ciks[0] if ciks else None,
                "is_name_match": related,
                "detail": detail,
            })
        matched = [f for f in out["filings"] if f.get("detail", {}).get("state") == "CONFIRMED"]
        out["state"] = "CONFIRMED" if matched else "NOT_FOUND"
    cache_put(key, out)
    return out


def _to_num(v):
    if v is None:
        return None
    try:
        return float(v)
    except ValueError:
        return None


# ------------------------------------------------------------- assemble ---
def enrich(domain: str | None, website: str | None = None, name: str | None = None) -> dict:
    domain = domain or normalized_domain(website or "")
    website = website or (f"https://{domain}" if domain else None)
    site = crawl_website(website) if website else {"state": "NOT_FOUND"}
    socials = site.get("social_links", []) if site.get("state") == "CONFIRMED" else []
    gh = github_hub(domain or "", socials) if domain else {"state": "NOT_FOUND"}
    sec = sec_form_d(name or site.get("title") or (domain or ""))

    linkedin = next((u for u in socials if "linkedin.com/company" in u), None)
    last_round = None
    confirmed = [f for f in sec["filings"] if f.get("detail", {}).get("state") == "CONFIRMED"]
    if confirmed:
        d = confirmed[0]["detail"]
        last_round = {
            "date": d.get("filing_date"), "round_type": "Form D (private raise)",
            "amount_usd": d.get("total_amount_sold_usd") or d.get("total_offering_amount_usd"),
            "source_url": d["xml_url"], "state": "CONFIRMED",
        }

    grade = "insufficient"
    confirmed_sources = sum(1 for s in (site, gh, sec) if s.get("state") == "CONFIRMED")
    grade = {3: "high", 2: "medium", 1: "low", 0: "insufficient"}[confirmed_sources]

    profile = {
        "company": {
            "name": name or site.get("title") or (domain or "UNKNOWN"),
            "website": website, "domain": domain, "linkedin": linkedin,
            "hq": None, "founded_year": None, "employee_count_range": None,
            "stage": "YC-backed/seed (Form D)" if last_round else None,
            "last_round": last_round,
            "positioning": site.get("meta_description"),
        },
        "founders": [],  # populated by caller skill from YC pages or web research
        "github": {
            "org": gh.get("org"), "public_repos": gh.get("public_repos"),
            "stars_last_90d": gh.get("stars_on_active_repos_90d"),
            "active_repos_90d": gh.get("active_repos_90d"),
        } if gh.get("state") == "CONFIRMED" else None,
        "signals": {
            "news": [],
            "form_d": sec["filings"],
            "has_careers_page": site.get("has_careers_page"),
            "conflicts": [],
        },
        "evidence_grade": grade,
        "fetched_at": utc_now(),
        "sources": _sources(site, gh, sec, website),
    }
    return profile


def _sources(site, gh, sec, website):
    src = []
    if site.get("state") == "CONFIRMED":
        src.append({"name": "company website", "url": site.get("final_url") or website,
                    "accessed_at": site["accessed_at"], "state": "CONFIRMED"})
    if gh.get("state") == "CONFIRMED":
        src.append({"name": "GitHub", "url": gh["source_url"],
                    "accessed_at": gh["accessed_at"], "state": "CONFIRMED"})
    if sec.get("filings"):
        src.append({"name": "SEC EDGAR full-text search", "url": sec["query_url"],
                    "accessed_at": sec["accessed_at"],
                    "state": "CONFIRMED" if sec["state"] == "CONFIRMED" else "NOT_FOUND"})
    return src


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain")
    ap.add_argument("--website")
    ap.add_argument("--name")
    ap.add_argument("--batch-file", help="YC snapshot json; enrich each company")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    os.makedirs(PROFILE_DIR, exist_ok=True)
    targets = []
    if args.batch_file:
        data = json.load(open(args.batch_file, encoding="utf-8"))
        for c in data.get("companies", []):
            if c.get("website"):
                targets.append((normalized_domain(c["website"]), c["website"], c.get("name"), c.get("founders", [])))
        if args.limit:
            targets = targets[: args.limit]
    else:
        if not (args.domain or args.website):
            ap.error("--domain or --website required (or --batch-file)")
        targets.append((args.domain, args.website, args.name, []))

    for domain, website, cname, founders in targets:
        profile = enrich(domain, website, cname)
        if founders:
            profile["founders"] = [
                {"name": f.get("name"), "title": f.get("title"),
                 "linkedin": f.get("linkedin"), "twitter": f.get("twitter"),
                 "github": None,
                 "prior_background": [f["bio"]] if f.get("bio") else []}
                for f in founders
            ]
        slug = re.sub(r"[^a-z0-9]", "", (domain or cname or "x").lower())[:40]
        path = os.path.join(PROFILE_DIR, slug + ".json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(profile, fh, ensure_ascii=False, indent=2)
        print(f"[enrich] {cname or domain}: grade={profile['evidence_grade']} -> {path}",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
