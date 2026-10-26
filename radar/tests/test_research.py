"""Research enrich tests: L0 deterministic, rubric tracks, no keyword DD."""
from __future__ import annotations

import json

import pytest

from radar import research
from radar.tests._util import make_budget, make_test_config


def _fixture_observations():
    from radar import sources
    from radar.timewindows import make_window
    cfg = make_test_config()
    win = make_window("daily", "2026-10-26", "Asia/Shanghai", lookback_days=3)
    out = sources.collect(cfg, win, {}, make_budget(cfg))
    return out["observations"]


def test_enrich_l0_deterministic_no_llm():
    cfg = make_test_config()
    obs = _fixture_observations()
    budget = make_budget(cfg)
    out = research.enrich(obs, cfg, budget)
    assert "results" in out and "handoffs" in out and "errors" in out
    assert any(h.get("provider") == "llm" for h in out["handoffs"])
    for r in out["results"]:
        assert r["stage"] == "L0"
        assert r["l1"] is None
        assert r["l2"]["status"] == "manual_handoff"
        assert r["l0"]["evidence_count"] >= 1
        assert r["l0"]["why_research_now"] is None


def test_track_selection_paper_is_academic():
    paper_group = [{"entity_type": "paper", "title": "x", "identifiers": {"arxiv": "1"}, "payload": {}}]
    assert research._detect_track(paper_group) == "academic"


def test_track_selection_project_is_ambiguous_without_signal():
    proj_group = [{"entity_type": "project", "title": "x", "payload": {}}]
    assert research._detect_track(proj_group) == "ambiguous"


def test_track_selection_software_ambiguous_default():
    sw_group = [{"entity_type": "software", "title": "x",
                 "identifiers": {"github": "o/r"}, "payload": {"description": "x"}}]
    assert research._detect_track(sw_group) == "ambiguous"


def test_track_selection_software_noncommercial_explicit_flag():
    sw_group = [{"entity_type": "software", "title": "x",
                 "payload": {"noncommercial": True}}]
    assert research._detect_track(sw_group) == "academic"


def test_track_selection_software_commercial_explicit_flag():
    sw_group = [{"entity_type": "software", "title": "x",
                 "payload": {"commercial": True}}]
    assert research._detect_track(sw_group) == "commercial"


def test_track_selection_software_license_alone_does_not_flip():
    sw_group = [{"entity_type": "software", "title": "x",
                 "payload": {"license": "CC-BY-4.0", "homepage": "https://x.com"}}]
    assert research._detect_track(sw_group) == "ambiguous"


def test_track_selection_company_is_commercial():
    co_group = [{"entity_type": "company", "title": "x", "payload": {}}]
    assert research._detect_track(co_group) == "commercial"


def test_counterevidence_surfaces_acquired_keyword():
    obs = [{
        "source": "hackernews", "native_id": "1", "url": "https://x",
        "title": "Sample acquired project", "entity_type": "project",
        "identifiers": {"hn": "1"},
        "source_updated": "2026-10-25T00:00:00Z",
        "source_published": "2026-10-25T00:00:00Z",
        "observed_at": "2026-10-26T00:00:00Z",
        "payload": {"summary": ""},
        "evidence": [{"url": "https://x", "retrieved_at": "2026-10-26T00:00:00Z",
                      "claim": "x", "status": "confirmed", "independence_group": "hn"}],
    }]
    inv = research._l0_inventory(obs)
    assert any("acquired" in c["claim"] for c in inv["counterevidence"])


def test_public_record_redacts_contacts():
    from radar.security import public_record
    rec = {
        "display_name": "Sample",
        "contact_public": [{"kind": "official_inbox", "value": "founder@example.com",
                            "source_url": "https://x"}],
        "note": "reach me at founder@example.com or linkedin.com/in/founder",
    }
    out = public_record(rec)
    assert "founder@example.com" not in out["note"]
    assert out["contact_public"] == "[redacted]" or "[redacted]" in str(out["contact_public"])


def test_enrich_output_schema_keys():
    cfg = make_test_config()
    obs = _fixture_observations()
    budget = make_budget(cfg)
    out = research.enrich(obs, cfg, budget)
    for r in out["results"]:
        for k in ("entity_key", "display_name", "entity_type", "stage",
                  "l0", "l1", "l2", "next_steps", "contact_public"):
            assert k in r, f"missing {k}"
        l0 = r["l0"]
        for k in ("anchors", "evidence_urls", "independence_groups",
                  "evidence_count", "identity_confidence",
                  "why_research_now", "counterevidence", "missing_reasons"):
            assert k in l0
        assert l0["identity_confidence"] in ("low", "unknown")


# --- Helpers for L1 schema tests -------------------------------------------

def _assessment(summary=None, status="unverified_model_analysis", evidence=None, missing=None):
    return {"summary": summary, "status": status, "evidence": evidence or [],
            "missing_reasons": missing or []}


def _valid_academic_l1(l0_url="https://x"):
    return json.dumps({
        "rubric_track": "academic",
        "originality": _assessment("x"),
        "demand": _assessment(None, "unknown", missing=["n/a"]),
        "alternatives": _assessment(None, "unknown", missing=["n/a"]),
        "validation": _assessment("x"),
        "traction": _assessment("x"),
        "research_stage": _assessment("preprint", "confirmed",
                                      evidence=[{"url": l0_url, "source": "arxiv"}]),
        "method_reproducibility": _assessment(None, "unknown", missing=["n/a"]),
        "independent_reproduction": _assessment(None, "unknown", missing=["n/a"]),
        "project_continuity": _assessment("x"),
        "open_license": _assessment("x"),
        "counterevidence": [],
        "next_steps": ["human review"],
        "missing_reasons": [],
        "evidence": [{"url": l0_url, "source": "arxiv"}],
    })


def _obs_group(url="https://x", etype="paper"):
    return [{"entity_type": etype, "title": "T", "identifiers": {"arxiv": "1"},
             "source": "arxiv", "native_id": "1", "url": url,
             "source_updated": "2026-10-25T00:00:00Z",
             "source_published": "2026-10-25T00:00:00Z",
             "observed_at": "2026-10-26T00:00:00Z",
             "payload": {}, "evidence": []}]


def _llm_cfg():
    from radar import providers
    import os
    monkeypatch_env = pytest.MonkeyPatch()
    monkeypatch_env.setenv("RADAR_LLM_API_KEY", "sk-test")
    monkeypatch_env.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch_env.setenv("RADAR_LLM_MODEL", "test-model")
    monkeypatch_env.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["research"]["search_provider"] = "none"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    return cfg, monkeypatch_env


def test_l1_calls_web_search_when_configured(monkeypatch):
    from radar import providers
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    monkeypatch.setenv("RADAR_SEARCH_API_KEY", "serper-test")
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["research"]["search_provider"] = "serper"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    cfg["budget"]["prices"]["search"] = {"usd_per_request": 0.01}

    search_calls = []
    monkeypatch.setattr(providers, "web_search",
                        lambda q, c, b, stage=None, num=5: (search_calls.append(q) or
                        {"organic": [{"title": "lead", "link": "https://x/y", "snippet": "s"}]}))
    payload_seen = {}
    monkeypatch.setattr(providers, "chat",
                        lambda messages, c, b, stage=None, max_output_tokens=1024:
                            (payload_seen.update(user=messages[1]["content"]) or
                             {"content": _valid_academic_l1("https://arxiv.org/abs/99.9999"),
                              "usage": {}, "model": "m", "usage_unknown": True}))
    obs = [{"entity_type": "paper", "title": "Test Paper X",
            "identifiers": {"arxiv": "99.9999"},
            "source": "arxiv", "native_id": "1", "url": "https://arxiv.org/abs/99.9999",
            "source_updated": "2026-10-25T00:00:00Z",
            "source_published": "2026-10-25T00:00:00Z",
            "observed_at": "2026-10-26T00:00:00Z",
            "payload": {}, "evidence": []}]
    l1, handoff, err = research._l1_call(obs, "academic", cfg, make_budget(cfg))
    assert search_calls
    assert len(search_calls) == 2
    assert "Test Paper X" in search_calls[0]
    assert "search_leads" in payload_seen["user"]
    assert "unverified" in payload_seen["user"].lower()
    assert l1 is not None
    assert l1["tentative"] is True
    assert l1["human_verification_required"] is True


def test_l1_search_missing_emits_handoff(monkeypatch):
    from radar import providers
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    monkeypatch.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["research"]["search_provider"] = "none"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    monkeypatch.setattr(providers, "chat", lambda *a, **k:
                        {"content": _valid_academic_l1("https://x"),
                         "usage": {}, "model": "m", "usage_unknown": False})
    l1, handoff, err = research._l1_call(_obs_group(), "academic", cfg, make_budget(cfg))
    assert handoff is not None and handoff["provider"] == "search"
    assert l1 is not None and l1["search_leads_used"] == 0
    assert l1["schema_validation"]["status"] == "ok"


def test_l1_rejects_missing_required_sections(monkeypatch):
    from radar import providers
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    monkeypatch.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["research"]["search_provider"] = "none"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    monkeypatch.setattr(providers, "chat", lambda *a, **k:
                        {"content": '{"overall_readiness_for_L2": "go"}',
                         "usage": {}, "model": "m", "usage_unknown": False})
    l1, handoff, err = research._l1_call(_obs_group(), "academic", cfg, make_budget(cfg))
    assert l1 is None
    assert err["reason"] == "validation_failed"
    assert "missing required" in err["message"]


def test_l1_rejects_confirmed_claim_without_evidence_url(monkeypatch):
    """A section with status=confirmed but empty evidence list -> rejected."""
    from radar import providers
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    monkeypatch.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["research"]["search_provider"] = "none"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    bad = json.loads(_valid_academic_l1("https://x"))
    bad["traction"] = {"summary": "raised $10M", "status": "confirmed", "evidence": []}
    monkeypatch.setattr(providers, "chat", lambda *a, **k:
                        {"content": json.dumps(bad),
                         "usage": {}, "model": "m", "usage_unknown": False})
    l1, handoff, err = research._l1_call(_obs_group(), "academic", cfg, make_budget(cfg))
    assert l1 is None
    assert err["reason"] == "validation_failed"
    assert "traction" in err["message"]
    assert "evidence list is empty" in err["message"]


def test_l1_rejects_confirmed_citing_url_not_in_l0(monkeypatch):
    """Confirmed claim citing a URL not in L0 evidence (e.g. a search-lead URL)
    must be rejected."""
    from radar import providers
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    monkeypatch.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["research"]["search_provider"] = "none"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    bad = json.loads(_valid_academic_l1("https://x"))
    bad["traction"] = {"summary": "x", "status": "confirmed",
                       "evidence": [{"url": "https://search-lead.example.com/fake",
                                     "source": "serper"}]}
    monkeypatch.setattr(providers, "chat", lambda *a, **k:
                        {"content": json.dumps(bad),
                         "usage": {}, "model": "m", "usage_unknown": False})
    l1, handoff, err = research._l1_call(_obs_group(), "academic", cfg, make_budget(cfg))
    assert l1 is None
    assert err["reason"] == "validation_failed"
    assert "not in L0 evidence" in err["message"]


def test_l1_rejects_rubric_track_override(monkeypatch):
    from radar import providers
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    monkeypatch.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["research"]["search_provider"] = "none"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    bad = json.loads(_valid_academic_l1("https://x"))
    bad["rubric_track"] = "commercial"
    monkeypatch.setattr(providers, "chat", lambda *a, **k:
                        {"content": json.dumps(bad),
                         "usage": {}, "model": "m", "usage_unknown": False})
    l1, handoff, err = research._l1_call(_obs_group(), "academic", cfg, make_budget(cfg))
    assert l1 is None
    assert err["reason"] == "validation_failed"
    assert "rubric_track" in err["message"]


def test_l1_commercial_requires_commercial_sections(monkeypatch):
    """Academic rubric output fed to commercial track must fail on missing
    commercial-only sections (business_model, license_compliance, partnership_truth)."""
    from radar import providers
    monkeypatch.setenv("RADAR_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("RADAR_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("RADAR_LLM_MODEL", "test-model")
    monkeypatch.delenv("RADAR_SEARCH_API_KEY", raising=False)
    cfg = make_test_config()
    cfg["research"]["llm_provider"] = "openai_compatible"
    cfg["research"]["search_provider"] = "none"
    cfg["budget"]["daily"]["input_tokens"] = 100000
    cfg["budget"]["daily"]["output_tokens"] = 100000
    cfg["budget"]["prices"]["model"] = {
        "input_per_1m_tokens": 1.0, "output_per_1m_tokens": 2.0,
        "cache_read_per_1m_tokens": 0.0, "cache_write_per_1m_tokens": 0.0,
    }
    # Academic output has no business_model / license_compliance / partnership_truth.
    monkeypatch.setattr(providers, "chat", lambda *a, **k:
                        {"content": _valid_academic_l1("https://github.com/acme"),
                         "usage": {}, "model": "m", "usage_unknown": False})
    obs = _obs_group(url="https://github.com/acme", etype="company")
    l1, handoff, err = research._l1_call(obs, "commercial", cfg, make_budget(cfg))
    assert l1 is None
    assert err["reason"] == "validation_failed"
    assert "business_model" in err["message"]
