"""collect() integration tests (offline, fixture source)."""
from __future__ import annotations

import pytest

from radar import sources
from radar.tests._util import make_budget, make_test_config, make_test_window


def test_collect_fixture_offline_returns_observations():
    cfg = make_test_config()
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    assert "observations" in out
    assert "errors" in out
    assert "sources" in out
    assert "cursors" in out
    # Fixture includes a simulated company profile.
    assert len(out["observations"]) == 7
    assert any(o["entity_type"] == "company" for o in out["observations"])
    # Fixture source marked ok.
    fixture_row = [s for s in out["sources"] if s["source"] == "fixture"][0]
    assert fixture_row["status"] == "ok"
    # No errors expected from fixture.
    assert out["errors"] == []
    # Cursor advanced.
    assert "fixture" in out["cursors"]


def test_collect_offline_skips_live_sources():
    cfg = make_test_config()
    # Enable arxiv explicitly but stay offline -> should skip.
    cfg["sources"]["per_source"]["arxiv"] = {"enabled": True}
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    arxiv_row = [s for s in out["sources"] if s["source"] == "arxiv"][0]
    assert arxiv_row["status"] == "skipped_offline"
    # The live arxiv adapter must not have been invoked: its row says skipped_offline.
    # (Fixture file may itself carry canned arxiv-sourced rows; those come from the fixture adapter.)
    assert arxiv_row["note"].startswith("mode=offline")


def test_collect_disabled_sources_listed():
    cfg = make_test_config()
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    names = {s["source"]: s["status"] for s in out["sources"]}
    # PH stays permission_required / not auto-invoked even if someone flips enabled.
    assert "producthunt" in names


def test_collect_errors_shape():
    cfg = make_test_config()
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    for err in out["errors"]:
        assert set(err.keys()) >= {"source", "reason", "message"}
        assert err["reason"] in {
            "no_result", "unauthorized", "permission_denied", "rate_limited",
            "parse_failed", "timeout", "network_error", "budget_exceeded",
        }


def test_observation_required_fields_present():
    from radar.models import normalize_observation
    cfg = make_test_config()
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    for obs in out["observations"]:
        # Must pass A's normalizer.
        norm = normalize_observation(obs)
        assert norm["title"]
        assert norm["entity_type"] in ("company", "project", "paper", "dataset", "software")
        # source timing preserved, not equal to observed_at.
        assert "source_updated" in norm
        assert "source_published" in norm


def test_live_mode_excludes_fixture_by_default(monkeypatch):
    """In live mode, offline_test fixture must not appear in real reports unless
    explicitly opted in via per_source.fixture.include_in_live=true."""
    cfg = make_test_config()
    cfg["mode"] = "live"
    # arxiv enabled; but we don't want a real network call. Patch safe_fetch to a 200 empty.
    monkeypatch.setattr(sources, "safe_fetch",
                        lambda *a, **k: {"body": b"<feed xmlns='http://www.w3.org/2005/Atom'></feed>",
                                         "status": 200, "url": "x", "headers": {}})
    cfg["sources"]["per_source"]["arxiv"] = {"enabled": True, "max_results": 1}
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    fx_row = [s for s in out["sources"] if s["source"] == "fixture"][0]
    assert fx_row["status"] == "skipped_in_live"
    # No fixture observations leaked into the live run.
    assert all(o["source"] != "fixture" for o in out["observations"])


def test_cursors_are_per_source_independent():
    cfg = make_test_config()
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    # Cursors dict is keyed by source name; fixture cursor exists and does not
    # collide with any other source.
    assert "fixture" in out["cursors"]
    assert isinstance(out["cursors"]["fixture"], dict)
    # No cross-source mutation: arxiv cursor absent (disabled), not created.
    assert "arxiv" not in out["cursors"]
