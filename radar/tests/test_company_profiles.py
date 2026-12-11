"""Evidence gating and HTML/JSON delivery of the company rubric."""
from __future__ import annotations

import json
from pathlib import Path

from radar import company, research, runner, store


URL = "https://reconcile.example/updates"


def _node(summary=None, status="unknown", ev=None):
    return {"summary": summary, "status": status, "evidence": ev or [],
            "missing_reasons": ["insufficient evidence"] if status == "unknown" else []}


def test_commercial_rubric_requires_all_five_and_exact_evidence():
    l1 = {"rubric_track": "commercial", "counterevidence": [], "next_steps": [],
          "evidence": [], "missing_reasons": [],
          **{k: _node() for k in research._COMMERCIAL_SECTIONS},
          "company_dimensions": {k: _node() for k in company.DIMENSIONS}}
    inventory = {"evidence_urls": [URL]}
    assert not research._l1_schema_validate(l1, "commercial", inventory)
    l1["company_dimensions"].pop("financial_strength")
    assert research._l1_schema_validate(l1, "commercial", inventory)
    l1["company_dimensions"]["financial_strength"] = _node("Closed $10m", "confirmed", [{"url": "https://leads.example"}])
    assert any("exact L0" in e for e in research._l1_schema_validate(l1, "commercial", inventory))
    l1["company_dimensions"]["financial_strength"]["evidence"][0]["url"] = URL
    assert not research._l1_schema_validate(l1, "commercial", inventory)
    p = company.build_profile([], l1, "complete")
    assert p["dimensions"]["financial_strength"]["status"] == "tentative"
    assert p["covered_dimensions"] == 1


def test_public_execution_signals_and_financing_conflict():
    obs = [{"evidence": [
        {"dimension": "leadership_execution", "status": "confirmed", "url": URL + "/private-person",
         "claim": "Private Person / personal@example.com", "signal_kind": "technical_execution"},
        {"dimension": "team_execution", "status": "confirmed", "url": URL, "claim": "Several prestigious résumés"},
        {"dimension": "financial_strength", "status": "contradicted", "url": URL, "claim": "Unclear settlement"},
    ]}]
    p = company.build_profile(obs, None, "not_configured")
    assert p["dimensions"]["leadership_execution"]["status"] == "source_observed"
    assert p["dimensions"]["team_execution"]["status"] == "unknown"
    assert p["dimensions"]["financial_strength"]["status"] == "source_conflict"
    exported = json.dumps(p, ensure_ascii=False)
    assert all(s not in exported for s in ("Private Person", "private-person", "personal@example.com"))


def test_live_company_uses_validated_llm_and_keeps_people_source_private(tmp_path, monkeypatch):
    collab = runner._default_collab()
    a = {"entity_type": "company", "title": "Company Demo", "source": "mock", "native_id": "demo", "url": URL,
         "identifiers": {"domain": "reconcile.example"}, "source_published": "2026-10-25T08:00:00Z",
         "source_updated": "2026-10-25T08:00:00Z", "observed_at": "2026-10-25T09:00:00Z", "evidence": [
            {"url": URL + "/person", "dimension": "leadership_execution", "signal_kind": "relevant_delivery",
             "claim": "Sample Person Private", "status": "confirmed", "retrieved_at": "2026-10-25T09:00:00Z",
             "independence_group": "mock:issuer"},
        ]}
    model = {"rubric_track": "commercial", "counterevidence": [], "next_steps": [], "evidence": [],
             "missing_reasons": [], **{k: _node() for k in research._COMMERCIAL_SECTIONS},
             "company_dimensions": {k: _node() for k in company.DIMENSIONS}}
    model["company_dimensions"]["market_direction"] = _node("面向零售财务的对账工具", "confirmed", [{"url": URL}])
    monkeypatch.setattr(collab.sources, "collect", lambda *a_: {"observations": [a]})
    monkeypatch.setattr(research._providers, "llm_status", lambda *a_: {"configured": True})
    monkeypatch.setattr(research._providers, "chat", lambda *a_, **k_: {"content": json.dumps(model)})
    result = runner.execute("daily", "2026-10-26", live=True, collab=collab,
                            store_path=str(tmp_path / "s.sqlite"), out_dir=str(tmp_path / "out"))
    raw = Path(result["json"]).read_text()
    p = next(iter(json.loads(raw)["company_profiles"].values()))
    assert p["research_status"] == "complete"
    assert p["covered_dimensions"] == 2
    assert p["dimensions"]["market_direction"]["status"] == "tentative"
    assert "Sample Person Private" not in raw and URL + "/person" not in raw


def test_offline_profile_visible_in_html_json_and_replay(tmp_path, monkeypatch):
    opts = {"store_path": str(tmp_path / "store.sqlite"), "out_dir": str(tmp_path / "out")}
    result = runner.execute("daily", "2026-10-26", **opts)
    data = json.loads(Path(result["json"]).read_text())
    page = Path(result["html"]).read_text()
    assert data["meta"]["simulated_sample"]
    assert set(data["company_profiles"]) == {"company:domain:reconcile.example"}
    profile = next(iter(data["company_profiles"].values()))
    assert profile["covered_dimensions"] == 1
    assert profile["research_status"] == "not_configured"
    assert profile["focus_event"] == "launch"
    assert profile["priority_gap_dimension"] == "customer_scale"
    assert profile["dimensions"]["customer_scale"]["status"] == "unknown"
    assert "来源披露 1/5 · 待核验判断 0/5" in page
    assert all(label in page for label, _ in company.DIMENSIONS.values())
    assert page.count("五维研判 ·") == 1
    replay = runner.replay(result["run_id"], **opts)
    assert Path(replay["html"]).read_text() == page
    def unexpected_collect(*args):
        raise AssertionError("completed window fetched again")
    monkeypatch.setattr(runner._default_collab().sources, "collect", unexpected_collect)
    again = runner.execute("daily", "2026-10-26", **opts)
    assert again["redelivered"] and again["content_sha256"] == result["content_sha256"]


def test_handoff_and_readout_follow_confirmed_funding_not_future_launch(tmp_path, monkeypatch):
    collab = runner._default_collab()
    observation = {"entity_type": "company", "title": "Company Demo", "source": "mock", "native_id": "demo-f",
                   "url": URL, "identifiers": {"domain": "reconcile.example"},
                   "source_published": "2026-10-25T08:00:00Z", "observed_at": "2026-10-25T09:00:00Z",
                   "payload": {"events": [{"event_type": "funding", "occurred_at": "2026-10-25", "status": "confirmed"},
                                          {"event_type": "launch", "occurred_at": "2026-10-26", "status": "confirmed"}]},
                   "evidence": [{"url": URL, "claim": "公司面向零售财务提供对账工具。", "status": "confirmed",
                                 "dimension": "market_direction", "retrieved_at": "2026-10-25T09:00:00Z",
                                 "independence_group": "mock:issuer"}]}
    monkeypatch.setattr(collab.sources, "collect", lambda *a_: {"observations": [observation]})
    result = runner.execute("daily", "2026-10-26", collab=collab,
                            store_path=str(tmp_path / "s.sqlite"), out_dir=str(tmp_path / "out"))
    report = json.loads(Path(result["json"]).read_text())
    p = next(iter(report["company_profiles"].values()))
    assert (p["focus_event"], p["lead_dimension"], p["priority_gap_dimension"]) == (
        "funding", "market_direction", "financial_strength")
    assert "已宣布、已交割还是已到账" in p["readout"]
    assert any("已宣布、已交割还是已到账" in h.get("note", "") for h in report["handoffs"])
    assert p["source_observed_dimensions"] == 1 and p["tentative_dimensions"] == 0
    assert len(p["dimensions"]) == 5


def test_event_focus_ignores_imprecise_and_unverified_events():
    win = {"start": "2026-10-25T00:00:00+08:00", "end": "2026-10-26T00:00:00+08:00"}
    launch = {"event_type": "launch", "occurred_at": "2026-10-25", "status": "confirmed"}
    invalid = [{**launch, "status": "reported_unverified"}, {**launch, "occurred_precision": "month"},
               {**launch, "occurred_at": "2026-10-25T16:00:00Z"}]
    assert company.window_focus({"events": invalid}, win) is None
    assert company.window_focus({"events": [*invalid, launch]}, win) == "launch"
    assert company.build_profile([], None, "offline", "launch")["priority_gap_dimension"] == "customer_scale"


def test_snapshot_uses_resolved_identity_and_excludes_future_observation(tmp_path):
    db = store.RadarStore(str(tmp_path / "s.sqlite"))
    a = {"entity_type": "company", "title": "Company Demo", "source": "fixture", "native_id": "1", "url": URL,
         "identifiers": {"domain": "reconcile.example"}, "source_published": "2026-10-25T08:00:00Z",
         "source_updated": "2026-10-25T08:00:00Z", "observed_at": "2026-10-25T09:00:00Z", "evidence": []}
    b = {**a, "native_id": "2", "title": "Changed article headline", "url": URL + "/new",
         "source_published": "2026-10-27T08:00:00Z", "source_updated": "2026-10-27T08:00:00Z",
         "identifiers": {"github": "sample/sample", "domain": "reconcile.example"}}
    db.process([a, b], {"start": "2026-10-25T00:00:00Z", "end": "2026-10-28T00:00:00Z"})
    rows = db.research_observations("company:domain:reconcile.example", "2026-10-26T00:00:00Z")
    assert len(rows) == 1 and rows[0]["native_id"] == "1"
    assert research._entity_key(rows[0]) == "company:domain:reconcile.example"
    db.close()
