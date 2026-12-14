---
name: vc-project-radar
version: 0.3.1
description: >-
  Deterministic daily/weekly early-stage project radar. Scans free/open public
  sources into a research-priority queue (new discoveries / major updates /
  historical backfills), with a pending uncertainty queue, a bilingual
  deep-research handoff queue, a budget ledger, and a public contact-hidden
  HTML+JSON report. Use when the user asks for a "project radar", "daily/weekly
  startup scan", "what launched / updated this window", or a recurring
  early-stage discovery digest. Offline fixture runs with no network by default;
  live sources require explicit --live. Reports are research priorities, not
  investment recommendations; absence of data is recorded as unknown, never as a
  negative signal.
license: MIT
---

# vc-project-radar

Turn free/open public sources into a **research-priority queue** — not an
investment memo. Scripts do the deterministic work; the agent handles retrieval,
judgement and narrative.

## When to use

- "跑一下今天/本周的项目雷达" / "project radar for this window"
- "what launched / changed in [source] since as_of"
- A recurring daily/weekly early-stage discovery digest

Do **not** use for deep diligence on one company — that is the L1/L2 path and a
manual handoff, not this skill's automatic output.

## Inputs

```json
{
  "mode": "daily | weekly",
  "as_of": "YYYY-MM-DD",
  "timezone": "Asia/Shanghai",
  "config": null,
  "store": null,
  "out": null,
  "live": false
}
```

- `as_of` is **fixed**; the runner never calls `now` to silently move the window.
- `live=false` (default) runs the bundled offline fixture — zero network, zero keys.
- `live=true` enables real network sources; each must also be explicitly enabled
  in config `sources.per_source.<id>.enabled=true`.

## Outputs

A public, contact-hidden report in two forms (single-page HTML + JSON), plus a
durable private store outside the repo:

- **three buckets**: new discoveries / major updates / historical backfills;
- **company assessment**: every resolved company appearing in any bucket gets a
  concise executive readout and five structured, evidence-aware dimensions in
  HTML and JSON; historical rows reference the same entity profile.
- **pending** uncertainty queue (ambiguous identity is never force-merged);
- **handoff** research queue (bilingual China/global deep research);
- **source/provider status** panel showing `not_configured` honestly;
- **budget ledger** with daily/weekly request + token caps and soft/hard stops;
- **optional external signal block** (last30days) attached to existing cards —
  attention evidence, never an independent corroboration.

## Steps

1. Resolve config (`mode`, `timezone`, `lookback_days`, store/output paths,
   source registry, research providers, budget caps).
2. Build a fixed half-open window: daily `[prior day, today)`, weekly
   `[prior 7 days, today)` in the configured timezone; future data excluded.
3. Open the private store (refuses paths inside the repo); load cursors.
4. Collect observations through SSRF-safe fetch; bounded retries; partial source
   failures do not abort the run.
5. Bucket observations in the durable store (dedup by source_record_id and
   canonical event; repeat delivery is idempotent).
6. Build five-dimension profiles from bucketed, canonically resolved companies;
   enrich only via configured providers. A missing provider is `not_configured`
   plus an evidence-gap handoff, not fabricated DD.
7. Recursively redact contacts/secrets, then write escaped HTML + JSON.
8. Persist a run checkpoint so `replay --run-id` re-renders offline.

### 公司五维研判 / Company assessment

对三桶中已确认主体的公司，每家至少覆盖五项。不要把五项写成五段同样的话：
公司卡首句先讲一条**最能解释为何值得研究的事实或判断**，再说**最影响结论的一个缺口**；
详情按五项展开，已有 L1 需求、商业模式、进展和合作真实性等条目作为证据，不重复堆叠。
窗口内日期明确且有来源确认的融资优先核融资阶段；上线优先核真实试点和付费转化；
新增客户或合作优先核合同与实际部署。只有历史事件、日期精度不够、或事件未经确认时，
不把它当成本期摘要的主线。公司卡和待核查队列共享同一首要缺口。

| 维度 | 核心判断 | 容易误判的地方 |
|---|---|---|
| 客户体量 | 已服务客户数、客户规模、从试点到付费及留存；消费业务区分活跃、注册和付费用户 | 合作 Logo、意向订单、下载量不等于付费客户 |
| 业务方向 | 谁买、解决什么问题、如何交付及收费，有什么可验证的差异化 | 行业标签或公司自述不是市场验证 |
| 创始人能力 | 与当前业务相关的技术落地、产品交付或商业化记录 | 不用头衔、学历、名企背景代替业绩；公开报告只放去标识化的执行信号 |
| 资金实力 | 已披露融资及其状态、现金储备或可运营周期（有来源才写） | 融资公告不等于到账；融资额、收入、现金余额不能混用 |
| 人员素质 | 团队关键职能是否覆盖，能否持续研发、交付和服务客户 | 人数、名校比例和个人属性不代表交付能力，不给个人打分 |

- 同阶段比较：种子期可以看真实试点、里程碑与交付；已有规模的公司要看付费、复购和持续性。
- L0 只使用已收录、能对应到该维度的结构化证据。L1 有配置且显式进入在线模式才运行；判断与来源事实分开，搜索摘要仅作线索。没有可靠证据时填「待核实」并给出要核实的具体问题，不填 0、不给质量分。
- HTML 在公司卡呈现摘要并可展开；JSON 以主体 ID 保存结构化五维。覆盖度只表示证据覆盖，不表示好坏；资料互有出入时标明口径待核实。身份不明的公司候选先挂待审，论文、数据集和未确认商业主体的开源项目不套公司模板。
- 历史补录引用同一档案，不重复计数；旧检查点回放保持历史原样。新版本重跑已消费过的窗口不等于历史报告回填。

### Optional external signal layer (last30days, attach-only)

Off by default (`signals.last30days.enabled=false`). When enabled, it runs
**after bucketing and before enrichment**, only for entities already in
`new_discoveries` / `major_updates`:

- **Attach-only.** Signals never create entities, never enter the three buckets,
  never enter `pending_review`. No anchor (doi/arxiv/github/domain) is invented
  for a social post.
- **Keyless lanes only.** Paid/consent lanes (`x`, `linkedin`, `tiktok`,
  `instagram`, …) are refused, both by config and by a runtime lane assertion.
- **Isolated subprocess.** Clean `HOME` + env allowlist so the host's own paid
  API keys / browser cookies are not inherited. `--no-browser-cookies` is always
  passed.
- **Pinned contract.** Agent JSON `schema_version=1.4`; any drift fails closed
  (`schema_drift`), never silently parsed.
- **Half-open window mapping.** Radar `[start, end)` → engine
  `--as-of (end-1d) --days (span-1)`, then a second `published_at` filter; items
  outside the window are counted and dropped, not backfilled.
- **Reach ≠ independent evidence.** Signal rows carry their own family
  (`discussion:*`, `publisher:*`, `aggregator:*`) and are displayed as线索 only.
  They never increase the evidence independence count.
- **Modes.** `weekly` and on-demand only (`python -m radar signal`); `daily`
  skips the engine to keep cost and noise down.

## 基础设施与信息源 / Infrastructure & Sources

### Free public vs licensed boundary

- **Free/open public** sources (arxiv, GitHub anonymous search, HackerNews
  Algolia, and the media/news sites below) are candidate *discovery surfaces*.
  A public URL does **not** mean connected or licensed — "has URL" ≠ "adapter
  wired" ≠ "live-tested".
- **Licensed / paid databases** (Crunchbase, PitchBook, CB Insights, Tracxn,
  Dealroom, Preqin, Harmonic, IT桔子/鲸准/清科/CVSource etc.) require an
  account/token and confirmed per-call or subscription price. Until a price is
  configured the budget ledger blocks the call (`PriceNotConfigured`); free
  open data is never assumed to be $0 runtime. No bypass of paywalls, no
  scraping around CAPTCHAs, no auto-outreach, no founder contact harvesting.

### Adapter reality vs registered targets

Currently shipped adapters (bounded, parser-validated historically; current
sandbox network egress blocked — see registry):

| source | family | status |
|---|---|---|
| `arxiv` | preprint | adapter implemented + parser-validated on a prior sample; default off |
| `github_search` | developer_signal | same; anonymous 10 req/min; default off |
| `hackernews` | tech_community | same; default off |
| `fixture` | offline_test | local sanitized observations; default on offline, excluded in live unless `include_in_live=true` |

Everything in the tables below is a **registered web-discovery target**
(`registry.web_discovery_targets`) — a known URL/family for the host's
deep-research step. Status today: **not implemented as an adapter, not
live-tested, disabled by default** (`untested` / `default off`). The radar
CLI itself does **not** auto-scan these sites: a plain `python -m radar daily`
runs only the implemented adapters (arxiv / GitHub / HN, when enabled) plus the
offline fixture. The registered targets are opened by the **host agent** when a
real search/deepsearch provider is configured; otherwise they remain a handoff /
pending item, never an assumed result.

### Technical / research sources (no new adapter claims)

These are the underlying technical/research surfaces; only arxiv / GitHub /
HN have the bounded adapters above. OpenAlex has no adapter yet and is listed
for reference only.

| name | url | family | adapter |
|---|---|---|---|
| arXiv | https://arxiv.org/ | preprint | bounded parser adapter (above) |
| GitHub | https://github.com/ | developer_signal | bounded anonymous search adapter (above) |
| Hacker News | https://news.ycombinator.com/ | tech_community | bounded Algolia search adapter (above) |
| OpenAlex | https://openalex.org/ | preprint | no adapter; polite-pool candidate only |

### When a real host search/deepsearch IS configured (day & week, not just 3 tech sources)

The daily/weekly loop is not limited to arxiv/GitHub/HN. With a real web-search
provider configured (and token caps + prices set), the agent:

1. Builds queries as **industry × region × stage × fixed recent window** across
   the relevant media groups below, in the source language (Chinese, English,
   Japanese 資金調達, etc.), using multilingual actual web search.
2. Opens the original page via host browser/fetch (allowed), records the
   source URL, `source_published`/`source_updated` and retrieved_at.
3. Corroborates the company / investor against the verification URLs and the
   company's / investor's own newsroom or portfolio page.
4. Runs canonical entity/event dedup (by DOI/arxiv/github/domain anchors;
   ambiguous identity → pending).
5. Runs counter-evidence queries (closure / acquired / pivot) for each name.

When the search/deepsearch provider is missing, the run still produces L0 from
configured sources and surfaces `not_configured` + a handoff item "待执行" —
**never** fabricated results.

**Query examples (templates; fill industry/region/stage/dates):**

- `site:36kr.com {行业} {阶段} 融资 {start}..{end}`
- `site:cyzone.cn {行业} {region} 天使轮 OR 种子轮 {start}..{end}`
- `site:techcrunch.com {industry} {region} seed funding {start}..{end}`
- `site:initial.inc OR site:startup-db.com {industry} 資金調達 {region} {stage} {start}..{end}`
- counter-evidence: `"{company name}" closed OR acquired OR shutdown {start}..{end}`

Every query carries a **stage** term (e.g. seed/天使轮/Series A/A轮) plus
industry, region, and the fixed date window — including the China variants.

**Page indexed / publish date ≠ event date.** The search result's indexed date
and the article's publish date are recorded as `source_published`/
`source_updated`/retrieved_at only; the actual funding/launch event date is
read from the article body. Never backdate an event to the page date.

### Family mapping (original vs reprint / syndication — not independent)

PR syndication and reposts share a family and are **not** counted as independent
corroboration: 36氪↔pitchhub, cyzone↔bestla(睿兽), pedata↔pedaily(投资界),
chinaventure↔CVSource(投中数据), TechCrunch↔StrictlyVC, Crunchbase↔Crunchbase
News. Business Wire / PR Newswire / PR Newswire中文 are company press releases —
always read the issuer, never treat as independent evidence.

### 中国数据库 / China databases

| name | url | family | use |
|---|---|---|---|
| 36氪创投 | https://pitchhub.36kr.com/investevent?pageNo=1 | 36kr | 融资事件候选 |
| IT桔子 | https://www.itjuzi.com/ | itjuzi | 企业与融资数据库 |
| 鲸准 | https://www.jingdata.com/ | jingdata | 企业与融资数据库 |
| 睿兽 | https://bestla.cyzone.cn/ | cyzone | 创业与融资数据库 |
| 烯牛 | https://www.xiniudata.com/ | xiniudata | 企业与融资数据库 |
| 清科 | https://max.pedata.cn/ | pedata | 股权投资数据库 |
| CVSource | https://data.cvsource.com.cn/ | chinaventure | 股权投资数据库 |
| 铅笔道Pro | https://www.pencilnews.cn/intel-pro-hub.html | pencilnews | 创业项目情报 |

### 海外数据库 / Overseas databases

| name | url | family | use |
|---|---|---|---|
| Crunchbase | https://www.crunchbase.com/ | crunchbase | 企业与融资数据库 |
| PitchBook | https://pitchbook.com/ | pitchbook | 私募市场数据库 |
| Dealroom | https://dealroom.co/ | dealroom | 创业生态与融资数据库 |
| Tracxn | https://tracxn.com/ | tracxn | 企业与融资数据库 |
| CB Insights | https://www.cbinsights.com/ | cbinsights | 企业与市场情报 |
| Harmonic | https://harmonic.ai/ | harmonic | 创业公司数据库；不是同名数学AI网站 |
| Preqin | https://www.preqin.com/data/venture-capital | preqin | 创投基金与市场数据库 |
| Beauhurst | https://www.beauhurst.com/ | beauhurst | 英国企业与融资数据库 |
| Seedtable | https://seedtable.com/ | seedtable | 创业公司候选目录 |

### 中国媒体 / China media

| name | url | family | use |
|---|---|---|---|
| 36氪 | https://www.36kr.com/ | 36kr | 创业与融资新闻 |
| 创业邦 | https://www.cyzone.cn/ | cyzone | 创业与融资新闻 |
| 投资界 | https://www.pedaily.cn/ | pedata | 股权投资新闻 |
| 投资界每周融资 | https://www.pedaily.cn/weeklyinvest/ | pedata | 每周融资线索；回查原文 |
| 投中 | https://www.chinaventure.com.cn/ | chinaventure | 投资与融资新闻 |
| 猎云 | https://lieyunpro.com/ | lieyun | 创业与融资新闻 |
| 铅笔道 | https://www.pencilnews.cn/ | pencilnews | 创业项目新闻 |
| 钛媒体 | https://www.tmtpost.com/column/5994956 | tmtpost | 产业与融资线索 |
| 亿欧 | https://www.iyiou.com/ | iyiou | 产业与创业新闻 |
| 动点 | https://cn.technode.com/ | technode | 中国科技创业新闻 |
| 甲子光年 | https://www.jazzyear.com/ | jazzyear | 科技产业与创业新闻 |

### 海外媒体 / Overseas media

| name | url | family | use |
|---|---|---|---|
| TechCrunch | https://techcrunch.com/ | techcrunch | 科技创业与融资新闻 |
| StrictlyVC | https://techcrunch.com/newsletters/ | techcrunch | 创业融资通讯 |
| Axios Pro Rata | https://www.axios.com/newsletters/axios-pro-rata | axios | 交易与创投通讯 |
| Fortune Term Sheet | https://fortune.com/tag/term-sheet/ | fortune | 交易与创投新闻 |
| Crunchbase News | https://news.crunchbase.com/ | crunchbase | 融资新闻；与数据库同家族 |
| FinSMEs | https://www.finsmes.com/ | finsmes | 融资新闻 |
| Sifted | https://sifted.eu/ | sifted | 欧洲创业新闻 |
| Tech.eu | https://tech.eu/ | techeu | 欧洲科技创业新闻 |
| Funding Explorer | https://funding.tech.eu/rounds | techeu | 融资轮次线索；免费范围与许可/API本次未测 |
| EU-Startups | https://www.eu-startups.com/ | eustartups | 欧洲创业新闻 |
| ArcticStartup | https://arcticstartup.com/category/funding/ | arcticstartup | 北欧融资新闻 |

### 区域候选 / Regional candidates

| name | url | family | use |
|---|---|---|---|
| DealStreetAsia | https://www.dealstreetasia.com/ | dealstreetasia | 东南亚交易线索 |
| Tech in Asia | https://www.techinasia.com/ | techinasia | 亚洲创业新闻 |
| e27 | https://e27.co/ | e27 | 东南亚创业生态 |
| KrASIA | https://kr-asia.com/ | 36kr | 亚洲创业新闻 |
| Inc42 | https://inc42.com/ | inc42 | 印度创业新闻 |
| Entrackr | https://entrackr.com/ | entrackr | 印度创业融资新闻 |
| YourStory | https://yourstory.com/ | yourstory | 印度创业故事与线索 |
| VCCircle | https://www.vccircle.com/ | vccircle | 印度私募与创投新闻 |
| Venture Intelligence | https://www.ventureintelligence.com/ | ventureintelligence | 印度交易数据库候选 |
| Speeda/原INITIAL | https://initial.inc/ | initial | 日本创业数据库候选 |
| STARTUP DB | https://startup-db.com/ | startupdb | 日本创业数据库候选 |
| Cut Through Venture | https://cutthrough.com/ | cutthrough | 澳大利亚创投线索 |
| MAGNiTT | https://magnitt.com/ | magnitt | 中东与新兴市场数据库候选 |
| Africa Big Deal | https://thebigdeal.substack.com/ | africabigdeal | 非洲融资通讯 |
| Briter | https://briterbridges.com/ | briter | 非洲新兴市场创业情报 |
| Disrupt Africa | https://disruptafrica.com/ | disruptafrica | 非洲创业新闻 |

### 可选投资人入口 / Optional investor directories

These are **investor directories, not founder-contact databases**; do not
scrape them for personal emails.

| name | url | family | use |
|---|---|---|---|
| OpenVC | https://www.openvc.app/investor-database | openvc | 投资人目录；不是founder联系方式库 |
| Signal NFX | https://signal.nfx.com/ | nfx | 投资人目录；不是founder联系方式库 |
| EU investors | https://www.eu-startups.com/investors/ | eustartups | 投资人目录；不是founder联系方式库 |

### 核验 / Verification

| name | url | family | use |
|---|---|---|---|
| SEC EDGAR | https://www.sec.gov/edgar/search/ | sec | 监管文件核验；Form D不等于交割 |
| Business Wire | https://www.businesswire.com/newsroom/subject/funding | businesswire | 企业发布稿；回查发布者非独立证据 |
| PR Newswire | https://www.prnewswire.com/ | prnewswire | 企业发布稿；回查发布者非独立证据 |
| PR Newswire中文 | https://www.prnasia.com/ | prnewswire | 企业发布稿；回查发布者非独立证据 |

Use the company's own newsroom and the investor's own portfolio page as the
issuer-side check; do not invent specific company/investor names here.

### 垂直 / Vertical

| name | url | family | use |
|---|---|---|---|
| 动脉网 | https://www.vbdata.cn/home/channelDetail/17 | vbdata | 医疗产业创业融资线索 |
| 医药魔方 | https://www.pharmcube.com/product/investGo/index | pharmcube | 医药投融资数据库；许可待核 |

### Budget & permission guardrails

- Every call (search, page fetch, model) is metered before a hard cap; soft
  hold pauses L1/L2. Paid-walls / paid APIs are out of scope until a license and
  confirmed price are written.
- No bypass of login/paywall/CAPTCHA, no auto-sent outreach, no private contact
  storage in public artifacts.

## Failure states (honest, not silent)

- A source 429/403 → `rate_limited`, backoff, **not** treated as NOT FOUND.
- A missing search/LLM provider → `not_configured` in the report; L0 inventory
  still runs; L1/L2 waits for explicit configuration + token caps.
- A store/output path inside the repo → rejected; private storage must be outside.
- Partial source/enrich errors are listed in the report, distinct from "zero new".

## Privacy boundary

Only official public business/academic contact entries are referenced; founder
PII (name/LinkedIn/X/bio) stays local-only and never enters the public pool.
Reports recursively redact contact/person/founder/linkedin/twitter/bio/token/
api_key/bearer/secret fields and email strings. No outreach is auto-sent.

## Examples

When this skill is symlinked into a host skills directory, use the root-resolving
wrapper (it locates the repo independent of cwd):

```bash
# offline deterministic sample (no network)
python skills/vc-project-radar/scripts/run.py daily --as-of 2026-10-26
```

From a checkout root, the package entry point is equivalent:

```bash
python -m radar daily --as-of 2026-10-26          # offline deterministic sample
python -m radar check-config                      # resolved config + provider/budget
python -m radar weekly --as-of 2026-10-26        # weekly 7-day dedup aggregation
python -m radar replay --run-id <run_id> --out ./out   # re-render a checkpoint
python -m radar correct --entity-id <id> --reason "manual fix" --patch '{"primary_industry":"Robotics"}'
python -m radar signal --entity-id <id> --as-of 2026-11-22 --days 7   # on-demand signals
python -m radar registry                          # source adapter status
```

See `examples/sample_report.html` for a sanitized simulated sample and
`reference/cli.md` for the full flag contract.

## Acceptance tests

- Upsert never overwrites a manual anchor.
- A batch/launch date older than the window lands in historical backfill, not as
  "new today".
- Rate-limit is recorded as `rate_limited`, not NOT FOUND, and retried.
- Repeat run_id is a no-op delivery (idempotent), rows do not grow.
- Report contains no contact/private string and no absolute local path.
- Missing provider surfaces as `not_configured`; unknown stays unknown.
- Company profiles contain exactly five dimensions even with no provider;
  missing data never becomes a score. An unverified search result cannot support
  a public judgment, and raw team/leadership records stay out of exports.
- A company is joined by the existing entity ID across cards, historical rows and
  replay; a completed run does not call providers again.
- With signals enabled: signal rows are attached to existing entities only, never
  added to buckets/pending; a paid-lane availability probe blocks the layer; a
  non-1.4 schema fails closed; a rerun does not duplicate signal rows.
