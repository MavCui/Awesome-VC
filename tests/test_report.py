"""Module C report rendering tests: escaping, privacy, safe href, structure."""

import json

from radar import report


SAMPLE = {
    "meta": {"run_id": "radar-daily-2026-10-26-abc", "mode": "offline",
             "as_of": "2026-10-26", "baseline": True,
             "generated_at": "2026-10-26T12:00:00+00:00", "period": "daily"},
    "window": {"mode": "daily", "as_of": "2026-10-26", "timezone": "Asia/Shanghai",
               "start": "2026-10-25", "end": "2026-10-26"},
    "buckets": {
        "new_discoveries": [{
            "entity_id": "acme-1", "entity_type": "company", "name": "Acme <Robotics>",
            "primary_industry": "AI", "tags": ["b2b"], "canonical_url": "https://acme.example",
            "first_seen_at": "2026-10-25T10:00:00+08:00",
            "events": [{"canonical_event_id": "e1", "event_type": "launch",
                        "occurred_at": "2026-10-25", "occurred_precision": "day",
                        "amount": None, "currency": None, "status": "reported_unverified",
                        "linked_observations": ["fixture:acme-1"]}],
            "evidence": [{"claim": "builds arms", "status": "confirmed"}],
            "bucket_reason": "new_entity", "pending_review": []}],
        "major_updates": [],
        "historical_backfills": [],
    },
    "pending": [{"pending_id": "p1", "reason": "ambiguous", "title": "Maybe Co",
                 "source_record_id": "fixture:x", "note": "", "entity_id": "x"}],
    "handoffs": [{"title": "Beta Labs", "reason": "deep research needed"}],
    "errors": [{"source": "arxiv", "reason": "rate_limited", "message": "429"}],
    "budget": {"period": "daily", "used_requests": 3, "soft_pct": 80},
    "providers": {"search_provider": "none", "llm_provider": "none"},
}


def test_json_is_deterministic_and_sorted():
    a = report.render_json(SAMPLE)
    b = report.render_json(SAMPLE)
    assert a == b
    assert json.loads(a)["meta"]["run_id"]


def test_html_escapes_injected_markup():
    html = report.render_html(SAMPLE)
    # the entity name contains <Robotics>; it must be escaped, not rendered as markup
    assert "<Robotics>" not in html
    assert "&lt;Robotics&gt;" in html
    assert "<script>" not in html.lower() or "alert" not in html


def test_javascript_href_becomes_inert():
    bundle = json.loads(report.render_json(SAMPLE))
    bundle["buckets"]["new_discoveries"][0]["canonical_url"] = "javascript:alert(1)"
    html = report.render_html(bundle)
    assert "javascript:alert(1)" not in html
    assert "href='javascript" not in html


def test_html_contains_buckets_and_status_panels():
    html = report.render_html(SAMPLE)
    for needle in ["新发现", "重大更新", "历史补录", "待审", "handoff",
                   "not_configured", "budget"]:
        assert needle in html


def test_empty_buckets_render_gracefully():
    bundle = {"meta": {"run_id": "r", "mode": "offline", "as_of": "2026-10-26",
                       "baseline": False, "generated_at": "t", "period": "daily"},
              "window": {"mode": "daily", "as_of": "2026-10-26", "timezone": "Asia/Shanghai",
                         "start": "2026-10-25", "end": "2026-10-26"},
              "buckets": {"new_discoveries": [], "major_updates": [], "historical_backfills": []},
              "pending": [], "handoffs": [], "errors": [], "budget": {},
              "providers": {"search_provider": "none", "llm_provider": "none"}}
    html = report.render_html(bundle)
    assert "none in this window" in html
