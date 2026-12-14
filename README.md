<img src="assets/awesome-vc-cover.jpg" alt="Awesome VC — early-stage project radar" width="100%" />

# Awesome VC

**早期项目发现与五维研判工具包。** 从公开线索得到一份「值得继续研究的公司清单」：本期发生了什么、公开资料支持什么、下一步该核实什么。不是投资推荐，也不自动生成公司质量分。

**An open-source VC research toolkit.** Run a fixed-window project radar, review evidence behind each company, and hand off the most important unanswered questions.

[离线快速开始](#离线快速开始) · [五维研判](#五维研判) · [豆包装载](#豆包装载) · [CLI reference](skills/vc-project-radar/reference/cli.md) · [MIT License](LICENSE)

## 离线快速开始

在仓库根目录运行。雷达本体仅用 Python 标准库；示例不联网、不需要 API Key。

```bash
git clone https://github.com/MavCui/Awesome-VC.git
cd Awesome-VC
python3 -m radar daily --as-of 2026-10-26
```

`--as-of` 是窗口的**排除上界**：日报覆盖它之前一个本地日，周报覆盖之前七个本地日，默认时区为 `Asia/Shanghai`。示例日期与内置数据对应；换成其他日期不等于切换到真实数据。

- 从命令返回中找 `html` 和 `json`：前者给人阅读，后者供程序处理。SQLite 和报告默认分别位于 `~/.local/share/awesome-vc/radar.sqlite3` 与 `~/.local/share/awesome-vc/out/`，不要放进仓库。
- [示例报告 HTML 源文件](examples/sample_report.html) · [示例 JSON](examples/sample_report.json)。示例为**模拟数据**，不是实盘项目情报。GitHub 若只显示 HTML 源码，可下载后用浏览器打开，或直接运行上面的命令。
- 想复跑同一份日报，保持窗口、配置和数据库不变。已完成运行复用保存的报告，不重复调用来源或研判服务。重新渲染历史报告用 `python3 -m radar replay --run-id <run_id>`。

## 从来源到报告

1. **发现和核对主体。** 运行器按固定窗口采集数据，用已确认标识符去重。同名或身份不明的候选进入待审队列，不强行合并。
2. **区分变化类型。** 报告分为新发现、重大更新、历史补录。新入库不等于事件本期发生，阅读时核对事件日期，而不是新闻刊发日期。
3. **生成研判和核验问题。** 已确认公司生成一份五维档案；历史补录复用同一主体档案。公开报告分列来源状态、待研究事项及预算。论文、数据集和未经确认的开源项目不套公司模板。

![项目雷达主流程：公开线索 → 主体核对 → 五维研判 → 待核实问题](assets/radar-workflow.jpg)

[架构示意](docs/architecture.svg) 展示目标架构，不代表图中所有来源和集成都已运行。

## 五维研判

公司卡先给**一条有依据的判断和一个最影响结论的问题**，展开后再看五维。比如本期公告融资，就优先查宣布、交割与到账的区别；新产品上线，优先查真正的试点和付费转化。

| 维度 | 主要证据 | 不作等价推断 |
|---|---|---|
| 客户体量 · Customer traction | 付费客户规模、试点转正、复购或留存 | Logo、注册数不等于付费客户 |
| 业务方向 · Business direction | 谁买、解决什么问题、如何交付和收费、差异化 | 行业标签不等于市场验证 |
| 创始人能力 · Founder execution | 与当前业务相关的产品交付、技术落地或商业化记录 | 头衔与履历不能替代业绩 |
| 资金实力 · Financial capacity | 融资状态；有依据的现金与可运营周期 | 融资公告不等于到账，融资额不等于现金余额 |
| 人员素质 · Team execution | 关键职能覆盖与持续交付能力 | 不按个人属性、学校或团队人数评分 |

**五项都看，不强行下五个结论。** 来源披露和待核验判断分开显示；证据不足写具体待核实问题，正文不把未知当弱项。HTML 和 JSON 不发布创始人姓名、个人履历或联系方式作为研判证据。详见 [Skill 规范](skills/vc-project-radar/SKILL.md) 和 [结构字段](skills/vc-project-radar/reference/cli.md#company-profiles-html--json)。

## 豆包装载

在已经克隆此仓库、且运行环境能访问它的前提下，从仓库根目录运行：

```bash
python3 skills/vc-project-radar/scripts/run.py check-config
python3 skills/vc-project-radar/scripts/run.py daily --as-of 2026-10-26
```

- **同一文件系统内软链接：** 将 `skills/vc-project-radar/` 链接到宿主实际使用的用户 Skill 目录，入口会找到原仓库的 `radar/` 与 `config/`。已有安装先确认路径与版本，不覆盖同名目录。
- **可移植安装：** 将 `SKILL.md`、`reference/`、`scripts/`、仓库根部的 `radar/` 与 `config/` 放在同一 Skill 根目录。保留 `radar/tests/fixtures/`，否则离线样例无法运行；不要打包私有 SQLite、日志或凭证。
- **安装不等于启用调度。** [调度例子](integrations/radar/cron_examples.disabled.md) 仅供参考，不会自行创建任务。

## 在线运行与来源边界

| 入口 | 当前用途 |
|---|---|
| arXiv、GitHub Search、Hacker News | 有采集适配器，默认关闭；历史有小样本验证，不是本版本的生产验证 |
| 中国及海外创投媒体、数据库 | 多数只是发现目标，注册不等于接通；详细来源与转载家族见 [Skill 来源清单](skills/vc-project-radar/SKILL.md#基础设施与信息源--infrastructure--sources) |
| last30days | 可选关注信号，默认关闭；只附着到已有实体，不参与主体判断或独立信源计数 |

```bash
python3 -m radar registry
python3 -m radar check-config
python3 -m radar weekly --as-of 2026-10-26 --live --config /path/to/live.json
```

`live.json` 应按 [默认配置](config/default.json) 和 [CLI 文档](skills/vc-project-radar/reference/cli.md) 显式启用各来源；不要提交真实密钥。缺 provider、限流、请求失败和「本窗口无新事件」应分开解读。付费调用需要确认许可、价格和预算，缺价格不调用；不绕过登录、验证码或付费墙，不自动发送外联消息。

## 其他 Skill 与维护

[历史流程](pipeline/triage_workflow.md) 另有 [PH 样例](skills/vc-ph-snapshot/)、[YC 样例](skills/vc-yc-batch/)、[公司补研](skills/vc-company-enrich/) 及 [上游 Skill 审计](SKILLS_AUDIT.md)。这些是手动资料，不继承雷达的预算、回放和私库约束。PH 镜像不是商业使用授权或绕过限制的途径；历史付费适配器占位不代表实际接通。

```bash
python3 -m pytest tests/ radar/tests/ -q
```

**Roadmap:** 先验证中外公开公司来源和原文证据，再做跨周变化对比。缺证据不计低分，不以媒体热度代替研究判断。

## License

Original project: [MIT](LICENSE). Adapted vendor components retain their upstream licenses; see [SKILLS_AUDIT.md](SKILLS_AUDIT.md) and each component’s `NOTICE` / `LICENSE`. Data remains subject to its original terms.
