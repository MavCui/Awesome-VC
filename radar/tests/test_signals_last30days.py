"""Contract tests for the optional last30days signal layer (attach-only).

The fake engine lives in ``fixtures/fake_last30days`` and never touches the
network. Marker files next to it drive the negative paths (paid lane, schema
drift, plan rejection, empty results).
"""
from __future__ import annotations

import json
import os
import shutil

import pytest

from radar import security, store as store_mod, timewindows
from radar.signals import last30days as l30
from radar.tests._util import make_budget, make_test_config

FIXTURE_ENGINE = os.path.join(os.path.dirname(__file__), "fixtures", "fake_last30days")
WINDOW_WEEKLY = timewindows.make_window("weekly", "2026-11-22", "Asia/Shanghai")


def make_cfg(engine_dir=None, **signal_over):
    cfg = make_test_config()
    sig = {
        "enabled": bool(engine_dir),
        "engine_dir": str(engine_dir) if engine_dir else "",
        "schema_version": "1.4",
        "modes": ["daily", "weekly", "on_demand"],
        "lanes": ["reddit", "grounding", "techmeme", "digg", "github"],
        "max_entities_per_run": 2,
        "max_subqueries_per_entity": 2,
        "max_signals_per_entity": 2,
        "max_items_per_cluster": 2,
        "isolation": {"clean_home": True, "assert_lanes": True, "diagnose": True},
        "budget": {"max_runs_per_period": 20, "max_seconds_per_entity": 30,
                   "max_output_bytes": 1_000_000},
    }
    sig.update(signal_over)
    cfg["signals"] = {"last30days": sig}
    return cfg


def engine_copy(tmp_path):
    dst = os.path.join(str(tmp_path), "engine")
    shutil.copytree(FIXTURE_ENGINE, dst)
    return dst


def candidate(**over):
    base = {
        "entity_id": "project:foo",
        "name": "Foo Labs",
        "entity_type": "software",
        "primary_industry": "AI",
        "canonical_url": "https://example.com/foo",
        "bucket_reason": "new_entity",
    }
    base.update(over)
    return base


def fixture_payload(schema="1.4"):
    return {
        "schema_version": schema,
        "generated_at": "2026-11-21T12:00:00+08:00",
        "window_days": 7,
        "results": [
            {"candidate_id": "c1", "cluster": 0, "source": "reddit",
             "title": "Foo 讨论", "url": "https://reddit.com/r/x/comments/1",
             "summary": "定价反馈", "published_at": "2026-11-20",
             "engagement": {"score": 40, "comments": 6}, "relevance_score": 0.9},
            {"candidate_id": "c2", "cluster": 0, "source": "grounding",
             "title": "Foo 融资", "url": "https://example.com/news/1",
             "summary": "完成新一轮", "published_at": "2026-11-19",
             "engagement": {"score": 3}, "relevance_score": 0.8},
            {"candidate_id": "c3", "cluster": 1, "source": "techmeme",
             "title": "旧闻", "url": "https://example.com/old",
             "summary": "旧", "published_at": "2026-10-01",
             "engagement": {"score": 1}, "relevance_score": 0.2},
            {"candidate_id": "c4", "cluster": 2, "source": "digg",
             "title": "无日期", "url": "https://digg.com/x",
             "summary": "无日期", "published_at": None,
             "engagement": {}, "relevance_score": 0.3},
        ],
        "clusters": [
            {"title": "融资与讨论", "sources": ["reddit", "grounding"], "engagement_total": 43},
            {"title": "旧闻", "sources": ["techmeme"], "engagement_total": 1},
            {"title": "无日期", "sources": ["digg"], "engagement_total": 0},
        ],
        "freshness_verdicts": [
            {"candidate_id": "c1", "verdict": "current"},
            {"candidate_id": "c2", "verdict": "current"},
        ],
        "source_status": {"reddit": "ok", "grounding": "ok", "techmeme": "skipped", "digg": "ok"},
        "usage": None,
    }


# ---------------------------------------------------------------------------
# pure normalization / selection / plan
# ---------------------------------------------------------------------------

def test_normalize_is_attach_only_and_enforces_window():
    cfg = make_cfg(max_signals_per_entity=3)
    rows, stats = l30.normalize_export(fixture_payload(), candidate(), WINDOW_WEEKLY,
                                       cfg, "r1", "q")
    assert stats["input_results"] == 4
    assert stats["out_of_window"] == 1        # c3 dropped, never backfilled
    assert stats["undated"] == 1              # c4 kept but flagged
    assert stats["signals"] == 3
    assert {r["lane"] for r in rows} == {"reddit", "grounding", "digg"}
    assert all(r["entity_id"] == "project:foo" for r in rows)
    assert all("author" not in r and "handle" not in r for r in rows)
    # publisher vs discussion families must not collapse into one group
    fams = {r["lane"]: r["family"] for r in rows}
    assert fams["reddit"] == "discussion:reddit"
    assert fams["grounding"].startswith("publisher:")
    # c2 is current AND on the entity's own domain -> confirmed; c1 unknown
    statuses = {r["title"]: r["signal_status"] for r in rows}
    assert statuses["Foo 融资"] == "confirmed"
    assert statuses["Foo 讨论"] == "unknown"
    assert max(r["engagement_total"] for r in rows) == 46.0


def test_schema_drift_raises():
    cfg = make_cfg()
    with pytest.raises(l30.SchemaDrift):
        l30.normalize_export(fixture_payload("1.3"), candidate(), WINDOW_WEEKLY, cfg, "r1")


def test_select_candidates_entity_buckets_only_and_cap():
    cfg = make_cfg(max_entities_per_run=2)
    buckets = {
        "new_discoveries": [
            candidate(entity_id="project:a", name="Alpha", bucket_reason="new_entity"),
            candidate(entity_id="project:b", name="Beta", bucket_reason="new_event"),
        ],
        "major_updates": [
            candidate(entity_id="project:c", name="Gamma", bucket_reason="source_advanced"),
        ],
        "historical_backfills": [
            {"entity_id": "project:a", "title": "old event", "event_type": "paper"},
        ],
    }
    rows = l30.select_candidates(buckets, cfg)
    assert len(rows) == 2
    # new_entity outranks new_event; backfills never become candidates
    assert [r["entity_id"] for r in rows] == ["project:a", "project:b"]
    assert "old event" not in json.dumps(rows)


def test_build_plan_shape_and_lane_subset():
    cfg = make_cfg()
    plan = l30.build_plan(candidate(), cfg)
    assert plan["intent"] == "breaking_news"
    assert plan["freshness_mode"] == "strict_recent"
    assert len(plan["subqueries"]) == 2
    for sq in plan["subqueries"]:
        assert set(sq) == {"label", "search_query", "ranking_query", "sources", "weight"}
        assert set(sq["sources"]) <= {"reddit", "grounding", "techmeme", "digg", "github"}
    assert [sq["label"] for sq in plan["subqueries"]] == ["funding", "launch"]


def test_half_open_window_maps_to_engine_flags():
    as_of, days = l30._engine_as_of(WINDOW_WEEKLY, {})
    assert as_of == "2026-11-21"
    assert days == 6
    daily = timewindows.make_window("daily", "2026-11-22", "Asia/Shanghai")
    assert l30._engine_as_of(daily, {}) == ("2026-11-21", 0)


# ---------------------------------------------------------------------------
# subprocess collection against the fake engine
# ---------------------------------------------------------------------------

def test_collect_ok_filters_and_records_run(tmp_path):
    engine = engine_copy(tmp_path)
    cfg = make_cfg(engine, max_signals_per_entity=3)
    budget = make_budget(cfg)
    result = l30.collect([candidate()], WINDOW_WEEKLY, cfg, budget, run_id="r1")
    assert result["coverage"]["provider"] == "last30days"
    assert result["coverage"]["status"] == "ok"
    assert len(result["signals"]) == 3
    assert result["runs"][0]["outcome"] == "ok"
    assert result["runs"][0]["schema_version"] == "1.4"
    assert result["errors"] == []
    assert result["coverage"]["entities"][0]["signals"] == 3
    assert result["coverage"]["entities"][0]["stats"]["out_of_window"] == 1


def test_collect_blocks_when_paid_credentials_survive_isolation(tmp_path):
    engine = engine_copy(tmp_path)
    open(os.path.join(engine, "mode_paid"), "w").close()
    cfg = make_cfg(engine)
    result = l30.collect([candidate()], WINDOW_WEEKLY, cfg, make_budget(cfg), run_id="r1")
    assert result["signals"] == []
    assert result["coverage"]["blocked"] == "isolation_violation"
    assert result["coverage"]["violations"] == ["x_auth"]
    assert {e["reason"] for e in result["errors"]} == {"permission_denied"}


def test_collect_blocks_on_browser_cookie_leak(tmp_path):
    engine = engine_copy(tmp_path)
    open(os.path.join(engine, "mode_cookies"), "w").close()
    cfg = make_cfg(engine)
    result = l30.collect([candidate()], WINDOW_WEEKLY, cfg, make_budget(cfg), run_id="r1")
    assert result["signals"] == []
    assert result["coverage"]["blocked"] == "isolation_violation"
    assert result["coverage"]["violations"] == ["browser_cookies"]


def test_keyless_available_lanes_do_not_block(tmp_path):
    engine = engine_copy(tmp_path)
    cfg = make_cfg(engine)
    # Fake diagnose lists tiktok/instagram/youtube as *available* keyless
    # scrapers; only returned items outside the whitelist are a violation.
    result = l30.collect([candidate()], WINDOW_WEEKLY, cfg, make_budget(cfg), run_id="r1")
    assert result["coverage"].get("blocked") is None
    assert result["signals"]


def test_collect_blocks_when_a_paid_lane_returns_items(tmp_path):
    engine = engine_copy(tmp_path)
    open(os.path.join(engine, "mode_run_x"), "w").close()
    cfg = make_cfg(engine)
    result = l30.collect([candidate()], WINDOW_WEEKLY, cfg, make_budget(cfg), run_id="r1")
    assert result["signals"] == []
    assert result["runs"][0]["outcome"] == "lane_violation"
    assert result["errors"][0]["reason"] == "permission_denied"


def test_collect_schema_drift_fails_closed(tmp_path):
    engine = engine_copy(tmp_path)
    open(os.path.join(engine, "mode_drift"), "w").close()
    cfg = make_cfg(engine)
    result = l30.collect([candidate()], WINDOW_WEEKLY, cfg, make_budget(cfg), run_id="r1")
    assert result["signals"] == []
    assert result["runs"][0]["outcome"] == "schema_drift"
    assert result["errors"][0]["reason"] == "schema_drift"


def test_collect_plan_rejected(tmp_path):
    engine = engine_copy(tmp_path)
    open(os.path.join(engine, "mode_exit2"), "w").close()
    cfg = make_cfg(engine)
    result = l30.collect([candidate()], WINDOW_WEEKLY, cfg, make_budget(cfg), run_id="r1")
    assert result["signals"] == []
    assert result["runs"][0]["outcome"] == "plan_rejected"


def test_collect_respects_run_cap(tmp_path):
    engine = engine_copy(tmp_path)
    cfg = make_cfg(engine, budget={"max_runs_per_period": 2})
    path = os.path.join(str(tmp_path), "s.sqlite3")
    st = store_mod.RadarStore(path)
    for i in range(2):
        st.record_signal_run({"run_id": f"old{i}", "entity_id": "project:x",
                              "outcome": "ok", "started_at": "2026-11-21T00:00:00+00:00"})
    result = l30.collect([candidate()], WINDOW_WEEKLY, cfg, make_budget(cfg),
                         store=st, run_id="r1")
    assert result["signals"] == []
    assert result["coverage"]["blocked"] == "max_runs_per_period"


def test_status_honest_when_engine_missing(tmp_path):
    st = l30.status(make_cfg(os.path.join(str(tmp_path), "nope")))
    assert st["configured"] is False
    assert st["reason"] == "engine_missing"


# ---------------------------------------------------------------------------
# store: idempotent attach, monotonic status, grouped read
# ---------------------------------------------------------------------------

def test_store_attach_is_idempotent_and_status_monotonic(tmp_path):
    cfg = make_cfg(max_signals_per_entity=3)
    rows, _ = l30.normalize_export(fixture_payload(), candidate(), WINDOW_WEEKLY, cfg, "r1")
    st = store_mod.RadarStore(os.path.join(str(tmp_path), "s.sqlite3"))
    first = st.attach_signals(rows)
    assert first["inserted"] == 3
    again = st.attach_signals(rows)
    assert again["updated"] == 3

    upgraded = dict(rows[0], signal_status="contradicted", engagement_total=99.0)
    downgrade = dict(rows[0], signal_status="unknown", engagement_total=1.0)
    st.attach_signals([upgraded])
    st.attach_signals([downgrade])
    one = st.signals_by_entity(["project:foo"], max_clusters=2, max_items=2)["project:foo"]
    assert one[0]["engagement_total"] == 99.0
    assert one[0]["status"] == "contradicted"

    summary = st.signal_summary()
    assert summary["signals"] == 3 and summary["entities"] == 1
    assert summary["clusters"] == 2 and summary["pending"] == 0


# ---------------------------------------------------------------------------
# security: profile URLs narrow, signal keys not redacted
# ---------------------------------------------------------------------------

def test_profile_regex_keeps_content_urls():
    profile = "https://x.com/someone"
    content = "https://x.com/someone/status/12345"
    assert security._PROFILE_RE.search(profile)
    assert not security._PROFILE_RE.search(content)
    assert security.REDACTED in security.sanitize_signal_text(profile)
    assert "x.com/someone" not in security.sanitize_signal_text(profile)
    masked = security.sanitize_signal_text(f"mail a@b.com {content} {profile}")
    assert "a@b.com" not in masked
    assert content in masked
    assert security.REDACTED in masked


def test_signal_namespace_survives_public_record():
    bundle = {"signals": [{"url": "https://example.com/x"}],
              "signal_coverage": {"status": "ok"},
              "signal_runs": [{"outcome": "ok"}],
              "signal_pending": []}
    out = security.public_record(bundle)
    assert isinstance(out["signal_coverage"], dict)
    assert out["signal_coverage"]["status"] == "ok"
    assert isinstance(out["signals"], list)
    assert out["signals"][0]["url"] == "https://example.com/x"


def test_public_signal_record_drops_identity_keeps_url():
    out = security.public_signal_record(
        {"author": "someone", "handle": "@x", "bio": "hi",
         "url": "https://x.com/someone/status/1", "title": "t"})
    assert out["author"] == security.REDACTED
    assert out["handle"] == security.REDACTED
    assert out["bio"] == security.REDACTED
    assert out["url"].endswith("/status/1")


# ---------------------------------------------------------------------------
# runner + report wiring (offline fixture + fake engine)
# ---------------------------------------------------------------------------

def _runner_cfg(tmp_path, engine, enabled=True):
    cfg = make_test_config()
    sig = make_cfg(engine)["signals"]
    sig["last30days"]["enabled"] = enabled
    cfg["signals"] = sig
    path = os.path.join(str(tmp_path), "config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    return path


def test_runner_signals_disabled_by_default(tmp_path):
    from radar import runner
    res = runner.execute("daily", "2026-10-26",
                         store_path=os.path.join(str(tmp_path), "s.sqlite3"),
                         out_dir=os.path.join(str(tmp_path), "out"))
    assert res["signals"]["status"] == "disabled"
    bundle = json.loads(open(res["json"], encoding="utf-8").read())
    assert bundle["signals"] == []
    assert bundle["signal_coverage"]["status"] == "disabled"


def test_runner_attaches_signals_and_renders_block(tmp_path):
    from radar import runner
    engine = engine_copy(tmp_path)
    cfg_path = _runner_cfg(tmp_path, engine)
    res = runner.execute("daily", "2026-10-26", config_path=cfg_path,
                         store_path=os.path.join(str(tmp_path), "s.sqlite3"),
                         out_dir=os.path.join(str(tmp_path), "out"))
    assert res["signals"]["status"] == "ok"
    assert res["signals"]["signals"] >= 1
    assert res["signals"]["entities"] == 2
    bundle = json.loads(open(res["json"], encoding="utf-8").read())
    assert bundle["signals_by_entity"]
    assert bundle["signal_coverage"]["provider"] == "last30days"
    assert "engine_dir" not in bundle["signal_coverage"]
    assert str(tmp_path) not in json.dumps(bundle, ensure_ascii=False)
    page = open(res["html"], encoding="utf-8").read()
    assert "外部信号" in page
    assert "外部信号层" in page

    res2 = runner.execute("daily", "2026-10-26", config_path=cfg_path,
                          store_path=os.path.join(str(tmp_path), "s.sqlite3"),
                          out_dir=os.path.join(str(tmp_path), "out"))
    assert res2["redelivered"] is True
    assert res2["signals"]["signals"] == res["signals"]["signals"]


def test_signal_entity_on_demand(tmp_path):
    from radar import runner
    engine = engine_copy(tmp_path)
    store_path = os.path.join(str(tmp_path), "s.sqlite3")
    runner.execute("daily", "2026-10-26", store_path=store_path,
                   out_dir=os.path.join(str(tmp_path), "out0"))
    cfg_path = _runner_cfg(tmp_path, engine)
    out = runner.signal_entity("paper:arxiv:2610.01234", "2026-11-22", days=7,
                               config_path=cfg_path, store_path=store_path,
                               out_dir=os.path.join(str(tmp_path), "out1"))
    assert out["signals"] >= 1
    assert os.path.isfile(out["out"])
    payload = json.load(open(out["out"], encoding="utf-8"))
    assert payload["window"]["mode"] == "on_demand"
    assert payload["clusters"]
    assert "a@b.com" not in json.dumps(payload)
