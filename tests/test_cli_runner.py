"""Module C runner/CLI tests using injected test doubles (no network, no A/B edits)."""

import json
import os

import pytest

from radar import runner
from tests import _fakes


@pytest.fixture
def collab():
    return _fakes.build_collab()


def test_daily_runs_offline_and_writes_scrubbed_report(collab, tmp_path):
    store = tmp_path / "radar.sqlite3"
    out = tmp_path / "out"
    res = runner.execute("daily", "2026-10-26", config_path=None,
                         store_path=str(store), out_dir=str(out),
                         collab=collab, now="2026-10-26T12:00:00+00:00")
    assert res["baseline"] is True
    assert res["counts"]["new_discoveries"] == 1
    assert res["counts"]["major_updates"] == 1
    assert res["counts"]["historical_backfills"] == 1
    assert res["pending"] == 1
    assert res["errors"] == 1  # arxiv rate_limited surfaced, not fatal
    assert os.path.exists(res["json"]) and os.path.exists(res["html"])

    data = json.load(open(res["json"], encoding="utf-8"))
    # privacy: contact/founder/email scrubbed
    raw = json.dumps(data)
    assert "jane@example.com" not in raw
    assert "Jane Doe" not in raw
    assert "[contact hidden]" in raw or "Acme Robotics" in raw
    # provider honestly not_configured
    assert data["providers"]["search_provider"] in (None, "none")
    assert data["providers"]["llm_provider"] in (None, "none")


def test_idempotent_delivery_second_run_no_duplicate(collab, tmp_path):
    common = dict(as_of="2026-10-26", collab=collab, now="2026-10-26T12:00:00+00:00",
                  store_path=str(tmp_path / "s.db"), out_dir=str(tmp_path / "o"))
    r1 = runner.execute("daily", **common)
    r2 = runner.execute("daily", **common)
    assert r1["run_id"] == r2["run_id"]
    # Redelivery keeps the first report rather than replacing it with empty buckets.
    assert r1["redelivered"] is False
    assert r2["redelivered"] is True
    assert sum(r1["counts"].values()) == 3
    assert r2["counts"] == r1["counts"]
    assert r2["content_sha256"] == r1["content_sha256"]


def test_weekly_uses_seven_day_window_and_dedup_buckets(collab, tmp_path):
    r = runner.execute("weekly", "2026-10-26", collab=collab,
                      store_path=str(tmp_path / "w.db"), out_dir=str(tmp_path / "wo"),
                      now="2026-10-26T12:00:00+00:00")
    assert r["window"]["mode"] == "weekly"
    assert r["window"]["start"] == "2026-10-19"  # prior 7 days
    # same store bucket aggregation, not concatenation: 1 new + 1 update + 1 backfill
    assert sum(r["counts"].values()) == 3


def test_replay_rerenders_from_checkpoint(collab, tmp_path):
    out = tmp_path / "o"
    store = tmp_path / "s.db"
    r = runner.execute("daily", "2026-10-26", collab=collab,
                       store_path=str(store), out_dir=str(out),
                       now="2026-10-26T12:00:00+00:00")
    rep = runner.replay(r["run_id"], collab=collab, out_dir=str(out), store_path=str(store))
    assert rep["replayed"] is True
    assert os.path.exists(rep["html"])
    assert rep["content_sha256"] == r["content_sha256"]


def test_replay_unknown_run_id_raises(collab, tmp_path):
    with pytest.raises(KeyError):
        runner.replay("radar-nope", collab=collab, out_dir=str(tmp_path),
                      store_path=str(tmp_path / "x.db"))


def test_correct_updates_entity(collab, tmp_path):
    r = runner.execute("daily", "2026-10-26", collab=collab,
                       store_path=str(tmp_path / "s.db"), out_dir=str(tmp_path / "o"),
                       now="2026-10-26T12:00:00+00:00")
    res = runner.correct("acme-1", {"primary_industry": "Robotics"}, "manual fix",
                         collab=collab)
    assert res["corrected"] == "acme-1"


def test_date_sensitivity_changes_run_id(collab, tmp_path):
    common = dict(collab=collab, store_path=str(tmp_path / "s.db"),
                  out_dir=str(tmp_path / "o"), now="2026-10-26T12:00:00+00:00")
    r1 = runner.execute("daily", "2026-10-26", **common)
    r2 = runner.execute("daily", "2026-10-25", **{**common, "store_path": str(tmp_path / "s2.db"),
                                                   "out_dir": str(tmp_path / "o2")})
    assert r1["run_id"] != r2["run_id"]
    assert r1["window"]["end"] == "2026-10-26"
    assert r2["window"]["end"] == "2026-10-25"


def test_store_inside_repo_is_rejected(collab, tmp_path):
    repo = os.path.dirname(os.path.dirname(os.path.abspath(runner.__file__)))
    with pytest.raises(ValueError):
        runner.execute("daily", "2026-10-26", collab=collab,
                       store_path=os.path.join(repo, "radar.db"),
                       out_dir=str(tmp_path / "o"))


def test_cli_registry_and_check_config_run(capsys, tmp_path):
    # registry subcommand must not crash even when empty
    from radar import cli
    assert cli.main(["registry"]) == 0
    out = capsys.readouterr().out
    assert "registry" in out or "source adapters" in out
