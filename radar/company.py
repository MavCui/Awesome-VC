"""Five-dimension, evidence-first public company profiles (not quality scores)."""
from __future__ import annotations

from urllib.parse import urlsplit

from .models import parse_dt

RUBRIC_VERSION = "1.1"
DIMENSIONS = {
    "market_direction": ("业务方向", "目标客户、产品解决的问题和收费方式"),
    "customer_scale": ("客户体量", "付费客户数量与规模、试点转正或复购"),
    "leadership_execution": ("创始人能力", "与当前赛道相关的产品落地或商业化交付记录"),
    "team_execution": ("人员素质", "研发、产品及交付等关键职能覆盖与团队交付记录"),
    "financial_strength": ("资金实力", "有出处的融资状态、现金储备或可运营周期"),
}

# People-related dimensions never export free-form model/provider text or raw URLs.
# These phrases describe company-level work, not personal profiles or attributes.
EXECUTION_SIGNALS = {
    "leadership_execution": {
        "relevant_delivery": "公开材料记录了与当前业务相关的产品交付经历。",
        "commercial_execution": "公开材料记录了将相关产品推进到商业化的经历。",
        "technical_execution": "公开材料记录了与当前业务相关的技术落地经历。",
    },
    "team_execution": {
        "functional_coverage": "公开材料显示团队具备关键职能覆盖。",
        "delivery_track_record": "公开材料记录了团队的产品或客户交付。",
        "delivery_capacity_gap": "公开材料披露了关键交付职能缺口。",
    },
}

RESEARCH_STATUS = {
    "not_configured": "未配置研判服务", "offline": "离线模式未调用研判服务",
    "provider_error": "研判未完成", "complete": "已完成轻研判，判断仍待核验",
    "insufficient_evidence": "已有资料尚不能支持判断",
}


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _public_link(url):
    if not isinstance(url, str):
        return False
    try:
        p = urlsplit(url)
        return p.scheme in ("https", "http") and bool(p.hostname) and not (p.username or p.password)
    except ValueError:
        return False


def _ref(ev):
    # Keep only fields that are useful on a public, company-level citation.
    return {k: ev[k] for k in ("url", "retrieved_at", "independence_group") if ev.get(k)}


_EVENT_FOCUS = {
    "funding": ("financial_strength", "customer_scale", "market_direction"),
    "launch": ("customer_scale", "market_direction", "team_execution"),
    "customer_win": ("customer_scale", "team_execution", "market_direction"),
    "partnership": ("customer_scale", "team_execution", "market_direction"),
}
_EVENT_VERIFY = {
    "funding": {"financial_strength": "本轮融资是已宣布、已交割还是已到账"},
    "launch": {"customer_scale": "新产品已有多少真实试点，其中多少转为付费"},
    "customer_win": {"customer_scale": "新增客户是签署意向、进入试点，还是已签付费合同"},
    "partnership": {"customer_scale": "合作是否已部署或付费，而非仅签署意向"},
}


def window_focus(entity: dict, window: dict) -> str | None:
    """Only dated, supported event types inside the reporting window set focus."""
    start, end = parse_dt(window["start"]), parse_dt(window["end"])
    choices = []
    for event in entity.get("events") or []:
        kind = event.get("event_type")
        if (kind not in _EVENT_FOCUS or event.get("status") != "confirmed"
                or (event.get("occurred_precision") or "day") not in ("day", "datetime", "second")):
            continue
        try:
            occurred = parse_dt(event["occurred_at"])
            if occurred.tzinfo is None:
                occurred = occurred.replace(tzinfo=end.tzinfo)
            if start <= occurred < end:
                choices.append((occurred, kind))
        except (KeyError, TypeError, ValueError):
            continue
    return max(choices)[1] if choices else None


def build_profile(observations: list, l1: dict | None, research_status: str,
                  focus_event: str | None = None) -> dict:
    """Combine explicit L0 evidence and validated L1; never infer from keywords.

    L0 can use adapter-tagged business evidence (dimension, claim, provenance).
    Untagged listing evidence is never repurposed into a business judgment.
    A model's anchored interpretation is tentative, not a promoted source fact.
    """
    raw = (l1 or {}).get("company_dimensions") or {}
    dimensions = {}
    for key, (label, check) in DIMENSIONS.items():
        approved_signals = EXECUTION_SIGNALS.get(key)
        row = {"label": label, "status": "unknown", "summary": None, "evidence": [], "verify": check}
        matches = []
        for obs in observations:
            for ev in obs.get("evidence") or []:
                if (ev.get("dimension") != key or ev.get("status") not in ("confirmed", "contradicted")
                    or not _public_link(ev.get("url"))):
                    continue
                signal = ev.get("signal_kind")
                summary = (approved_signals.get(signal) if approved_signals and isinstance(signal, str)
                           else (None if approved_signals else _text(ev.get("claim"))))
                if summary:
                    matches.append((summary, ev))
        # Explicit contradiction is a conflict; complementary facts need not be.
        if matches:
            statements = list(dict.fromkeys(s for s, _ in matches))
            conflict = any(e.get("status") == "contradicted" for _, e in matches)
            refs = []
            for _, ev in matches:
                ref = _ref(ev)
                if ref not in refs:
                    refs.append(ref)
            row.update(status="source_conflict" if conflict else "source_observed",
                       summary=("相关披露的口径或结论待核对。" if conflict else
                                "；".join(s.rstrip("。；") for s in statements[:2]) + "。"),
                       evidence=[] if approved_signals else refs[:3])
        elif (node := raw.get(key)) and node.get("status") == "confirmed":
            summary = (approved_signals.get(node.get("signal_kind")) if approved_signals
                       else _text(node.get("summary")))
            if summary:
                row.update(status="tentative", summary=summary,
                           evidence=[] if approved_signals else [_ref(e) for e in node["evidence"][:3]])
        dimensions[key] = row

    focus = _EVENT_FOCUS.get(focus_event, ())
    order = tuple(dict.fromkeys((*focus, *DIMENSIONS)))
    proven = [k for k in order if dimensions[k]["status"] == "source_observed"]
    tentative = [k for k in order if dimensions[k]["status"] == "tentative"]
    gaps = [k for k in order if dimensions[k]["status"] in ("unknown", "source_conflict", "tentative")]
    if not focus:
        gaps.sort(key=lambda k: dimensions[k]["status"] != "source_conflict")
    gap = gaps[0] if gaps else None
    if gap:
        dimensions[gap]["verify"] = _EVENT_VERIFY.get(focus_event, {}).get(gap, dimensions[gap]["verify"])
    lead = next(iter(proven or tentative), None)
    if lead:
        summary = dimensions[lead]["summary"].rstrip("。！？.!?")
        readout = ("待核验判断：" if lead in tentative else "") + summary + "。"
        if gap:
            readout += f"优先核实{dimensions[gap]['verify']}。"
    elif gap:
        readout = f"公开资料尚不足以形成判断。优先核实{dimensions[gap]['verify']}。"
    else:
        readout = "公开资料尚不足以形成判断。"
    return {"rubric_version": RUBRIC_VERSION, "research_status": research_status,
            "covered_dimensions": len(proven) + len(tentative),
            "source_observed_dimensions": len(proven), "tentative_dimensions": len(tentative),
            "focus_event": focus_event if focus else None, "lead_dimension": lead,
            "priority_gap_dimension": gap, "readout": readout, "dimensions": dimensions}
