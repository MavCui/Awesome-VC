#!/usr/bin/env python3
"""Offline stand-in for the last30days engine (contract tests only).

Behaviour is selected by marker files next to this script so the clean HOME /
env allowlist used by the real adapter stays untouched:
  mode_paid    -> --diagnose reports a paid lane as available
  mode_drift   -> run emits schema_version 1.3
  mode_exit2   -> run exits 2 (plan rejected)
  mode_empty   -> run emits zero results
"""
import json
import os
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def marked(name: str) -> bool:
    return (os.path.exists(os.path.join(HERE, name))
            or os.path.exists(os.path.join(ROOT, name)))


def arg_value(argv, flag, default=None):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return default


def main() -> int:
    argv = sys.argv[1:]
    if "--diagnose" in argv:
        paid = marked("mode_paid")
        cookies = marked("mode_cookies")
        payload = {
            # The real engine lists every lane it can support, including
            # keyless public scrapers; this must NOT block the layer.
            "available_sources": ["reddit", "grounding", "github", "tiktok", "instagram", "youtube"],
            "bird_authenticated": paid,
            "brightdata_authenticated": False,
            "has_scrapecreators": False,
            "x_pending_browser_auth": False,
            "browser_cookies": {
                "browsers": ["chrome"] if cookies else [],
                "reads_values": cookies,
            },
        }
        print(json.dumps(payload))
        return 0

    name = argv[0] if argv else "unknown"
    as_of = arg_value(argv, "--as-of", "2026-11-21")
    days = int(arg_value(argv, "--days", "6") or 0)
    if "--plan" in argv:
        try:
            json.load(sys.stdin)
        except Exception:
            print("plan is not valid json", file=sys.stderr)
            return 2
    if marked("mode_exit2"):
        print("plan required in agent host", file=sys.stderr)
        return 2

    version = "1.3" if marked("mode_drift") else "1.4"
    base = date.fromisoformat(as_of)
    published = base.isoformat()
    stale = (base - timedelta(days=max(days, 1) + 40)).isoformat()
    slug = "".join(ch for ch in name.lower() if ch.isalnum())[:12] or "entity"

    results = [] if marked("mode_empty") else [
        {
            "candidate_id": f"c_{slug}_1", "cluster": 0, "source": "reddit",
            "title": f"{name} 社区讨论", "url": "https://reddit.com/r/startups/comments/mock1",
            "summary": "社区反馈集中在定价与上手成本", "published_at": published,
            "engagement": {"score": 42, "comments": 7}, "relevance_score": 0.91,
        },
        {
            "candidate_id": f"c_{slug}_2", "cluster": 0, "source": "grounding",
            "title": f"{name} 获得新一轮融资", "url": "https://example.com/news/mock-funding",
            "summary": "报道称完成新一轮融资", "published_at": published,
            "engagement": {"score": 5}, "relevance_score": 0.88,
        },
        {
            "candidate_id": f"c_{slug}_3", "cluster": 1, "source": "techmeme",
            "title": "窗口外旧闻", "url": "https://example.com/news/old",
            "summary": "早于窗口", "published_at": stale,
            "engagement": {"score": 1}, "relevance_score": 0.2,
        },
        {
            "candidate_id": f"c_{slug}_4", "cluster": 2, "source": "digg",
            "title": "无日期条目", "url": "https://digg.com/mock-undated",
            "summary": "没有日期", "published_at": None,
            "engagement": {}, "relevance_score": 0.3,
        },
    ]
    clusters = [] if not results else [
        {"title": "融资与讨论", "sources": ["reddit", "grounding"], "engagement_total": 47},
        {"title": "窗口外旧闻", "sources": ["techmeme"], "engagement_total": 1},
        {"title": "无日期条目", "sources": ["digg"], "engagement_total": 0},
    ]
    source_status = {"reddit": "ok", "grounding": "ok", "techmeme": "skipped", "digg": "ok"}
    if marked("mode_run_x") and results:
        results.append({
            "candidate_id": f"c_{slug}_x", "cluster": 0, "source": "x",
            "title": "X 讨论", "url": "https://x.com/someone/status/1",
            "summary": "需要 cookie 的 lane", "published_at": published,
            "engagement": {"likes": 3}, "relevance_score": 0.7,
        })
        source_status["x"] = "ok"
    payload = {
        "schema_version": version,
        "generated_at": f"{as_of}T12:00:00+08:00",
        "query": {"name": name},
        "window_days": days,
        "results": results,
        "clusters": clusters,
        "freshness_verdicts": [
            {"candidate_id": r["candidate_id"], "verdict": "current"} for r in results
        ],
        "source_status": source_status,
        "usage": None,
    }
    print("Last 30 days · offline fake engine")
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
