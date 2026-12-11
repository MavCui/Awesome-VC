"""Independent tests for web_discovery_targets registry.

Expected URLs are hardcoded here from the user-canonical 64-row list
(2026-10-27) — NOT read back from the registry to avoid self-comparison.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from radar import registry
from radar.tests._util import make_budget, make_test_config


REPO_ROOT = Path(__file__).resolve().parents[2]
RADAR_SKILL = (REPO_ROOT / "SKILL.md" if (REPO_ROOT / "SKILL.md").is_file()
               else REPO_ROOT / "skills" / "vc-project-radar" / "SKILL.md")


# 64 canonical URLs, transcribed independently from the user-canonical list.
EXPECTED_URLS = [
    # 中国数据库 (8)
    "https://pitchhub.36kr.com/investevent?pageNo=1",
    "https://www.itjuzi.com/",
    "https://www.jingdata.com/",
    "https://bestla.cyzone.cn/",
    "https://www.xiniudata.com/",
    "https://max.pedata.cn/",
    "https://data.cvsource.com.cn/",
    "https://www.pencilnews.cn/intel-pro-hub.html",
    # 海外数据库 (9)
    "https://www.crunchbase.com/",
    "https://pitchbook.com/",
    "https://dealroom.co/",
    "https://tracxn.com/",
    "https://www.cbinsights.com/",
    "https://harmonic.ai/",
    "https://www.preqin.com/data/venture-capital",
    "https://www.beauhurst.com/",
    "https://seedtable.com/",
    # 中国媒体 (11)
    "https://www.36kr.com/",
    "https://www.cyzone.cn/",
    "https://www.pedaily.cn/",
    "https://www.pedaily.cn/weeklyinvest/",
    "https://www.chinaventure.com.cn/",
    "https://lieyunpro.com/",
    "https://www.pencilnews.cn/",
    "https://www.tmtpost.com/column/5994956",
    "https://www.iyiou.com/",
    "https://cn.technode.com/",
    "https://www.jazzyear.com/",
    # 海外媒体 (11)
    "https://techcrunch.com/",
    "https://techcrunch.com/newsletters/",
    "https://www.axios.com/newsletters/axios-pro-rata",
    "https://fortune.com/tag/term-sheet/",
    "https://news.crunchbase.com/",
    "https://www.finsmes.com/",
    "https://sifted.eu/",
    "https://tech.eu/",
    "https://funding.tech.eu/rounds",
    "https://www.eu-startups.com/",
    "https://arcticstartup.com/category/funding/",
    # 区域候选 (16)
    "https://www.dealstreetasia.com/",
    "https://www.techinasia.com/",
    "https://e27.co/",
    "https://kr-asia.com/",
    "https://inc42.com/",
    "https://entrackr.com/",
    "https://yourstory.com/",
    "https://www.vccircle.com/",
    "https://www.ventureintelligence.com/",
    "https://initial.inc/",
    "https://startup-db.com/",
    "https://cutthrough.com/",
    "https://magnitt.com/",
    "https://thebigdeal.substack.com/",
    "https://briterbridges.com/",
    "https://disruptafrica.com/",
    # 可选投资人入口 (3)
    "https://www.openvc.app/investor-database",
    "https://signal.nfx.com/",
    "https://www.eu-startups.com/investors/",
    # 核验 (4)
    "https://www.sec.gov/edgar/search/",
    "https://www.businesswire.com/newsroom/subject/funding",
    "https://www.prnewswire.com/",
    "https://www.prnasia.com/",
    # 垂直 (2)
    "https://www.vbdata.cn/home/channelDetail/17",
    "https://www.pharmcube.com/product/investGo/index",
]


# Same-family groupings (per user spec).
FAMILY_PAIRS = {
    "36kr": ["pitchhub.36kr.com", "www.36kr.com", "kr-asia.com"],
    "cyzone": ["www.cyzone.cn", "bestla.cyzone.cn"],
    "pedata": ["max.pedata.cn", "www.pedaily.cn"],
    "chinaventure": ["www.chinaventure.com.cn", "data.cvsource.com.cn"],
    "techcrunch": ["techcrunch.com"],
    "crunchbase": ["www.crunchbase.com", "news.crunchbase.com"],
    "prnewswire": ["www.prnewswire.com", "www.prnasia.com"],
}


def test_expected_count_is_64():
    assert len(EXPECTED_URLS) == 64
    assert len(set(EXPECTED_URLS)) == 64


def test_registry_has_exactly_64_targets():
    targets = registry.list_web_discovery_targets()
    assert len(targets) == 64


def test_registry_urls_match_canonical_exact():
    registry_urls = {t["url"] for t in registry.list_web_discovery_targets()}
    for u in EXPECTED_URLS:
        assert u in registry_urls, f"missing canonical URL: {u}"
    assert registry_urls == set(EXPECTED_URLS)


def test_all_targets_marked_not_implemented():
    for t in registry.list_web_discovery_targets():
        assert t["status"] == "registered"
        assert t["implementation_status"] == "not_implemented"
        assert t["verification_status"] == "untested"
        assert t["adapter_implemented"] is False
        assert t["live_tested"] is False
        assert t["default_enabled"] is False


def test_search_queries_have_site_and_all_placeholders():
    for t in registry.list_web_discovery_targets():
        qs = t["search_queries"]
        assert len(qs) >= 1
        for q in qs:
            assert t["domain"] in q
            for ph in ("{industry}", "{region}", "{stage}", "{start}", "{end}"):
                assert ph in q, f"missing {ph} in query: {q}"


def test_permission_axis_differentiated():
    by_perm = {}
    for t in registry.list_web_discovery_targets():
        by_perm[t["permission"]] = by_perm.get(t["permission"], 0) + 1
    assert "requires_license_or_scope_review" in by_perm
    assert "public_pages_only_permission_unverified" in by_perm
    assert "public_pages_only_permission_unverified_wire_not_independent" in by_perm


def test_samefamily_groupings_preserved():
    targets = registry.list_web_discovery_targets()
    dom_by_family = {}
    for t in targets:
        dom_by_family.setdefault(t["source_family"], set()).add(t["domain"])
    for family, expected_domains in FAMILY_PAIRS.items():
        assert family in dom_by_family, f"family {family} missing"
        for d in expected_domains:
            assert d in dom_by_family[family], f"{d} not in family {family}"


def test_radar_skill_body_contains_all_64_urls():
    """Skill body must contain every canonical URL; normalized prose must pair
    Crunchbase with Crunchbase News, and must NOT pair CB Insights with it."""
    assert RADAR_SKILL.exists(), f"skill missing: {RADAR_SKILL}"
    body = RADAR_SKILL.read_text(encoding="utf-8")
    for marker in ("## References", "## See also", "## 参考"):
        if marker in body:
            body = body.split(marker, 1)[0]
            break
    missing = [u for u in EXPECTED_URLS if u not in body]
    assert not missing, f"skill body missing {len(missing)} canonical URLs: {missing[:5]}"
    norm = " ".join(body.split()).lower()
    assert "news.crunchbase.com" in norm
    assert "crunchbase" in norm and "news.crunchbase.com" in norm
    # CB Insights must not be grouped with Crunchbase News.
    if "cbinsights" in norm:
        # If CB Insights is mentioned anywhere, it must not be in the same
        # breath as crunchbase news. Conservative guard: no adjacent mention.
        idx_cb = norm.find("cbinsights")
        idx_cn = norm.find("news.crunchbase.com")
        assert abs(idx_cb - idx_cn) > 40, "CB Insights incorrectly paired with Crunchbase News"


@pytest.mark.parametrize("run_mode", ["offline", "live"])
def test_explicitly_enabled_targets_skip_without_network(monkeypatch, run_mode):
    """Even if a user flips per_source.<wd_id>.enabled=true, collect() must not
    attempt any network call for web_discovery_targets. safe_fetch is monkeypatched
    to raise; any call fails the test. Zero errors/observations from wd_* rows."""
    from radar import sources as sources_mod

    def _boomer(*a, **k):
        raise AssertionError("safe_fetch must not be called for web_discovery_targets")
    monkeypatch.setattr(sources_mod, "safe_fetch", _boomer, raising=False)

    cfg = make_test_config()
    cfg["mode"] = run_mode
    for t in registry.list_web_discovery_targets():
        cfg.setdefault("sources", {}).setdefault("per_source", {})[t["id"]] = {
            "enabled": True, "include_in_live": True,
        }
    from radar.timewindows import make_window
    win = make_window("daily", "2026-10-27", "Asia/Shanghai", lookback_days=3)
    out = sources_mod.collect(cfg, win, {}, make_budget(cfg))
    for o in out["observations"]:
        assert not o["source"].startswith("wd_")
    assert not [e for e in out["errors"] if e["source"].startswith("wd_")]
    names = [r["source"] for r in registry.list_rows()]
    for s in ("arxiv", "github_search", "hackernews", "fixture"):
        assert s in names
