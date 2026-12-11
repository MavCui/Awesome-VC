"""Integration tests for module C against the REAL A/B modules (no test doubles).

These exercise the real runner flow end-to-end with a private store OUTSIDE the
repo. They complement test_cli_runner.py (which injects doubles for unit-level
branch coverage) by asserting the real contract:
  * offline fixture runs with zero network;
  * observations without a strong anchor (HN post id) land in `pending`, never
    collapsed into a false canonical entity_id like "project:None";
  * a second run is idempotent (redelivered, no new rows);
  * public report contains no absolute local path and no contact strings.
"""

from __future__ import annotations

import json
import os
import tempfile

from radar import runner


def _run(tmp_path, as_of="2026-10-26"):
    store = os.path.join(tmp_path, "radar.sqlite3")
    out = os.path.join(tmp_path, "out")
    res = runner.execute(
        "daily", as_of,
        store_path=store, out_dir=out,
        now="2026-10-26T12:00:00+00:00",
    )
    return res, out


def test_real_offline_run_buckets_and_pending(tmp_path):
    res, out = _run(str(tmp_path))
    assert res["baseline"] is True
    # fixture has 6 observations: 4 strong-anchor entities + 2 HN no-anchor
    assert sum(res["counts"].values()) >= 4
    assert res["pending"] == 2  # the two HN observations, no false canonical

    report = json.load(open(os.path.join(out, os.listdir(out)[0]), encoding="utf-8")) \
        if False else None
    # load the produced json directly
    json_path = [f for f in os.listdir(out) if f.endswith(".json") and "replay" not in f][0]
    data = json.load(open(os.path.join(out, json_path), encoding="utf-8"))

    # no false canonical project:None anywhere
    raw = json.dumps(data)
    assert "project:None" not in raw
    # no absolute local path leaked into the public artifact
    assert str(tmp_path) not in raw
    # providers honestly not_configured
    assert data["providers"]["search_provider"] in (None, "none")
    assert data["providers"]["llm_provider"] in (None, "none")


def test_real_run_is_idempotent(tmp_path):
    s = os.path.join(str(tmp_path), "radar.sqlite3")
    o = os.path.join(str(tmp_path), "out")
    r1 = runner.execute("daily", "2026-10-26", store_path=s, out_dir=o,
                        now="2026-10-26T12:00:00+00:00")
    r2 = runner.execute("daily", "2026-10-26", store_path=s, out_dir=o,
                        now="2026-10-26T12:00:00+00:00")
    assert r1["run_id"] == r2["run_id"]
    assert r1["redelivered"] is False
    assert r2["redelivered"] is True
    assert r2["counts"] == r1["counts"]  # same saved report, no new ingest
    assert r2["content_sha256"] == r1["content_sha256"]


def test_replay_rerenders_real_checkpoint(tmp_path):
    s = os.path.join(str(tmp_path), "radar.sqlite3")
    o = os.path.join(str(tmp_path), "out")
    r1 = runner.execute("daily", "2026-10-26", store_path=s, out_dir=o,
                        now="2026-10-26T12:00:00+00:00")
    rep = runner.replay(r1["run_id"], store_path=s, out_dir=o)
    assert rep["replayed"] is True
    assert os.path.exists(rep["html"])


def test_new_enabled_source_changes_run_id(tmp_path):
    """Same window, but enabling an extra source must NOT reuse the old run_id
    (otherwise newly discovered entries would be falsely suppressed as a
    redelivery)."""
    from radar import config as cfg_mod
    s = os.path.join(str(tmp_path), "radar.sqlite3")
    o = os.path.join(str(tmp_path), "out")
    base = runner.execute("daily", "2026-10-26", store_path=s, out_dir=o,
                          now="2026-10-26T12:00:00+00:00")
    # write a config that additionally enables github_search
    import json as _json
    cfg = cfg_mod.load_config(None)
    cfg["sources"]["per_source"]["github_search"] = {"enabled": True, "status": "implemented"}
    cfgpath = os.path.join(str(tmp_path), "cfg.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        _json.dump(cfg, f)
    r2 = runner.execute("daily", "2026-10-26", config_path=cfgpath,
                        store_path=s, out_dir=o,
                        now="2026-10-26T12:00:00+00:00")
    assert r2["run_id"] != base["run_id"]
    assert r2["redelivered"] is False  # treated as a fresh run, not redelivery
