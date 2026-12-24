# DataControl 2.1 开发路线图与 P0–P4 推进计划

> **2026-12-24 更新**　原生版增量按[六阶段统一计划](native-implementation.md)推进。[阶段一验收](native-phase1-acceptance.md)记录本分支的验证边界。下文用于追溯 12 月 10 日的 P0–P4 基线。

> 版本：2.1-draft.1 | 日期：2026-12-10 | 状态：按当前代码更新，待项目负责人评审；阶段 Gate 尚未全部签收
>
> 配套：[项目架构基线](01-architecture.md) · [行业标杆对标](03-industry-benchmark.md) · [当前项目进度](04-current-progress.md)。
> 当前代码基线：`feature/p1.3-business-rule-governance` @ `5eb1ad4fae3eaa2a91528beab449b343c8ad1c22`。
> P0–P4 是当时的 DataControl 2.0 阶段路线，与历史 [10-plan.md](../10-plan.md) 的 P0–P4 区分。此次修订只补充成熟产品参考、技术决策、实现状态和验收缺口，不另起路线、不改变阶段定义、不代表阶段 Gate 已通过。

## 0. 当前基线与进度摘要（2026-12-10）

- 活跃开发分支：`feature/p1.3-business-rule-governance`，本轮代码基线 `5eb1ad4`，相对上一轮 `d958fa6` 新增十批工程与回归修正提交。默认分支 `main` 仍是较早冻结基线，本轮不更新 main。
- 上轮文档提交 `9d399d7` 对应四组 CI 已成功。本轮新增代码的完整 CI 及本机验收需以相应提交的最终证据为准，不引用旧 CI 冒充新结果。具体链接和边界见[当前项目进度](04-current-progress.md)。
- P1/P2 已有较完整代码实现，P3 已有长任务和数据提取专项实现，P4 已有合成组织试点纵向切片；但 P0/P1/P2/P3/P4 的正式 Gate 均不能仅凭上述 CI 结果宣告通过。
- 原则不变：永久不连接真实业务数据库、不执行生产 SQL/DDL、不保存真实或脱敏业务明细；SQL 测试仅使用独立合成数据。SQLite 并发、容器/OS 隔离和正式内网发布仍需实测。

## 1. 研发目标及工作方法

单位内网自主部署、门户与 Agent 双核心；五项业务能力 C1 资产及口径、C2 可信 SQL、C3 复杂 SQL 排查、C4 数仓开发、C5 数据提取全流程。DeepSeek Harness 为主，允许其他开源 Harness 对照；自主长任务、关键节点人工确认；永久不连接真实业务数据库、不执行生产 SQL、不保存真实或脱敏业务明细；仅元数据、人工示例与测试样本、应用自身运行数据。正式内网运行不调用外部在线工具；自有代码和内网组件可集成。

研发采用评估驱动：仅人工构建的业务任务与合成数据 → 当前能力测评 → 失败归因 → 组件复用/数据补充/代码开发/Skill 调整 → 回归评估 → 交付。代码与数据并行。项目负责人确认重大架构及业务规则，AI 负责常规工程，核心技术共同研讨、阅读和实践。不得为学习重写成熟算法，不全面更换已有 UI。

## 2. 开源组件吸收与开发清单

复用方式：库依赖（L）、选择性源码迁移/fork（M）、设计借鉴（D）、自有领域开发（O）。M 均需许可证与依赖审查、固定上游 commit、测试及维护责任；不是已经确定迁移。拒绝将其他完整数据中台作为必需运行服务。内网自管基础设施可独立运行。

| ID | 功能及具体工作 | 参考 | 方向 | 阶段 |
|---|---|---|---|---|
| A01 | Excel/DDL/平台元数据采集、增量更新 | OpenMetadata/DataHub | M/D，统一资产契约 | P1 |
| A02 | 资产标识、业务定义、所有者、版本 | OpenMetadata | D/O | P1 |
| A03 | 精确、全文、语义混合搜索 | Qdrant/现有 Portal | L/O | P1 |
| A04 | 关联键、基数、有效时间、适用范围 | Wren/DataHub | D/O | P1–P2 |
| A05 | 表/字段血缘及依赖 | SQLGlot/OpenMetadata | L/D | P2 |
| A06 | 术语、别名、上下位关系 | OpenMetadata | D/O | P1 |
| A07 | 制度、规范、文档、审核生命周期 | DB-GPT/DataHub | M/D/O | P1 |
| A08 | 持久 Verified SQL、需求与规则、审核及失效 | Wren/Vanna | D/O | P1 |
| A09 | 统一资产上下文工具 | DataHub Context Kit | D/O，现有 MCP | P1 |
| B01 | PDF/Word/Excel/SQL 解析 | DB-GPT、成熟解析库 | L/M | P1 |
| B02 | 按章节条款切分，保留引用定位 | 成熟切分库 | L/O | P1 |
| B03 | 本地 Embedding 及版本 | 成熟模型 | L | P1 |
| B04 | 向量索引、增量更新与权限过滤 | Qdrant | L（候选） | P1 |
| B05 | 关键词/向量融合、RRF、重排序 | Qdrant/DataAgent | L/M | P1 |
| B06 | Schema Linking：表字段召回 | Spring AI Alibaba DataAgent | D/O | P1 |
| B07 | 资产关系检索、多跳扩展 | DataHub/OpenMetadata | D/O | P1–P2 |
| B08 | Evidence Assembly、统一上下文 | 原 Agent3.0/DataHub | M/O | P1 |
| B09 | 规则优先级、适用期、冲突澄清 | 领域知识 | O | P1 |
| B10 | 上下文预算、按需加载、缓存 | dsh/Deep Agents | L/D | P1/P3 |
| C01 | 语义模型、指标粒度和维度 | Wren/MetricFlow | D/M/O | P1–P2 |
| C02 | 语义 SQL 编译及覆盖评估 | Agent3 Compiler/Wren/MetricFlow | 保留，M/L 候选 | P2 |
| C03 | Join Graph、多阶段聚合、受治理关联 | MetricFlow/Wren | M/D/O | P2 |
| C04 | SQL AST/Scope/CTE | SQLGlot | L，薄适配 | P2 |
| C05 | 字段来源及血缘 | SQLGlot | L/O | P2 |
| C06 | SQL AST Diff、JOIN/聚合差异 | SQLGlot | L/O | P2 |
| C07 | 方言、元数据、SQL 静态规则 | 现有 Validator/SQLGlot | L/O | P2 |
| C08 | 金融统计粒度、跨期、去重校验 | 领域规则 | O | P2 |
| C09 | 合成数据、隔离执行、结果比较 | DuckDB | L/O | P2 |
| C10 | 建模、命名、DDL、ETL、DQ 草案 | DataWorks（设计参考）/Wren | D/O | P2 |
| C11 | 复杂 SQL 排查、候选根因、反例 | SQLGlot/DB-GPT | L/O | P2 |
| D01 | 通用 Agent Loop | DeepSeek Harness | L，保留 | P0 |
| D02 | 规划、待办 | dsh/Deep Agents | L/D | P3 |
| D03 | 子 Agent、上下文隔离 | dsh/Deep Agents | L/D，按需 | P3 |
| D04 | Skill 加载及领域任务方法 | dsh/Deep Agents/Wren | L/O | 全阶段 |
| D05 | 上下文压缩、结果卸载 | dsh/Deep Agents | L/D | P3 |
| D06 | 持久任务/恢复/checkpoint | LangGraph 等机制 | D/L/O，不重写 Loop | P3 |
| D07 | 人工澄清/审批 | Spring AI Alibaba DataAgent | D/O | P1/P3 |
| D08 | 用户身份贯通及权限 | Vanna/现有 AuthzContext | D/O | P0–P1 |
| D09 | 任务成果工作区与版本 | DataWorks（设计参考） | D/O | P3 |
| D10 | 领域工具服务 | 现有 MCP/DataHub | L/O | P1–P3 |
| E01 | 检索评估 Recall/Precision/证据 | Ragas | L/O | P0–P1 |
| E02 | SQL 结构与结果准确性 | Spider 2.0/Pytest | D/L/O | P0–P2 |
| E03 | 综合任务成果覆盖 | Spider 2.0/领域案例 | D/O | P3 |
| E04 | Skill 消融及版本评估 | 现有 Evaluation | O | 全阶段 |
| E05 | 沙箱隔离与资源限制 | DuckDB/成熟进程容器组件 | L/O | P2 |
| E06 | 用户/资产/工具授权及审计 | Vanna/OpenMetadata | D/O | P0–P4 |
| E07 | 知识版本、审核、失效 | DataHub/OpenMetadata | D/O | P1/P4 |
| E08 | 回归、CI、供应链与离线发布 | Pytest/现有 CI | L/O | 全阶段 |

具体系统级 S01–S22 详见[架构基线第5节](01-architecture.md#5-系统工程与安全规划)，不能集中推迟至 P4。源码参考链接见架构文档第8节。

### 2.1 候选组件技术验证

| 候选 | 必测 | 通过后 | 不通过 |
|---|---|---|---|
| Qdrant + 本地 Embedding | 中文/短码值混合检索、过滤、离线、延迟 | 纳入自管基础设施 | 保留原搜索，评估替代 |
| OpenMetadata/DataHub 采集模块 | 可独立迁移、依赖、字段契约 | 迁移兼容模块 | 借鉴格式，不部署全产品 |
| Wren AI / MetricFlow | 许可证、MaxCompute、粒度/Join/时间覆盖 | 选择性迁移或库复用 | 保留现有编译器 |
| SQLGlot | CTE、Scope、字段血缘、Diff、MaxCompute 版本 | 薄适配增强 | 标记不支持，不静默转换 |
| DuckDB | 方言及函数语义、沙箱隔离、结果集对照 | 受控执行 | 明确未验证 |
| Deep Agents | 同模型、MCP、知识与任务下对照 | 保留可替换契约 | dsh 继续主用 |

迁移登记建议 `third_party_manifest.yml`：name、upstream_repository、upstream_commit、license、integration_mode、imported_modules、local_modifications、security_review、maintainer、update_strategy、tests。此处仅为计划，不创建新的运行时依赖。

## 3. P0–P4 新周期推进计划

状态：P0–P4 均已有研发活动或代码增量，但正式 Gate 尚未全部签收。每阶段分子任务，按依赖推进；实现、CI、本机验收、真实模型评估和正式发布必须分别记录。P 级别表示研发阶段，不表示紧急程度。阶段日期和人日需根据实测资源确认，不虚构工期。

| 阶段 | 业务主线 | 系统主线 | 验收产物 |
|---|---|---|---|
| P0 基线 | 恢复项目、测现有能力 | 安全审查、基础限额、离线可行性 | 可复现运行、报告、缺陷和任务集 |
| P1 上下文 | C1/C2、RAG、语义与案例 | 身份贯通、ACL、版本、备份 | 主题知识闭环及可信标准 SQL |
| P2 专业引擎 | C3/C4、复杂 SQL、沙箱 | 工具权限、隔离、超时容错 | 专业工具与结果验证 |
| P3 自主任务 | C5、长任务和成果 | 队列/Worker、状态、恢复、监控 | 端到端综合交付 |
| P4 内部试点 | 多用户试点及经验积累 | 内网部署、审计、运维、容量 | 单位批准的试点版本 |

### P0 — 工程恢复、风险审查与能力基线

> **执行状态（更新至 2026-12-10）：** P0.1 代码基线审查完成；P0.2 Python 3.13/3.14 跨平台 CI 已通过，但用户本机完整启动/验证仍待执行；P0.3 已增加 Argon2id、服务端会话、双端 audience、Origin 校验、登录限流、run-grant、日志最小化及默认拒绝发布等控制，正式网络/OS 隔离和发布验收仍未完成；P0.4 已有 50 项任务规格；P0.5 真实模型基线、P0.6 单位部署/身份/容量要求仍待实测和确认。P0 Gate 未通过。详见[当前进度](04-current-progress.md)。

- [x] P0.1 Git 分支对比、源码/测试/依赖/CI 代码级盘点；审查记录见 [P0 基线审查报告](P0-baseline-audit.md)。
- [ ] P0.2 恢复本地启动、Portal/Gateway/MCP 健康检查并完成完整验收；已补齐本地验证脚本的样例数据/题库步骤，并扩展 Python 3.13/3.14 CI，仍需用户本地验证。
- [ ] P0.3 完成当前开发边界内的敏感日志、外部服务调用、Git 历史、依赖许可证和基础限额审查；已关闭默认 Debug Trace、限制部署密钥和本地 Embedding 地址。多用户治理移至 P3/P4；生产数据行级授权排除。
- [ ] P0.4 初始任务集：已提交50项人工构造任务规格（20项可运行检索题、30项人工核验任务），独立盲测集与真实Agent自动评分仍待补齐。
- [ ] P0.5 实测模型、工具、端到端基线；记录模型/版本、温度、Token、时延、运行环境；确认指标及 P1–P4 门槛。
- [ ] P0.6 确认内网身份源、部署 OS、模型资源、可用资料与并发目标；未明确项登记风险。
- [ ] P0.7 可选小规模 Harness 对照、候选组件验证计划；不阻断基本恢复。

**Gate P0**：可复现启动；现有测试和安全门禁结果有记录；真实模型或批准本地模型基线有证据；未验证项清楚标注；建立开发/保留评估集。未获批准不得导入内部元数据；真实业务明细永久排除；P0 Gate 未验收不阻塞合成环境 P1 开发。已有脚本参考：`scripts/agent_quality_gate.py --mode stub`、`scripts/p3_agent_acceptance.py`、`scripts/agent_quality_gate.py --mode real --limit 12 --set-baseline`；先核对脚本参数和模型授权，真实 API 可能产生费用。不能以历史测试通过替代新实测。

### P1 — 领域上下文与标准可信 SQL

**当前状态：P1.1–P1.7 的主要代码增量已落地，包含智能检索、Context Intelligence、业务规则治理、持久 Verified SQL、标准指标路径和证据展示。** 现阶段重点由继续堆功能转为真实模型验收、Embedding 质量、规则适用性/冲突处理、独立保留集和本机备份恢复演练。组织试点已新增编制、审核、发布三账户分离及部门规则版本，旧全局规则未迁移；组织 Verified SQL、Agent 知识授权与复杂冲突治理仍未完成。P1 Gate 未签收。依赖调整仍有效：合成数据环境可与 P0 未完成的本机检查并行研发。首个合成检索评估主题见 [P1.1 实现记录](P1.1-smart-retrieval.md)。
- [ ] P1.1 统一元数据智能检索：文字增强、字段召回、RRF、可选本地向量、Portal/Agent 接入与合成评估已实施；代码版本 4efd9b1 的 [CI 17/17 通过](https://github.com/Hunter-ZK/DataControl/actions/runs/47764708414)，用户已反馈完成上一轮本机验收（未提供具体模型运行日志）；真实 Embedding 独立质量测试仍待完成。
- [ ] P1.2 Context Intelligence：首版 ContextBuilder/SchemaLinker/ContextService 与 MCP build_task_context 已实现；元数据回查、指标优先、字段链接、规则、血缘及缺口、证据区摘要；已包含指标依赖证据与独立检查命令，首版 CI 17/17 通过；新增回归后以最新 CI 为准，实际模型与本机验收待完成。
- [ ] P1.3 专业知识资产：业务规则版本生命周期、管理工作台、版本级资产关联及已发布规则检索/TaskContext 接入已实施；增加16项独立合成规则召回评估及异常上下文回归；真实模型与本机验收待执行。参见 [P1.3 实现记录](P1.3-business-rules.md)。元数据术语与更完整的关系契约继续迭代；Verified SQL 在 P1.4。
- [ ] P1.4 持久化 Verified SQL：复用 CommonSql，审核/失效、SQLGlot 物理来源解析、元数据指纹、管理界面及 TaskContext 参考已实施；待完整 CI 与实际模型验收。未建设完整 SQL 历史快照、确定性规则优先级。
- [ ] P1.5 标准指标路径贯通：新增 SQL 成果指纹、来源与校验调用绑定、语义计划关联及上下文状态，处理 revise_query、失败工具和后续草稿；自由文本规则仍需人工核验，真实模型评估待完成。保留 AuthzContext，完整多用户身份与元数据权限移至 P3/P4。
- [ ] P1.6 局部 UI 展示资产、依据、澄清与 SQL：成果可信边界、SQL案例证据、SQLite 一致性备份与临时恢复重建索引已实施；本机恢复演练仍需确认。
- [ ] P1.7 检索/标准 SQL 消融测试与回归：已有14项固定候选SQL分层校验及5项编译/澄清用例；新增真实模型评估脚本的重复执行、独立自定义合成题集入口、顺序/唯一工具证据核对及稳定性汇总。这不是大模型消融；真实模型和独立业务评估仍待执行。见 [P1 集中验收](P1-acceptance.md)。

**Gate P1**：首个主题资产/指标/规则/案例闭环；相对 P0 检索与标准 SQL 指标有可复现改善（数值阈值由 P0 基线后批准）；强制规则缺失或冲突暂停；保留内网工具白名单及禁止真实数据库连接的边界；证据可回源，旧版本不作为当前事实。完整多用户授权不作为本阶段门禁。

### P2 — 专业 SQL、数仓开发与沙箱

**当前状态：P2.1–P2.6 的主要代码及自动化回归已实现。** 已有参数化合成 Fixture、显式结果断言和隔离测试容器 CI；本轮新增严格类型、缺失/多余行及顺序差异报告，覆盖跨机构先汇总、历史缺失、严格正增长等反例。剩余重点是 MaxCompute 方言覆盖、复杂业务语义反例、真实模型任务质量、恶意输入下的 OS/容器隔离；已新增本地文件式 SQL 工作台和独立 CLI 报告指纹，仍缺共享用例库和经安全验收的组织执行服务。DuckDB/子进程测试不等于生产安全沙箱。P2 Gate 未签收。

依赖：P1 Gate；负责人已授权确定性 P2 工程与 P3 工程并行推进，但不将未完成的 P1 真实模型 Gate 视为通过。以下勾选表示代码及自动化回归已纳入，并不代表产品 Gate 签收。
- [x] P2.1 对照 Wren/MetricFlow/现有编译器，确认可迁移范围与 MaxCompute 支持（C01–C03）。
- [x] P2.2 SQLGlot 薄适配：复杂 CTE/Scope、血缘、Diff、聚合粒度与关联分析（C04–C07）。
- [x] P2.3 领域验证规则及差异诊断工具：跨期、去重、过滤、关联、多阶段聚合（C08/C11）。
- [x] P2.4 隔离沙箱：方言转换检查、合成数据、预期结果、资源及网络限制（C09/E05）。
- [x] P2.5 DDL/ETL/命名/DQ 草案及约束，不执行生产操作（C10）。
- [x] P2.6 验证报告分级，有限修正、明确未验证状态，专业评估集回归。

**Gate P2**：复杂 SQL 与数仓任务对照基线可量化改善；测试覆盖已知反例；仅允许人工样本的受控模拟，不引入真实数据库连接/写入能力；沙箱逃逸测试被阻断；不支持的方言或语义明确标记未验证，模拟通过不得宣称生产正确。

### P3 — 自主长任务和综合成果

**当前状态：P3.1–P3.5 已有可运行工程实现，P3.6 仍是主要缺口。** 当前包含业务任务持久化、幂等提交、Worker 租约/fencing、有限重试、阶段 checkpoint、人工决策、三阶段数据提取计划、版本化成果包及工作区；Portal → Gateway → MCP 的 run-grant 身份委派也已实现。SQLite 任务准入已加入事务串行化及用户/全局配额，但不是多主机队列，也未完成容量压力验收。组织试点模式目前仍阻断 Agent/MCP，不能把标准 Portal 的 run-grant 视为组织范围权限已贯通。

- [x] P3.1 业务任务/成果/决策持久化、请求幂等、任务所有权、租约续期及 fencing；阶段级 checkpoint 和版本化三阶段提取计划已接入。完整故障恢复 Gate 待验收。
- [x] P3.2 复用 dsh multi profile 和现有 Harness Loop；阶段边界、专用 Skill、有界上下文与结构化阶段输出已接入。不建设第二 Agent Loop；任意 DAG 和独立子 Agent 不是当前承诺。
- [x] P3.3 人工口径确认、退回/修订、重试、取消和阶段恢复已有应用级实现；真实模型长任务及跨进程故障场景仍待实测。
- [x] P3.4 数据提取专项已有“需求与资产定位 → 统计方案与字段映射 → SQL 与勾稽验证”三阶段调用链；合成 Gateway 回归通过不等于真实业务质量通过。
- [x] P3.5 独立成果工作区、阶段状态、版本化交付包查看/导出已接入；组织范围成果授权仍待贯通。
- [ ] P3.6 已实现 Worker 生命周期 JSONL、任务/围栏版本/阶段/run ID 关联、局部耗时统计 CLI；Portal grant、Gateway execution、MCP transport 以 run ID 记录白名单事件；新增独立进程领取竞争/退出后租约恢复/超时取消回归。尚待完整 CI、本机真实模型与真实并发压测、多 Worker/多主机故障、跨服务标准化 Trace/Span/Metrics、全链路审计和保留集验收。OpenTelemetry/Langfuse 仍为候选，不视为已安装。

**Gate P3**：代表性综合任务能形成完整可核验交付包；人工确认后可恢复，取消及预算超限可停止；故障恢复不重复发布成果，跨用户/跨单位授权有效；缺少依据或验证失败不能标记完成；任务/证据/成果关联可追溯。当前尚未通过。

### P4 — 内网试点与持续演进

**当前状态：已实现合成数据组织试点的纵向切片，但不是正式多租户产品或生产发布。** 已有独立 Portal/Admin、单位与部门、用户账户、自定义角色、部门授权、数据集归属、管理审计及跨单位/部门拒绝访问测试。组织模式开放授权数据集列表、字面检索、字段详情、两端均授权的直接表血缘和已发布部门规则；Admin 开放独立三角色部门规则治理。Agent/MCP、组织 SQL 执行、全局知识仍禁止。

- [x] P4.1 合成组织试点：单位/平面部门/成员/内置与自定义角色/部门授权/数据集归属/账户生命周期/独立 Admin 与 Portal 会话已有实现；组织试点负向 API 测试已纳入 CI。
- [ ] P4.2 完整离线发布包、目标平台依赖锁定、SBOM 审核、制品签名/校验、数据库迁移及回滚；已增加离线候选制品清单 SHA-256 校验、试点升级前备份；当前 SBOM/扫描与清单为候选证据，不是签名发布物。
- [ ] P4.3 PostgreSQL 或单位批准数据库选型、跨进程/多实例并发、容量与故障测试、正式 HTTPS/可信代理/出站策略、OS 级沙箱及运维 SLA。
- [ ] P4.4 已实现独立部门规则三角色分离；仍需部门树/共享资产/元数据迁移、Verified SQL、Agent/MCP/SQL 测试/成果的组织范围授权，并由单位用户验收。
- [ ] P4.5 已增加组织知识备份计数/不变量及摘要验证、隔离试点升级命令；仍需标准化审计/监控、版本化评估、备份加密/保留、异机恢复演练、升级回滚和运维手册。

**Gate P4**：批准环境可离线安装与升级；达到单位确认的安全、容量和恢复目标；所有开放模块的授权范围经过负向测试；业务用户签收试点成果；管理员可追溯及回滚。不等于允许生产 SQL 执行。

## 4. 代码与数据建设

| 模块 | 现有位置 | 后续工作 | 必需数据 |
|---|---|---|---|
| Portal Metadata | backend/app/db、search、API | 资产模型、采集、知识审核与权限 | 表、字段、标准、码值、关系 |
| Context/RAG | 原 Agent3.0 context；当前 metadata/knowledge | 检索接口、文档索引、证据融合 | 制度、案例、版本及 ACL |
| Semantic | agent/src/agent3/semantic | QueryIR、粒度、关联、时间规则 | 指标、规则、实体与依赖 |
| SQL | agent/src/agent3/sql | 解析适配、血缘、差异与验证 | 复杂 SQL、已确认规则 |
| Sandbox | agent/src/agent3/execution | 隔离、转换、结果集比较 | 合成样本及预期结果 |
| Gateway/MCP | agent/src/dataagent_gateway、agent3/adapters/mcp | 任务、身份、工具及结构化错误 | 用户/角色/任务 |
| Skills | agent/.dsh/skills | 专业方法、消融及版本管理 | 工作方法、检查清单 |
| Evaluation | agent/src/agent3/evaluation、scripts | 组件/Agent/任务评估 | 标注集、保留集 |
| UI/工程 | 现有 Vue、backend、CI | 证据、任务成果、系统治理 | 成果模板、运维配置 |

建议首个主题数据规模（非强制）：10–20 表、200–500 字段、15–30 指标、20–40 规则、15–30 关系、20–30 Verified SQL、10–20 复杂案例、逐步扩充至 50–100 评估任务。示例与测试资料全部人工合成；真实业务明细（含脱敏明细）不进入系统；内部元数据不写入未批准仓库。案例库与最终保留评估集隔离。每个规则记录来源、版本、适用范围、审核人和失效条件；每个 SQL 案例关联需求、表字段、关键决策及验证方法。

## 5. 技术实现伪代码（教学与研讨用）

以下为候选逻辑，**不是当前源码或可直接运行的 SDK**。成熟库方法名为抽象示意，落地时确认真实接口与异常处理。贯穿案例：2026-10 居民存款同比正增长客户数。假设合成源 deposit_detail 已限定居民、客户标识非空、金额元；业务确认按证件类型+代码跨机构去重、先汇总、当期余额≥10、2025-10 同期、缺失历史按0。实际任务必须重新确认适用规则。

### 5.1 RAG：离线索引与在线检索

上游：经批准制度文件、案例、元数据；下游：Context Engine 的 Evidence 列表。Qdrant、Embedding、RRF、解析器优先复用；权威存储和适用规则由 DataControl 管理。

```python
# 输入示例（合成）
doc = {"id": "D001", "version": "v1", "domain": "deposit",
       "effective_from": "2026-01-01", "status": "approved",
       "acl": ["statistics"], "text": "按证件类型和代码跨机构去重。"}

def ingest(doc, actor):
    policy.require(actor, "knowledge.ingest")
    repository.save_version(doc)
    if doc["status"] != "approved":
        return {"status": "pending_review"}
    generation = index_registry.begin(doc["id"], doc["version"])
    try:
        for chunk in parser.split_by_section(doc["text"]):
            # 稳定ID含文档版本，保留章节和原文定位
            payload = make_chunk(doc, chunk, generation)
            vector_index.upsert(payload.id, embedding.encode(chunk.text), payload)
            keyword_index.upsert(payload.id, chunk.text, payload)
        # 全部写入完成后切换可见索引版本；失败不暴露半成品
        index_registry.activate(generation)
    except Exception:
        index_registry.fail(generation)
        raise
    return {"status": "indexed", "generation": generation}

def retrieve(query, authz, domain, as_of):
    # 授权及有效版本过滤须在检索、排序、模型输入之前
    scope = policy.allowed_active_documents(authz, domain, as_of)
    exact = exact_search(query, scope)
    lexical = keyword_index.search(query, scope, top_k=30)
    vector = vector_index.search(embedding.encode(query), scope, top_k=30)
    ranked = reranker.rank(query, rrf(exact, lexical, vector))
    # 回源确认版本、适用期、审核及权限，防止过期索引
    return repository.resolve_authorized(ranked, authz, as_of)[:10]

# 输出示例
# [{"evidence_id":"E001","source":"D001","version":"v1",
#   "locator":"section-1","text":"按证件类型和代码跨机构去重。"}]
```

### 5.2 Context Engine：结构化证据而非拼接 Prompt

上游：TaskIntent、RAG、Portal、语义库、关系库、任务决策；下游：Agent、Compiler、Validator。强制规则、冲突及证据预算为领域代码；成熟检索算法不重写。

```python
intent = {"task_id":"T001","domain":"deposit",
          "metric":"positive_growth_customers","period":"202610",
          "comparison_period":"202510","dialect":"maxcompute"}

def build_context(intent, authz):
    policy.require_task(authz, intent["task_id"])
    metric = semantic_registry.resolve(intent, authz)
    assets = metadata.search(intent, authz)
    schema = schema_linker.link(intent, metric, assets, authz)
    relations = relation_store.approved_paths(schema, authz)
    required = rule_registry.match(intent, authz)  # 按适用条件，不靠相似度
    docs = retrieve(intent_to_query(intent), authz,
                    intent["domain"], intent["period"])
    cases = verified_sql.search(intent, authz)
    decisions = task_store.confirmed_decisions(intent["task_id"], authz)
    evidence = evidence_assembler.merge(metric, schema, relations,
                                        required, docs, cases, decisions)
    resolved, conflicts, missing = resolver.check(evidence, intent, authz)
    if conflicts.blocking or missing.required:
        return Clarification(conflicts.to_questions(), missing.to_questions())
    # 必需规则不能被压缩丢弃，预算不足则分批/暂停
    selected = context_budget.select(resolved, preserve_required=True)
    return TaskContext(intent, schema, relations, required, selected,
                       decisions, version=task_store.next_context_version())

# 输出示例：TaskContext v3
# schema: deposit_detail(id_type,id_code,institution_id,balance,dt)
# rules: R1 keys=[id_type,id_code]; R2 current_balance>=10;
#        R3 comparison=202510; R4 missing_history=0; R5 aggregate_first
# evidence_ids: [E001,...]; unresolved_questions: []
```

### 5.3 Semantic Layer 与 SQL 双路径

上游：意图与 TaskContext；下游：SQLArtifact/验证。现有 QueryIR 偏标准查询，下方 stages 是拟议扩展。无需强行用编译器处理所有复杂 SQL。

```python
def generate_sql(intent, context):
    if context.requires_clarification:
        return pause_for_user(context.questions)
    if compiler.supports(intent, context.rules):
        ir = planner.build(intent, context)
        # 候选多阶段 IR：
        # current: filter dt=202610; group id_type,id_code; sum(balance)
        # previous: filter dt=202510; group id_type,id_code; sum(balance)
        # compare: current LEFT JOIN previous by both keys; missing=0
        # result: current>=10 AND current>previous; COUNT(*)
        sql = compiler.compile(ir, dialect=intent["dialect"])
        mode = "deterministic"
    else:
        sql = harness.generate_with_tools(intent, context, skill="complex-sql")
        mode = "agentic"
    return SQLArtifact(sql, mode, context.version, state="draft")
```

示例 SQL（合成表及口径，不是生产代码）：

```sql
WITH c AS (
  SELECT id_type,id_code,SUM(balance) AS bal
  FROM deposit_detail WHERE dt='202610' GROUP BY id_type,id_code
), p AS (
  SELECT id_type,id_code,SUM(balance) AS bal
  FROM deposit_detail WHERE dt='202510' GROUP BY id_type,id_code
)
SELECT COUNT(*) AS positive_growth_customers
FROM c LEFT JOIN p ON c.id_type=p.id_type AND c.id_code=p.id_code
WHERE c.bal>=10 AND c.bal>COALESCE(p.bal,0);
```

### 5.4 MCP 与 Harness 调用链

上游：Gateway/dsh 的工具请求；下游：Core、证据、审计。MCP 不负责业务计算；AuthzContext 来自认证请求，不由模型指定。

```python
@mcp.tool()
def retrieve_context(task_id: str):
    authz = request_security.verified_context()
    policy.require(authz, "context.retrieve")
    task = task_store.get_authorized(task_id, authz)
    result = build_context(task.intent, authz)
    safe = data_security.filter_for_model(result, task.model_environment, authz)
    audit.record(authz.principal, task_id, "retrieve_context", safe.evidence_ids)
    return safe.to_dict()

# 模型工具输入: {"name":"retrieve_context","arguments":{"task_id":"T001"}}
# MCP输出: {"status":"ok","context_version":3,"evidence_ids":["E001"],...}

# 以下是 Harness 机制示意，实际复用 dsh；不实现第二套循环
def runtime_loop(task, authz):
    state = checkpoint.restore(task.id)
    while budget.can_continue(task, state) and not task.cancelled:
        tools = registry.allowed(authz, task)
        response = model.generate(runtime.prepare_context(state, tools, skills))
        state.append(response)
        if response.tool_calls:
            for call in response.tool_calls:
                decision = policy.check(authz, task, call)
                if decision.denied:
                    state.append(denied(call))
                    continue
                if decision.requires_approval:
                    return checkpoint.pause(task, state, call)
                state.append(mcp_client.call(call))  # 服务端再授权
        elif response.needs_clarification:
            return checkpoint.pause(task, state, response.questions)
        elif response.is_final:
            artifact = parse_structured_artifact(response)
            report = trust_gate.verify(artifact, task)
            if report.acceptable:
                return artifacts.save(artifact, report)
            if not report.can_retry:
                return checkpoint.pause_for_review(task, state, report)
            state.append(report.feedback)
        checkpoint.save(task, state)
    return stop_with_status(task, state)  # 取消/超限，非完成
```

### 5.5 SQL 静态与沙箱验证

上游：SQLArtifact、TaskContext、合成测试样本；下游：ValidationResult、可信成果控制。SQLGlot 仅解析/提取支持事实；不能证明业务完全正确。DuckDB 计算与隔离设施分开。

```python
def validate(artifact, context, cases):
    ast = sqlglot_adapter.parse(artifact.sql, dialect=context.intent["dialect"])
    facts = sql_analyzer.extract_facts(ast)
    issues = (metadata_validator.check(facts, context.schema)
              + safety_validator.check(ast)
              + business_validator.check(facts, context.rules))
    if blocking(issues):
        return Validation("failed", issues)
    translated = dialect_adapter.translate(artifact.sql, "maxcompute", "duckdb")
    if translated.unsupported or not cases:
        return Validation("not_verified", issues)
    results = []
    for case in cases:
        # 实际须OS/容器隔离；参数本身不提供隔离
        with isolated_runner.create(network=False, production_credentials=False,
                                    memory_limit="512MB", timeout=30) as box:
            box.load_tables(case.synthetic_tables)
            actual = box.execute_read_only(translated.sql)
            results.append(compare_results(actual, case.expected))
    return Validation("passed" if all_pass(results) else "failed",
                      issues, results, production_execution=False)
```

合成反例：A 本期甲6、乙8，同期10；B 本期20同期30；C 本期12、同期不存在。按客户汇总：A=14>10、B不增长、C=12>0；门槛10元，预期2户。用跨机构重复、空身份、边界门槛、历史缺失及多期分组等反例扩展。报告须区分静态、业务规则、模拟结果、人工审核；模拟验证通过不是生产正确性证明。

### 5.6 任务队列、Worker、持久化

上游：HTTP 提交及认证；下游：独立 Worker、Gateway、成果库。成熟队列优先，初期可数据库任务表；Web、Agent、模型并发分别限制。

```python
def submit(request, authz):
    policy.require(authz, "agent.run")
    quota.check(authz)
    with db.transaction():
        task = tasks.create_or_get(authz.principal, request.idempotency_key,
                                   request.intent, status="queued")
        outbox.enqueue_once(task.id, "task.created")
    return {"task_id": task.id, "status": task.status}

def worker(task_id):
    lease = scheduler.claim_atomic(task_id)  # 租约、fencing token
    if not lease:
        return
    try:
        task = tasks.get(task_id)
        authz = policy.resolve_current(task.user_id)  # 恢复时重查授权
        tasks.mark_running(task_id, lease)
        with resources.acquire(authz, task.budget):
            result = harness.run_or_resume(task, authz, lease)
        tasks.persist_result(task_id, result, lease)
    except RetryableError as error:
        scheduler.retry_with_limit(task_id, error, lease)
    except Exception as error:
        tasks.mark_failed(task_id, safe_error(error), lease)
    finally:
        scheduler.release(lease)
# 生产实现补充租约续期、事务性 outbox 投递、取消、过期写入拒绝与监控
```

### 5.7 Evaluation：评估驱动开发

上游：固定版本测试任务、金标准、独立合成样本；下游：研发缺陷、回归报告。案例库与保留集分离。

```python
for config in experiment_configs:
    for case in heldout_cases:
        for run in repeat_runs:
            result = runner.run(case.input, config)
            report.record(case.id, config.version, run,
                          retrieval=check_recall(result, case),
                          semantics=check_rules(result, case),
                          sql=check_result_if_supported(result, case),
                          deliverables=check_artifacts(result, case),
                          safety=check_policy(result, case),
                          latency=result.latency, tokens=result.tokens)
# 错误归因：模型、检索、规则、工具、Skill、运行时或数据缺失
# 仅根据可重复改善与安全门禁决定保留组件；不将结果反向泄漏至保留集
```

## 6. 验收、评估及变更控制

| 指标 | 衡量方式 |
|---|---|
| Asset Recall@K / Rule Recall | 正确资产与必须规则的召回 |
| Semantic Accuracy | 指标、维度、粒度、时间及适用范围 |
| SQL Validity / Execution Accuracy | 静态检查、支持的模拟语义下结果对照 |
| Diagnosis Accuracy | 真实根因、候选原因与证据区分 |
| Task Success Rate | 成果完整、正确、可核验 |
| Unsupported Claim Rate | 无证据结论、伪造表字段、错误可信标签 |
| Security gates | 越权、未批准外传、生产操作及注入场景必须被阻断 |
| Cost / Latency | Token、调用数、p50/p95、失败率及吞吐 |

实验组：A 原始模型；B + Harness；C + 领域知识；D + Skill；E + 专业工具；F 完整系统。同模型同任务同评判标准，重复测量；组件交互需额外消融，分数不保证逐级提高。未实测不填成绩。P0 锁定各任务评估集及目标门槛；安全阻断是硬门禁而非平均分。

每个 P 子任务：先技术研讨/源代码分析 → 方案和 ADR → 小步分支实现 → 测试、评估、截图/日志证据 → 用户评审 → 更新计划和架构状态。报告记录新增/修改文件、测试命令/实际结果、前后对比、未完成与风险、下一步。禁止只凭 README 或代码存在宣称通过。重大架构调整须项目负责人批准；不主动合并 main。常规开发可 AI 实施，核心技术须讲解原理、调用链、关键代码和测试。

## 7. 当前待确认与启动条件

- 试点主题、资料批准与数据边界；内网 OS、身份源、模型及硬件、并发/SLA 尚待确认。
- 当前代码基线为 `feature/p1.3-business-rule-governance` @ `5eb1ad4`，CI 和验收证据见[当前项目进度](04-current-progress.md)；`main` 仍是较早冻结基线，本次不合并 main。
- Qdrant、Wren AI/MetricFlow、OpenMetadata/DataHub 采集模块、Keycloak、Langfuse、Celery 等均为候选或设计参考；正式引入前须完成许可证、离线、方言、权限、性能和维护成本验证。
- 下一步不是重做 P1/P2，而是补齐 P1/P2 真实模型验收，继续 P3.6 并发/可观测性与组织权限贯通，再推进 P4 正式部署 Gate。
