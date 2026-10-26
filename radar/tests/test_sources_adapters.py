"""Unit tests for individual source adapters with mocked safe_fetch."""
from __future__ import annotations

import base64
import json

import pytest

from radar import sources
from radar.tests._util import make_budget, make_test_config, make_test_window


# --- Canned payloads --------------------------------------------------------

ARXIV_XML = b"""<?xml version='1.0' encoding='utf-8'?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2610.00001v1</id>
    <updated>2026-10-25T08:00:00Z</updated>
    <published>2026-10-24T12:00:00Z</published>
    <title>Sample paper on agent evals</title>
    <summary>We benchmark small agents.</summary>
    <author><name>Alice Researcher</name></author>
    <author><name>Bob Researcher</name></author>
    <primary_category term="cs.AI"/>
    <arxiv:doi xmlns:arxiv="http://arxiv.org/schemas/atom">10.1234/sample</arxiv:doi>
  </entry>
</feed>
"""

GITHUB_JSON = json.dumps({
    "total_count": 1,
    "items": [{
        "id": 12345,
        "full_name": "sample-org/sample-repo",
        "html_url": "https://github.com/sample-org/sample-repo",
        "description": "Sample repo",
        "created_at": "2026-09-01T00:00:00Z",
        "updated_at": "2026-10-25T00:00:00Z",
        "pushed_at": "2026-10-25T01:00:00Z",
        "stargazers_count": 42,
        "language": "Python",
        "topics": ["llm", "agent"],
        "fork": False,
        "license": {"spdx_id": "Apache-2.0"},
        "homepage": "https://example.com",
        "owner": {"login": "sample-org", "type": "Organization"},
    }],
}).encode("utf-8")

HN_JSON = json.dumps({
    "nbHits": 1,
    "hits": [{
        "objectID": "999",
        "title": "Show HN: sample",
        "url": "https://example.com",
        "created_at": "2026-10-25T09:00:00Z",
        "points": 10,
        "author": "sampler",
        "num_comments": 2,
    }],
}).encode("utf-8")


class FakeResp(dict):
    def __init__(self, body: bytes, status: int = 200):
        super().__init__(body=body, status=status,
                         url="https://example.com", headers={})


@pytest.fixture
def patched_fetch(monkeypatch):
    calls = []

    def _fake(url, headers=None, timeout=20, max_bytes=2_000_000):
        calls.append(url)
        if "arxiv.org" in url:
            return FakeResp(ARXIV_XML, 200)
        if "api.github.com" in url:
            return FakeResp(GITHUB_JSON, 200)
        if "hn.algolia.com" in url:
            return FakeResp(HN_JSON, 200)
        return FakeResp(b"not found", 404)

    monkeypatch.setattr(sources, "safe_fetch", _fake)
    return calls


def test_arxiv_adapter_parses(patched_fetch):
    cfg = make_test_config()
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    obs, cursor, meta = sources._adapter_arxiv(
        {"source": "arxiv"}, {}, win, None, budget, cfg)
    assert len(obs) == 1
    o = obs[0]
    assert o["source"] == "arxiv"
    assert o["entity_type"] == "paper"
    assert o["identifiers"]["arxiv"] == "2610.00001"
    assert o["identifiers"]["doi"] == "10.1234/sample"
    # Source timing preserved from source, not observed_at.
    assert o["source_published"] == "2026-10-24T12:00:00Z"
    assert o["source_updated"] == "2026-10-25T08:00:00Z"
    assert o["title"] == "Sample paper on agent evals"


def test_github_adapter_parses_and_marks_cumulative_stars(patched_fetch):
    cfg = make_test_config()
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    obs, cursor, meta = sources._adapter_github(
        {"source": "github_search"}, {"queries": ["topic:llm"]}, win, None, budget, cfg)
    assert len(obs) == 1
    o = obs[0]
    assert o["identifiers"]["github"] == "sample-org/sample-repo"
    assert o["payload"]["stars_cumulative"] == 42
    assert o["payload"]["stars_is_cumulative_not_delta"] is True


def test_hn_adapter_parses(patched_fetch):
    cfg = make_test_config()
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    obs, cursor, meta = sources._adapter_hackernews(
        {"source": "hackernews"}, {}, win, None, budget, cfg)
    assert len(obs) == 1
    o = obs[0]
    assert o["identifiers"]["hn"] == "999"
    assert o["payload"]["points_are_cumulative_not_delta"] is True


def test_http_429_classified_as_rate_limited(monkeypatch):
    monkeypatch.setattr(sources, "safe_fetch",
                        lambda *a, **k: FakeResp(b"rate limited", 429))
    cfg = make_test_config()
    cfg["mode"] = "live"  # allow the live adapter to run
    cfg["sources"]["per_source"]["arxiv"] = {"enabled": True}
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    arxiv_err = [e for e in out["errors"] if e["source"] == "arxiv"]
    assert arxiv_err, out["errors"]
    assert arxiv_err[0]["reason"] == "rate_limited"


def test_parse_error_classified(monkeypatch):
    monkeypatch.setattr(sources, "safe_fetch",
                        lambda *a, **k: FakeResp(b"<not xml>", 200))
    cfg = make_test_config()
    cfg["mode"] = "live"
    cfg["sources"]["per_source"]["arxiv"] = {"enabled": True}
    win = make_test_window("2026-10-26", "daily")
    budget = make_budget(cfg)
    out = sources.collect(cfg, win, {}, budget)
    arxiv_err = [e for e in out["errors"] if e["source"] == "arxiv"]
    assert arxiv_err
    assert arxiv_err[0]["reason"] == "parse_failed"
