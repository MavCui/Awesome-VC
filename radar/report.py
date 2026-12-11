"""Single-page public HTML + JSON report renderer for the VC project radar.

Module C owns this file. The renderer is deliberately stdlib-only and fully
deterministic: every interpolated value is HTML-escaped, contact/private fields
are expected to already have been removed by ``security.public_record``, and no
absolute local path, secret, or network-unsafe URL is ever embedded.

Public report contract (from the frozen design, simplified for the public
artifact):
  * report header carries window, as_of, timezone, baseline flag and mode.
  * three buckets: new discoveries / major updates / historical backfills.
  * pending / uncertainty queue, research/exploration handoff queue.
  * evidence chain, budget waterline, source errors and provider status.
"""

from __future__ import annotations

import html
import json
from typing import Any, Dict, Iterable, List

from .company import DIMENSIONS, RESEARCH_STATUS


# ---------------------------------------------------------------------------
# small rendering helpers
# ---------------------------------------------------------------------------

def _esc(value: Any) -> str:
    """HTML-escape any scalar; None becomes an em dash."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return html.escape(str(value), quote=True)


def _safe_href(url: Any) -> str:
    """Only allow http(s) links; everything else renders as inert text.

    This prevents ``javascript:`` / ``data:`` / local-path injection from any
    observation URL that reaches the public bundle.
    """
    if not isinstance(url, str):
        return ""
    u = url.strip()
    if u.lower().startswith("https://") or u.lower().startswith("http://"):
        return html.escape(u, quote=True)
    return ""


def _badge(text: str, kind: str) -> str:
    return f'<span class="badge {_esc(kind)}">{_esc(text)}</span>'


def _as_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    return []


def _first(d: Any, *keys: str, default: Any = None) -> Any:
    if isinstance(d, dict):
        for k in keys:
            if k in d and d[k] not in (None, "", [], {}):
                return d[k]
    return default


# ---------------------------------------------------------------------------
# entity card (shared across the three buckets)
# ---------------------------------------------------------------------------

def _signal_block(clusters: List[Dict[str, Any]]) -> str:
    """Attached external-attention evidence. Never an independent corroboration."""
    if not clusters:
        return ""
    rows: List[str] = []
    for c in clusters[:3]:
        if not isinstance(c, dict):
            continue
        title = _first(c, "title", default="(signal)")
        lanes = _as_list(c.get("sources"))
        when = str(_first(c, "published_at", default=""))[:10]
        heat = _first(c, "engagement_total", default=None)
        status = _first(c, "status", default="")
        if status not in ("", "ok"):
            kind = "err" if status == "contradicted" else "ok"
            status_chip = f"<span class='chip {kind}'>{_esc(status)}</span>"
        else:
            status_chip = ""
        heat_text = f"{heat:g}" if isinstance(heat, (int, float)) else heat
        meta_bits = [
            " · ".join(_esc(str(x)) for x in lanes[:4]) if lanes else "",
            _esc(when) if when else "",
            f"热度 {_esc(heat_text)}" if heat not in (None, "", 0) else "",
        ]
        meta = " · ".join(b for b in meta_bits if b)
        items = [i for i in _as_list(c.get("items")) if isinstance(i, dict)]
        links: List[str] = []
        for it in items[:2]:
            u = _safe_href(_first(it, "url", default=""))
            if u:
                links.append(f"<a href='{u}' rel='noopener nofollow'>来源 ↗</a>")
        rows.append(
            "<li>"
            f"<strong>{_esc(title)}</strong> {status_chip}"
            f"<div class='muted'>{meta}</div>"
            f"{(' ' + ' · '.join(links)) if links else ''}"
            "</li>"
        )
    return (
        "<div class='sig'>"
        "<h4>外部信号 <span class='muted'>last30days · 注意力仅作线索，不等于独立佐证</span></h4>"
        "<ul class='sig-list'>" + "".join(rows) + "</ul>"
        "</div>"
    )


def _signal_panel(coverage: Dict[str, Any], summary: Dict[str, Any],
                  runs: List[Dict[str, Any]]) -> str:
    coverage = coverage if isinstance(coverage, dict) else {}
    if coverage.get("provider") != "last30days":
        return ""
    status = (coverage.get("status") or coverage.get("blocked")
              or coverage.get("skipped") or ("configured" if coverage.get("configured") else "off"))
    kind = "ok" if status == "ok" else ("warn" if status in ("partial", "skipped", "blocked") else "info")
    blocked = coverage.get("blocked") or coverage.get("skipped") or ""
    lanes = _as_list(coverage.get("lanes_requested"))
    rows: List[str] = []
    for ent in _as_list(coverage.get("entities")):
        if not isinstance(ent, dict):
            continue
        outcome = _first(ent, "outcome", default="?")
        ck = "ok" if outcome == "ok" else ("warn" if outcome == "nothing_solid" else "err")
        rows.append(
            f"<li>{_esc(_first(ent, 'name', 'entity_id', default='?'))}"
            f" <span class='chip {ck}'>{_esc(outcome)}</span>"
            f" <span class='muted'>signals: {_esc(_first(ent, 'signals', default=0))}</span></li>"
        )
    summary = summary if isinstance(summary, dict) else {}
    totals = (
        f"累计信号 {_esc(summary.get('signals', 0))} · "
        f"覆盖实体 {_esc(summary.get('entities', 0))} · "
        f"聚类 {_esc(summary.get('clusters', 0))} · "
        f"引擎运行 {_esc(summary.get('runs', 0))}"
    )
    body = ("<ul class='queue'>" + "".join(rows) + "</ul>") if rows else ""
    run_rows: List[str] = []
    for r in runs[:6]:
        if isinstance(r, dict):
            run_rows.append(
                f"<li>{_esc(_first(r, 'entity_id', default='?'))} · "
                f"<span class='chip'>{_esc(_first(r, 'outcome', default='?'))}</span> · "
                f"{_esc(_first(r, 'schema_version', default=''))}</li>"
            )
    runs_html = ("<ul class='queue'>" + "".join(run_rows) + "</ul>") if run_rows else ""
    return f"""
    <section class="panel">
      <h2>外部信号层 / signal layer <span class="count">last30days</span></h2>
      <div class="badges" style="margin:4px 0 8px;">
        {_badge(str(status), kind)}
        {_badge('schema ' + str(coverage.get('schema_version', '')), 'info')}
        {_badge('lanes: ' + (', '.join(str(x) for x in lanes[:5]) or '—'), 'info')}
        {_badge(blocked, 'err') if blocked else ''}
      </div>
      <p class="meta muted">{totals}。信号为外部注意力线索，未注册为实体、未进入三桶、未参与独立佐证计数。</p>
      {body}
      {runs_html}
    </section>"""


def _company_block(profile: Dict[str, Any] | None) -> str:
    if not isinstance(profile, dict) or not isinstance(profile.get("dimensions"), dict):
        return ""
    status_labels = {"source_observed": "来源披露", "tentative": "待核验判断",
                     "unknown": "待核实", "source_conflict": "口径待核对"}
    rows = []
    for key, (label, check) in DIMENSIONS.items():
        d = profile["dimensions"].get(key) or {}
        status = d.get("status", "unknown")
        summary = d.get("summary") or ("优先核实" + check + "。")
        links = []
        for ev in _as_list(d.get("evidence"))[:3]:
            url = _safe_href(ev.get("url")) if isinstance(ev, dict) else ""
            if url:
                links.append(f"<a href='{url}' rel='noopener nofollow'>来源 {len(links) + 1} ↗</a>")
        rows.append(f"<li><strong>{_esc(label)}</strong> "
                    f"<span class='chip'>{_esc(status_labels.get(status, '待核实'))}</span> "
                    f"{_esc(summary)} {' · '.join(links)}</li>")
    if "source_observed_dimensions" in profile:
        observed = _esc(profile["source_observed_dimensions"])
        tentative = _esc(profile.get("tentative_dimensions", 0))
        coverage = f"来源披露 {observed}/5 · 待核验判断 {tentative}/5"
    else:
        coverage = f"{_esc(profile.get('covered_dimensions', 0))}/5 有依据"
    state = _esc(RESEARCH_STATUS.get(profile.get("research_status"), "研判状态未知"))
    return (f"<p class='company-readout'>{_esc(profile.get('readout'))}</p>"
            f"<details class='company-profile'><summary>五维研判 · {coverage} · {state}</summary>"
            f"<ul class='ev'>{''.join(rows)}</ul></details>")


def _entity_card(entity: Dict[str, Any], bucket_label: str,
                 signal_clusters: List[Dict[str, Any]] | None = None,
                 company_profile: Dict[str, Any] | None = None) -> str:
    name = _first(entity, "name", "title", "display_name", default="(unnamed)")
    etype = _first(entity, "entity_type", default="unknown")
    industry = _first(entity, "primary_industry", default="未标注")
    tags = _as_list(entity.get("tags") or entity.get("secondary_tags"))
    url = _first(entity, "canonical_url", "url", default="")
    reason = _first(entity, "bucket_reason", "reason", default="")
    # pending_review is a list of strings (truthiness = needs review), per A contract.
    pending_review = _as_list(entity.get("pending_review"))
    ev = _as_list(entity.get("evidence"))
    events = _as_list(entity.get("events"))

    tags_html = "".join(_badge(str(t), "tag") for t in tags[:6])
    ev_chips: List[str] = []
    primary_url = url
    for e in ev[:6]:
        if isinstance(e, dict):
            claim = _first(e, "claim", "summary", default="")
            status = _first(e, "status", default="unknown")
            eurl = _first(e, "url", default="")
            retrieved = _first(e, "retrieved_at", default="")
            group = _first(e, "independence_group", default="")
            if not primary_url and eurl:
                primary_url = eurl
            link = (
                f"<a href='{_safe_href(eurl)}' rel='noopener nofollow'>{_esc(eurl)}</a>"
                if _safe_href(eurl) else ""
            )
            meta = " · ".join(x for x in (
                _esc(retrieved)[:10] if retrieved else "",
                f"group:{_esc(group)}" if group else "",
            ) if x)
            tail = f" <span class='muted'>{meta}</span>" if meta else ""
            ev_chips.append(
                f'<li><span class="chip {_esc(status)}">{_esc(status)}</span> '
                f"{_esc(claim)}{tail}"
                f"{('<br>'+link) if link else ''}</li>"
            )
    ev_html = "<ul class='ev'>" + "".join(ev_chips) + "</ul>" if ev_chips else ""

    event_lines: List[str] = []
    for evd in events[:5]:
        if isinstance(evd, dict):
            et = _first(evd, "event_type", default="event")
            when = _first(evd, "occurred_at", "event_occurred_at", default="")
            amt = _first(evd, "amount", default="")
            cur = _first(evd, "currency", default="")
            money = f" · {_esc(amt)} {_esc(cur)}" if amt else ""
            event_lines.append(f"<li>{_esc(et)} · {_esc(when)}{money}</li>")
    events_html = "<ul class='ev small'>" + "".join(event_lines) + "</ul>" if event_lines else ""

    href = _safe_href(primary_url)
    link_html = (
        f"<a class='src' href='{href}' rel='noopener nofollow'>{_esc(primary_url)}</a>"
        if href
        else "<span class='src muted'>no public url</span>"
    )

    pending_badge = _badge(f"待审 {len(pending_review)}", "warn") if pending_review else ""
    return f"""
    <article class="card">
      <header class="card-head">
        <h3>{_esc(name)}</h3>
        <div class="badges">
          {_badge(str(bucket_label), 'bucket')}
          {_badge(str(etype), 'type')}
          {pending_badge}
        </div>
      </header>
      <p class="meta">行业 / sector: <strong>{_esc(industry)}</strong> {tags_html}</p>
      {link_html}
      {f'<p class="reason">{_esc(reason)}</p>' if reason else ''}
      {_company_block(company_profile)}
      {events_html}
      {ev_html}
      {_signal_block(signal_clusters or [])}
    </article>"""


def _bucket_section(title: str, entities: List[Dict[str, Any]], kind: str,
                    signals_by_entity: Dict[str, List[Dict[str, Any]]] | None = None,
                    company_profiles: Dict[str, Any] | None = None) -> str:
    sig_map = signals_by_entity if isinstance(signals_by_entity, dict) else {}
    profiles = company_profiles or {}
    if not entities:
        body = "<p class='empty'>无条目 / none in this window</p>"
    else:
        body = "".join(
            _entity_card(e, title, sig_map.get(str(e.get("entity_id") or "")) or [],
                         profiles.get(e.get("entity_id")))
            for e in entities
        )
    return f"""
    <section class="bucket">
      <h2>{_esc(title)} <span class="count">{len(entities)}</span></h2>
      <div class="grid {_esc(kind)}">{body}</div>
    </section>"""


def _backfill_row(item: Dict[str, Any]) -> str:
    """Historical backfills are EVENT-level rows ({kind, entity_id, title,
    event_type, occurred_at, source}), not entity summaries. Render them as a
    distinct event line so the same entity is not shown twice as if it were a
    separate new discovery."""
    title = _first(item, "title", default="(untitled)")
    etype = _first(item, "event_type", default="observation")
    when = _first(item, "occurred_at", default="")
    src = _first(item, "source", default="")
    eid = _first(item, "entity_id", default="")
    return (
        "<li><strong>" + _esc(title) + "</strong> "
        f'<span class="chip">{_esc(etype)}</span> '
        f'<span class="muted">· {_esc(when)} · {_esc(src)} · {_esc(eid)}</span></li>'
    )


def _backfill_section(title: str, rows: List[Dict[str, Any]], profiles=None, displayed=None) -> str:
    if not rows:
        body = "<p class='empty'>无条目 / none in this window</p>"
    else:
        profiles = profiles or {}
        shown = set(displayed or ())
        lines = []
        for r in rows:
            line = _backfill_row(r)
            eid = r.get("entity_id")
            if eid in profiles and eid not in shown:
                line = line.removesuffix("</li>") + _company_block(profiles[eid]) + "</li>"
                shown.add(eid)
            lines.append(line)
        body = "<ul class='ev'>" + "".join(lines) + "</ul>"
    return f"""
    <section class="bucket">
      <h2>{_esc(title)} <span class="count">{len(rows)}</span></h2>
      {body}
    </section>"""


# ---------------------------------------------------------------------------
# queue / error / budget panels
# ---------------------------------------------------------------------------

def _queue_panel(title: str, items: List[Dict[str, Any]], empty: str) -> str:
    rows: List[str] = []
    for it in items:
        if not isinstance(it, dict):
            rows.append(f"<li>{_esc(it)}</li>")
            continue
        # tolerant: pending rows carry title/reason/source_record_id/note/entity_id;
        # handoff rows carry a nested {handoff:{action,display_name,...}, provider, reason}.
        nested = it.get("handoff") if isinstance(it.get("handoff"), dict) else {}
        who = _first(it, "title", "entity", "name", "topic", default=None) \
            or nested.get("display_name") or nested.get("provider") \
            or nested.get("entity_key") or "(item)"
        why = _first(it, "note", "reason", "missing_reason", default=None) \
            or nested.get("action") or nested.get("handoff") or ""
        env = nested.get("env_required") or []
        env_tail = (
            f' <span class="muted">· needs: {_esc(", ".join(env))}</span>' if env else ""
        )
        src = _first(it, "source_record_id", default="")
        provider = _first(it, "provider", default="")
        tag = f' <span class="muted">[{_esc(provider)}]</span>' if provider else ""
        tail = f' <span class="muted">· {_esc(src)}</span>' if src else ""
        rows.append(
            f"<li><strong>{_esc(who)}</strong>{tag} — {_esc(why)}{env_tail}{tail}</li>"
        )
    body = ("<ul class='queue'>" + "".join(rows) + "</ul>") if rows else f"<p class='empty'>{_esc(empty)}</p>"
    return f"<section class='panel'><h2>{_esc(title)}</h2>{body}</section>"


def _error_panel(errors: List[Dict[str, Any]], providers: Dict[str, Any]) -> str:
    rows: List[str] = []
    for e in errors:
        if isinstance(e, dict):
            src = _first(e, "source", default="?")
            reason = _first(e, "reason", "error", default="unknown")
            msg = _first(e, "message", "detail", default="")
            rows.append(
                f"<li><span class='chip err'>{_esc(reason)}</span> {_esc(src)} — {_esc(msg)}</li>"
            )
    prov_rows: List[str] = []
    for key in ("search_provider", "llm_provider"):
        val = providers.get(key) if isinstance(providers, dict) else None
        state = "not_configured" if (not val or val == "none") else str(val)
        prov_rows.append(
            f"<li>{_esc(key)}: <span class='chip {'warn' if state == 'not_configured' else 'ok'}'>{_esc(state)}</span></li>"
        )
    err_html = ("<ul class='queue'>" + "".join(rows) + "</ul>") if rows else "<p class='empty'>本次无来源错误 / no source errors</p>"
    return f"""
    <section class="panel">
      <h2>来源与服务状态 / source &amp; provider status</h2>
      <ul class="queue">{''.join(prov_rows)}</ul>
      {err_html}
    </section>"""


def _budget_panel(summary: Dict[str, Any]) -> str:
    if not isinstance(summary, dict) or not summary:
        return "<section class='panel'><h2>预算 / budget</h2><p class='empty'>no budget ledger</p></section>"

    def _row(label, d):
        if not isinstance(d, dict):
            return ""
        cells = "".join(
            f"<td>{_esc(d.get(k, ''))}</td>"
            for k in ("requests", "input_tokens", "output_tokens",
                      "cache_read_tokens", "cache_write_tokens", "cost_usd")
        )
        return f"<tr><th>{_esc(label)}</th>{cells}</tr>"

    used = summary.get("used") or {}
    caps = summary.get("caps") or {}
    remaining = summary.get("remaining") or {}
    head = ("<tr><th></th>" + "".join(
        f"<th>{_esc(k)}</th>" for k in (
            "requests", "input_tokens", "output_tokens",
            "cache_read_tokens", "cache_write_tokens", "cost_usd")
    ) + "</tr>")
    table = (
        "<div style='overflow-x:auto;'><table class='btable' style='min-width:520px;'><thead>" + head + "</thead><tbody>"
        + _row("used", used) + _row("cap", caps) + _row("remaining", remaining)
        + "</tbody></table></div>"
    )
    flags = (
        f"<ul class='kv'><li><span class='k'>period</span> {_esc(summary.get('period',''))}</li>"
        f"<li><span class='k'>soft_pct</span> {_esc(summary.get('soft_pct',''))}</li>"
        f"<li><span class='k'>soft_exceeded</span> {_esc(summary.get('soft_exceeded',''))}</li>"
        f"<li><span class='k'>hard_exceeded</span> {_esc(summary.get('hard_exceeded',''))}</li>"
        f"<li><span class='k'>open_reservations</span> {_esc(summary.get('open_reservations',''))}</li></ul>"
    )
    return f"<section class='panel'><h2>预算水位 / budget ledger</h2>{table}{flags}</section>"


# ---------------------------------------------------------------------------
# public entry points
# ---------------------------------------------------------------------------

def render_json(bundle: Dict[str, Any]) -> str:
    """Deterministic, sorted, UTF-8 public JSON string."""
    return json.dumps(bundle, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def render_html(bundle: Dict[str, Any]) -> str:
    meta = bundle.get("meta") if isinstance(bundle.get("meta"), dict) else {}
    window = bundle.get("window") if isinstance(bundle.get("window"), dict) else {}
    buckets = bundle.get("buckets") if isinstance(bundle.get("buckets"), dict) else {}
    pending = _as_list(bundle.get("pending"))
    handoffs = _as_list(bundle.get("handoffs"))
    errors = _as_list(bundle.get("errors"))
    budget_summary = bundle.get("budget") if isinstance(bundle.get("budget"), dict) else {}
    providers = bundle.get("providers") if isinstance(bundle.get("providers"), dict) else {}
    sig_coverage = bundle.get("signal_coverage") if isinstance(bundle.get("signal_coverage"), dict) else {}
    sig_summary = bundle.get("signal_summary") if isinstance(bundle.get("signal_summary"), dict) else {}
    sig_runs = _as_list(bundle.get("signal_runs"))
    sig_map = bundle.get("signals_by_entity") if isinstance(bundle.get("signals_by_entity"), dict) else {}

    mode = _first(meta, "mode", default="offline")
    as_of = _first(meta, "as_of", default="")
    tz = _first(window, "timezone", default="")
    start = _first(window, "start", default="")
    end = _first(window, "end", default="")
    baseline = bool(meta.get("baseline"))
    rid = _first(meta, "run_id", default="")
    generated = _first(meta, "generated_at", default="")
    simulated = bool(meta.get("simulated_sample"))

    baseline_badge = _badge("首次基线 baseline", "ok") if baseline else _badge("增量 incremental", "info")
    mode_badge = _badge(f"mode: {mode}", "info")
    sim_badge = _badge("示例 / SIMULATED SANITIZED SAMPLE", "warn") if simulated else ""

    css = """
    :root{--ink:#1a2233;--muted:#5b6678;--line:#e3e8f0;--bg:#f6f8fb;--card:#fff;--accent:#2456d6;--warn:#b7791f;--err:#c0392b;--ok:#1e7e46;}
    *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;}
    .wrap{max-width:1080px;margin:0 auto;padding:20px 16px 64px;}
    header.hd{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin-bottom:18px;}
    h1{font-size:22px;margin:0 0 6px;} h2{font-size:17px;margin:0 0 10px;} h3{font-size:16px;margin:0;}
    .muted{color:var(--muted);} .row{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:13px;color:var(--muted);}
    .badges{display:flex;flex-wrap:wrap;gap:6px;} .badge{display:inline-block;font-size:12px;padding:2px 8px;border-radius:999px;background:#eef2fb;color:var(--accent);}
    .badge.bucket{background:#e8f0ff;} .badge.warn{background:#fdf3e0;color:var(--warn);} .badge.err{background:#fbe9e7;color:var(--err);} .badge.ok{background:#e6f4ea;color:var(--ok);} .badge.info{background:#eef2f6;color:var(--muted);} .badge.type{background:#f1f3f7;}
    .grid{display:grid;grid-template-columns:1fr;gap:12px;}
    @media(min-width:760px){.grid{grid-template-columns:1fr 1fr;}}
    .card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;}
    .card-head{display:flex;justify-content:space-between;gap:10px;align-items:flex-start;flex-wrap:wrap;}
    .meta{font-size:13px;margin:8px 0;} .reason{font-size:13px;color:var(--muted);margin:6px 0;}
    .src{font-size:12px;word-break:break-all;}
    ul.ev,ul.queue,ul.kv{margin:8px 0 0;padding-left:18px;font-size:13px;} ul.ev.small{color:var(--muted);}
    .chip{display:inline-block;font-size:11px;padding:1px 6px;border-radius:6px;background:#eef2f6;color:var(--muted);} .chip.ok{background:#e6f4ea;color:var(--ok);} .chip.err{background:#fbe9e7;color:var(--err);} .chip.warn{background:#fdf3e0;color:var(--warn);}
    section.bucket{margin:22px 0;} section.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin:14px 0;}
    .count{font-size:13px;color:var(--muted);font-weight:400;} .empty{color:var(--muted);font-size:13px;}
    ul.kv{list-style:none;padding-left:0;} ul.kv li{display:flex;justify-content:space-between;gap:12px;border-top:1px dashed var(--line);padding:4px 0;} .k{color:var(--muted);}
    table.btable{width:100%;border-collapse:collapse;font-size:12px;margin:6px 0 10px;}
    table.btable th,table.btable td{border:1px solid var(--line);padding:4px 6px;text-align:right;}
    table.btable th:first-child,table.btable td:first-child{text-align:left;color:var(--muted);}
    table.btable thead th{background:#f1f4f9;}
    footer{margin-top:28px;font-size:12px;color:var(--muted);border-top:1px solid var(--line);padding-top:12px;}
    a{color:var(--accent);word-break:break-all;}
    .company-readout{margin:8px 0 4px;padding-left:9px;border-left:3px solid var(--accent);font-size:14px;}
    .company-profile{margin:4px 0 10px;font-size:13px;} .company-profile summary{cursor:pointer;color:var(--accent);}
    .company-profile li{margin:5px 0;}
    .sig{margin-top:10px;border-top:1px dashed var(--line);padding-top:8px;}
    .sig h4{font-size:12px;margin:0 0 4px;color:var(--muted);font-weight:600;}
    .sig ul.sig-list{list-style:none;margin:0;padding-left:0;font-size:12px;}
    .sig ul.sig-list li{padding:3px 0;border-top:1px dotted var(--line);}
    .sig ul.sig-list li:first-child{border-top:none;}
    .sig .muted{font-size:11px;}
    """.strip()

    profiles = bundle.get("company_profiles") if isinstance(bundle.get("company_profiles"), dict) else {}
    new = _as_list(buckets.get("new_discoveries"))
    updates = _as_list(buckets.get("major_updates"))
    entity_ids = {e["entity_id"] for e in new + updates if isinstance(e, dict) and e.get("entity_id")}
    cards = "\n".join([
        _bucket_section("新入库 / new to store", new, "new", sig_map, profiles),
        _bucket_section("重大更新 / major updates", updates, "upd", sig_map, profiles),
        _backfill_section("历史信号补录 / historical signal backfills",
                          _as_list(buckets.get("historical_backfills")), profiles, entity_ids),
    ])
    signal_panel = _signal_panel(sig_coverage, sig_summary, sig_runs)

    # Backfills are event rows; they are not included in the entity count.
    uniq = len(entity_ids)
    base_note = (
        "<p class='meta' style='margin:8px 0 0;'>这是首次入库基线（baseline inventory）："
        "下列实体为<strong>新入库</strong>，不代表其为窗口内新成立；"
        "其早于窗口的事件另列于「历史补录」，与新发现是同一批实体，<strong>不计入成交总数</strong>。</p>"
        if baseline else ""
    )
    summary_banner = (
        f"<section class='panel' style='padding:12px 14px;'>"
        f"<span class='muted'>窗口内唯一实体 / unique entities this window: </span>"
        f"<strong>{uniq}</strong>"
        f"<span class='muted'>（三桶计数互不叠加；历史补录为事件行）</span>"
        f"{base_note}</section>"
    )

    html = f"""<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Ccircle cx='12' cy='12' r='9' fill='none' stroke='%232f6f4f' stroke-width='2'/%3E%3Ccircle cx='12' cy='12' r='3' fill='%232f6f4f'/%3E%3C/svg%3E">
<title>Radar {_esc(mode)} · {_esc(as_of)}</title>
<style>{css}</style>
</head>
<body>
<div class="wrap">
  <header class="hd">
    <h1>公开项目雷达 · {_esc(mode)} 报告</h1>
    <div class="badges" style="margin:6px 0;">
      {baseline_badge} {mode_badge} {sim_badge}
    </div>
    <div class="row">
      <span>run_id: {_esc(rid)}</span>
      <span>as_of: {_esc(as_of)}</span>
      <span>window: {_esc(start)} → {_esc(end)}</span>
      <span>tz: {_esc(tz)}</span>
      <span>generated: {_esc(generated)}</span>
    </div>
  </header>
  {_budget_panel(budget_summary)}
  {summary_banner}
  {cards}
  {signal_panel}
  {_queue_panel("待审 / 不确定性队列", pending, "无待审条目")}
  {_queue_panel("研究 / 探索队列 (handoff)", handoffs, "暂无待人工深研项")}
  {_error_panel(errors, providers)}
  <footer>
    公开脱敏报告 · 专业/私人联系字段已剔除 · 不构成投资建议。
    数字仅来自已脱敏明细；排名为公开信息下的研究优先级，非投资成功概率。
  </footer>
</div>
</body>
</html>
"""
    # strip trailing whitespace per line deterministically (keeps content)
    return "\n".join(line.rstrip() for line in html.splitlines()) + "\n"
