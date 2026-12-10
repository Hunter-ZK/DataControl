# DataControl 2.1 项目架构基线（行业对标修订版）

> 版本：2.1-draft.1 | 日期：2026-12-10 | 状态：按当前开发分支更新，待项目负责人评审；不构成生产验收
>
> 配套：[开发路线图](02-development-roadmap.md) · [行业标杆对标](03-industry-benchmark.md) · [当前项目进度](04-current-progress.md)
>
> 当前代码基线：`feature/p1.3-business-rule-governance` @ `5eb1ad4fae3eaa2a91528beab449b343c8ad1c22`（2026-12-10）。本文件记录架构目标与当前代码边界，不代表真实模型、本机部署或生产验收通过。历史 [V4 架构](../01-architecture.md)、[迁移记录](../P3-AGENT-MIGRATION.md)、[旧交付计划](../10-plan.md) 保留作历史依据；具体实现以批准的 ADR 和当前进度记录为准。

## 1. 产品目标与约束

面向单位内网的金融统计、数据提取及数仓开发人员，建设数据资产门户与 Data Agent 双核心专业工作平台。门户管理权威资产和知识，Agent 在权限范围内自主检索、分析、开发、验证和交付；关键业务口径及成果须人工确认。目标是可推广、可维护、可扩展的自有系统，而不是其他数据中台的外壳。

| 能力 | 目标交付 |
|---|---|
| C1 资产发现与业务理解 | 相关表字段、指标、关系、制度依据及适用范围 |
| C2 可信 SQL | 结构化意图、SQL、证据及分级验证报告 |
| C3 复杂 SQL 诊断 | 结构/粒度/关联/时间差异、候选根因、排查 SQL、验证记录 |
| C4 数仓开发 | 模型、命名、DDL、ETL、DQ 草案 |
| C5 数据提取需求 | 需求清单、字段映射、统计方案、分表 SQL、勾稽关系及交付包 |

边界（负责人已确认）：永久排除真实业务数据库连接、生产 SQL 执行/写入、真实业务数据预览、生产数据行级权限及生产任务调度。系统仅保存技术/业务/语义/关系元数据、人工构建的示例 SQL 与测试数据，以及自身账户、任务及成果；不引入真实明细或脱敏真实明细。可用人工合成样本做模拟验证，与应用元数据存储分开。正式内网版本不调用公网模型、Embedding、搜索或外部工具；允许审查后集成开源源码/库及内网自管服务。元数据访问范围按单位实际要求，身份管理主要服务会话归属、成果及知识维护；完整多人治理不阻塞单用户合成环境的业务研发。

## 2. 架构原则与开源复用

- DataControl 为唯一交付仓库和产品主线。Portal 持有权威事实、身份、业务任务及成果；Agent3 Core 持有专业规则、语义/SQL 逻辑；dsh 持有开放式模型循环。保留 Gateway/MCP 协议边界，禁止重复建设 Agent Loop。
- 不部署 OpenMetadata、DataHub、DB-GPT 等完整产品作为必需业务依赖；优先直接使用库，选择性源码迁移或维护 fork，必要时采用架构借鉴。Qdrant、模型服务、数据库等自管基础设施可独立进程运行，不等于依赖其他数据中台。
- 现有 Vue/FastAPI/SQLAlchemy、SQLGlot 薄适配、dsh、MCP 和门户风格优先保留。不得将学习目标变成重写成熟解析器、数据库、检索算法。
- 单仓库、模块化单体优先；根据资源隔离与扩容需要分进程。跨模块共享契约而非随意跨层访问。新增模块先在现有目录内落地，避免无收益重构。
- 迁移前审查许可证、传递依赖、MaxCompute 方言、离线可用性和安全；记录上游 repo/commit/license/迁移范围/本地改动/测试/维护责任。未经审查不得复制源码。索引是派生数据，权威事实由门户维护。

## 3. 总体架构图

图例：绿框 = 已有实现；蓝框 = 有基础待完善；红框 = 未建设或尚未核实完整实现。绿框不等于真实模型或生产验收通过。框色为当前实现状态，分组为职责层次；箭头为主要逻辑依赖，并非所有请求必须逐层通过。横向能力贯穿各层。

```mermaid
flowchart TB
  subgraph L1["L1 产品交互层"]
    direction LR
    Portal["资产门户 / 浏览检索"]:::done
    AgentUI["Agent 工作台"]:::done
    Workspace["长任务成果工作区"]:::improve
    Admin["管理后台 / 知识审核"]:::improve
  end
  subgraph L2["L2 应用服务层"]
    direction LR
    API["Portal API / 资产服务"]:::done
    GW["Gateway / 会话及事件流"]:::improve
    TS["Task Service / 持久化"]:::improve
    KS["知识治理 / 成果版本"]:::improve
  end
  subgraph L3["L3 Agent Runtime"]
    direction LR
    DSH["DeepSeek Harness / Agent Loop"]:::done
    MP["Model Provider / Runtime Adapter"]:::improve
    PL["Planning / Skills / Subagent"]:::improve
    HITL["Checkpoint / 人工确认及恢复"]:::improve
  end
  subgraph L4["L4 能力接入层"]
    direction LR
    MCP["MCP Server / Client"]:::done
    TOOLS["Tool Catalog / 结构化契约"]:::improve
    GUARD["Guard / Authz"]:::improve
  end
  subgraph L5["L5 领域智能层"]
    direction TB
    subgraph CTX["Data Context Engine"]
      direction LR
      META["元数据 / Schema / 关系检索"]:::improve
      RAG["混合元数据检索 / RAG 扩展"]:::improve
      ASM["TaskContext / 字段链接 / 证据组装"]:::improve
    end
    subgraph SQL["Semantic & SQL Engine"]
      direction LR
      SEM["Semantic Registry / QueryIR / Compiler"]:::improve
      ONT["业务本体 / 关系约束"]:::todo
      AST["SQL AST / Lineage / Validator"]:::improve
      BOX["受控 Sandbox 验证"]:::improve
    end
    subgraph TASK["Task & Quality Engine"]
      direction LR
      SK["专业 Skills / DDL / ETL"]:::improve
      DIAG["复杂 SQL 差异诊断"]:::improve
      REQ["需求分析 / 综合成果生成"]:::improve
      EVAL["Evaluation"]:::improve
    end
  end
  subgraph L6["L6 知识与数据层"]
    direction LR
    DB["元数据事实库 / 派生文字索引"]:::done
    MD["语义模型 / 资产关系"]:::improve
    KB["业务元数据规则与案例 / 向量索引"]:::improve
    CASE["Verified SQL / 评估数据"]:::improve
    ART["任务 / 成果及版本存储"]:::improve
  end
  subgraph L7["L7 基础设施与部署层（内网自管）"]
    direction LR
    INF["SQLGlot / DuckDB 基础适配"]:::done
    MODEL["本地模型 / 关系数据库生产配置"]:::improve
    IDX["SQLite 向量索引 / 本地 Embedding"]:::improve
    QUEUE["队列 / Worker / 沙箱隔离"]:::improve
    DEP["HTTPS / 离线发布 / 备份"]:::todo
  end
  subgraph SYS["横向系统治理（贯穿 L1–L7）"]
    direction TB
    S1["S1 认证 / RBAC / 资产与工具授权"]:::improve
    S2["S2 网络隔离 / 密钥 / 数据防泄漏"]:::todo
    S3["S3 AI 可信 / 注入防护 / 证据与审批"]:::improve
    S4["S4 并发 / 限流 / 调度 / 资源隔离"]:::improve
    S5["S5 重试 / 幂等 / 恢复 / 降级"]:::improve
    S6["S6 日志 / 指标 / 追踪 / 审计"]:::improve
    S7["S7 测试 / CI / 供应链 / 发布回滚"]:::improve
  end
  Portal --> API
  Admin --> API
  AgentUI --> GW
  Workspace --> TS
  API --> DB
  API --> KS
  GW --> DSH
  TS --> GW
  DSH --> MP
  DSH --> PL
  PL --> HITL
  DSH --> MCP
  MCP --> TOOLS --> GUARD
  GUARD --> CTX
  GUARD --> SQL
  GUARD --> TASK
  CTX --> SQL
  CTX --> TASK
  SQL --> TASK
  CTX --> DB
  CTX --> KB
  CTX --> CASE
  SEM --> MD
  TASK --> ART
  AST --> INF
  BOX --> INF
  MP --> MODEL
  RAG --> IDX
  TS --> QUEUE
  SYS -. "贯穿所有层" .-> GW
  SYS -.-> GUARD
  SYS -.-> DB
  SYS -.-> DEP
  classDef done fill:#f0fdf4,stroke:#26965b,stroke-width:2px,color:#14532d;
  classDef improve fill:#eff6ff,stroke:#377bd1,stroke-width:2px,color:#1e3a8a;
  classDef todo fill:#fef2f2,stroke:#d65353,stroke-width:2px,color:#7f1d1d;
```

### 3.1 层级职责与现有实现

| 层 | 现有位置或证据 | 改进边界 |
|---|---|---|
| L1 | Vue 资产门户、Agent 工作台、调试工作台 | 局部新增知识审核、证据、任务/成果 UI；保留整体风格 |
| L2 | `backend/app/`、`agent/src/dataagent_gateway/` | 统一任务 ID、状态、成果与授权；门户可独立检索 |
| L3 | `agent/dsh/`、headless profiles | dsh 主用；对照其他开源 Harness；不重写通用循环 |
| L4 | `agent/tool-catalog.json`、`agent/src/agent3/adapters/mcp/`、guard-plugin | 20 项已有工具；动态身份、权限、错误与证据契约 |
| L5 | `agent/src/agent3/{metadata,semantic,sql,services,knowledge,evaluation,execution}/` | 保留 Agent3 Core；增量实现上下文、诊断、业务验证 |
| L6 | Portal relational store、`backend/app/search/`、语义 fixtures | 权威事实与派生索引分离，持久知识、案例及版本 |
| L7 | SQLite 开发、SQLGlot、DuckDB 适配、llama.cpp 路径 | 内网模型、数据库、检索、队列、隔离及运维；选型待验证 |

### 3.2 当前基线的限制（按 2026-12-10 代码更新）

- 元数据检索：`backend/app/search/engine.py` 仍以 SQLite FTS5 保存派生索引，实际字面检索采用参数化 LIKE 与确定性排序；`search/smart.py` 增加词法候选与可选本地向量检索。向量存储仍是 SQLite 实现，Qdrant/OpenSearch 均未选为正式依赖。
- 领域上下文：P1.1 智能检索、P1.2 ContextService/SchemaLinker/TaskContext 已接入 Portal、Agent/MCP 和证据展示；真实 Embedding 与真实模型质量仍需单独评估。
- 业务知识：业务规则和 Verified SQL 已有持久化、版本、审核状态、元数据关联及上下文引用；旧全局规则仍保留原治理流程；组织试点新增独立部门规则表、同部门资产授权交集、编制/审核/发布三个不同账户、版本替代及发布后可见。未迁移旧规则或 Verified SQL，未接入组织 Agent 上下文，完整冲突治理待完成。
- Agent 身份：MCP 已从静态 PoC 身份改为 Portal 签发/校验的 run capability，并使用请求级身份上下文；但组织试点模式有意阻断 Agent/MCP 和旧版全局业务 API，组织身份到 Agent 工具的完整授权闭环尚未开放。
- 身份与浏览器会话：已有 Argon2id、服务端不透明会话、Portal/Admin 独立 audience、HttpOnly Cookie、Origin 写请求校验、会话撤销及登录限流。当前浏览器 Origin 策略仍是本机开发约束，正式 HTTPS 域名、可信代理、SSO/step-up 与生产密钥托管未验收。
- SQL 测试：已有参数化合成 Fixture、独立预期结果断言及受限子进程执行；DuckDB/子进程资源限制不等于抵御恶意多租户的 OS/容器安全沙箱。增加 Fixture 类型严格检查、结果差异和边界业务反例；标准 Portal 新增本地文件式 SQL 工作台，独立 CLI 生成绑定输入 SHA-256 的报告，不上传、不通过 HTTP 执行 SQL；不得把模拟通过解释为生产 SQL 正确。
- 并发与任务：持久任务、幂等键、租约/fencing、阶段 checkpoint、取消及 SQLite 任务准入限额已有实现；当前限额是工程默认值，不是容量实测。本轮增加独立进程领取竞争、退出后的过期租约恢复、旧围栏拒绝及超时取消回归；完整多进程压力、多主机和正式 PostgreSQL 并发行为尚未验证。
- 组织管理：已有合成数据组织试点，包括单位、平面部门、用户、内置/自定义角色、部门授权、数据集归属、独立 Portal/Admin 入口及管理审计。组织试点开放受控资产列表/详情、两端均授权的直接表血缘和部门规则治理；组织 Agent/MCP、共享 SQL 执行、全局知识及其余未做 scope 的 API 仍禁止。
- 运行追踪：Worker 已提供本地白名单 JSONL 生命周期事件、任务/围栏版本/阶段/Gateway run ID、耗时与结果分类，以及离线统计 CLI；没有 Prompt、SQL、凭据或模型正文。Portal grant、Gateway execution 和 MCP transport 已补充同一 run ID 的白名单结构化日志；暂未接入 OpenTelemetry 标准 Trace/Span/OTLP 导出，也不等于不可篡改审计。
- `agent/runtime-manifest.json` 仍标记 `realModelAccepted=false`；真实模型端到端验收、本机完整验证、独立保留集和正式发布 Gate 均未通过。

详见[当前项目进度](04-current-progress.md)，不要将代码存在、CI 通过或合成测试通过等同于正式产品验收。

## 4. 核心架构与共享契约

### 4.1 领域上下文

Context Engine 不是 RAG 的别称。输入 TaskIntent + AuthzContext + 已确认决策 + 知识版本；输出 TaskContext（资产/指标/关联/强制规则/案例/证据/冲突/版本）。按需检索，不将全部知识塞入提示词。强制规则依据适用条件注入；相似度不能决定权威性。缺少必要口径或冲突未解决时暂停澄清。

RAG 离线：将元数据、人工整理规则/示例按稳定资产或条款组织 → 审核、持久化 → 构建文字及向量索引 → 原子切换有效版本。不默认引入内部原始文档或真实业务记录。在线：权限/业务范围过滤 → 精确、关键词、向量、关系召回 → 融合/重排序 → 回源检查权威版本 → 返回证据。P1.1 首版复用 SQLite、httpx、内网 llama.cpp Embedding 适配；Qdrant 待容量实测后评估。

### 4.2 双 SQL 路径

标准指标：自然语言 → QueryIR → 受治理语义编译 → SQL。复杂任务：Agent + TaskContext + Skill + SQL Tools → 候选 SQL。两条路径共同经过静态、元数据、业务规则、可用时模拟结果测试及人工审核。编译器不支持的操作不得默默推断关联或强行编译。SQLGlot 用于 AST、Scope、Lineage、Diff 等成熟能力；MaxCompute 方言及转换须独立验证。DuckDB 不是安全沙箱本身。

### 4.3 任务、身份及成果契约（候选，不是现有 DTO）

| 契约 | 关键字段与约束 |
|---|---|
| AuthzContext | principal、roles、scope、purpose；服务端验证，模型不得提供身份 |
| TaskIntent | task_id、task_type、domain、metric、period、dialect、deliverables |
| Evidence | evidence_id、asset/document_id、version、source locator、validity、scope、authority |
| TaskContext | task_id、version、schema、metrics、relations、rules、examples、decisions、conflicts |
| Decision | task_id、decision_id、question、approved_value、reviewer、version |
| Artifact | artifact_id、task_id、kind、content_hash、context_version、validation、review_state |
| Validation | status、checks、issues、evidence_ids、unsupported、sandbox scope |
| TaskState | state、attempt、lease/fencing token、checkpoint、budget、cancel_flag |

所有读取和成果下载均重新授权；任务恢复重查权限。关键决策绑定任务、参数与版本；审批不等于提升权限。可信结果不能靠 LLM 自述判定；校验失败或证据缺失时返回未验证/待确认状态。

### 4.4 状态与长任务

```mermaid
stateDiagram-v2
  [*] --> QUEUED
  QUEUED --> RUNNING
  QUEUED --> CANCELLED
  RUNNING --> WAITING: 人工澄清或审批
  WAITING --> QUEUED: 确认后恢复
  WAITING --> CANCELLED
  RUNNING --> RETRY: 可重试错误
  RETRY --> QUEUED: 预算内
  RETRY --> FAILED: 超限
  RUNNING --> FAILED: 不可恢复错误
  RUNNING --> CANCELLED
  RUNNING --> COMPLETED: 成果通过验收规则
  COMPLETED --> [*]
  FAILED --> [*]
  CANCELLED --> [*]
```

Harness 管运行循环，应用服务持久化业务任务与可见活动/成果。长任务应有断点、有限重试、取消、预算及证据版本；未完成成果只能按草案交付。采用幂等键、租约续期与 fencing token 防止过期 Worker 重复写入。

## 5. 系统工程与安全规划

| ID | 能力及必要性 | 可行实施方式 | 阶段 |
|---|---|---|---|
| S01 | 认证：确认主体 | 现有账户；按单位要求适配 AD/LDAP/SSO | P0/P4 |
| S02 | RBAC：区分职责 | 保留现有账户；多用户会话、成果及维护授权 | P3–P4 |
| S03 | 元数据访问授权（按需） | 若单位不允许全员共享元数据，才增加资产 ACL；无生产行级权限 | P4 按需 |
| S04 | 工具授权：阻止越权 | MCP 服务端 policy enforcement、最小权限 | P0–P1 |
| S05 | 网络：防止外传 | HTTPS、访问区/服务区隔离、出站默认拒绝 | P0/P4 |
| S06 | 密钥：防泄露 | 独立服务账号、系统密钥存储、轮换 | P0 |
| S07 | 元数据与应用安全 | 不引入业务明细；日志最小化、文件限制、仓库/Git历史扫描 | P0/P4 |
| S08 | AI 安全 | 文档/工具输出不可信；参数校验、限权、审批、注入测试 | P0–P2 |
| S09 | 可信成果 | 证据/版本、静态与业务校验、人工审核 | P1–P3 |
| S10 | 并发调度 | 短请求直达；长任务持久队列与 Worker | P0/P3 |
| S11 | 资源限制 | 每用户/全局并发、Token、时间、文件/内存额度 | P0–P3 |
| S12 | 任务恢复 | 持久状态、checkpoint、租约 | P3 |
| S13 | 幂等一致性 | 唯一键、事务、outbox、乐观锁/fencing | P1–P3 |
| S14 | 容错 | 有界重试、熔断、故障隔离、明确降级状态 | P2–P3 |
| S15 | 审计 | 用户、任务、工具、证据 ID、操作结果；限制正文 | P0–P4 |
| S16 | 可观测 | 结构化日志、Metrics、Tracing；OpenTelemetry 候选 | P0–P4 |
| S17 | 备份恢复 | 数据库/文件备份、索引可重建、恢复演练 | P1/P4 |
| S18 | 离线部署 | 固定依赖、镜像及权重校验、内网安装脚本 | P0/P4 |
| S19 | 供应链 | SBOM、许可证、依赖漏洞、哈希及版本 | P0–P4 |
| S20 | 发布回滚 | CI、迁移测试、版本包、兼容性及回滚 | P0–P4 |
| S21 | 高可用 | 根据 SLA 选多实例/数据库 HA，不提前上集群 | P4/以后 |
| S22 | 管理后台 | 用户、模型、任务、知识、运行配置 | P3–P4 |

### 5.1 内网部署拓扑

```mermaid
flowchart TB
  U["单位内网用户"] -->|"HTTPS"| P["反向代理 / 认证接入"]
  P --> A["Portal / Gateway"]
  A --> Q["持久任务队列"]
  Q --> W["受限 Agent Workers"]
  W --> M["内网模型 / Embedding"]
  W --> T["MCP 专业工具"]
  A --> D["权威数据库 / 文件存储"]
  T --> D
  T --> I["派生检索索引"]
  T -->|"受控请求"| S["独立隔离沙箱 / 合成测试数据"]
  S -. "产品永久边界" .-> N["不连接任何真实业务数据库"]
```

开发可以单机逻辑隔离；生产依单位安全要求定拓扑、账户、网络分段和审计保留期限。沙箱必须操作系统/容器级隔离、限制网络文件和资源；只允许支持的 SQL，禁止任意文件、扩展、外部访问及生产凭据。模型及检索组件不得静默外传。Web 并发、Agent 并发、模型并发分别限额；初期持久任务表+受限 Worker，必要时采用成熟队列。DataControl 自身应用数据库以 SQLite 作为开发/受控试点基线；正式多人部署优先评估 PostgreSQL 或单位批准的关系库，须经 ADR、迁移、事务和并发测试后确定；不预设硬件、SLA 或性能指标。

## 6. 数据架构

| 数据类别 | 权威存储 | 派生与用途 |
|---|---|---|
| 表字段、码值、标准、所有者、关系 | Portal 关系库 | 文字/向量索引、Schema Linking |
| 业务术语、规则、指标、关联基数与粒度 | 版本化结构化模型 | 语义编译、强制规则、关系检索 |
| 业务口径、标准规范的元数据 | 人工整理的定义、规则及来源版本 | 结构化检索、引用定位；不要求导入原始制度文件 |
| Verified SQL、案例 | 持久案例库、审核与失效状态 | 检索复用，不自动成为全局规则 |
| Task/Decision/Artifact | 权威任务及成果存储 | 恢复、审计、版本追溯 |
| 合成数据及评估集 | 独立批准的测试存储 | 沙箱验证、回归；保留集不进入检索 |

不将真实客户标识、真实业务明细（包括脱敏明细）引入 DataControl；内部元数据不得写入未批准仓库。索引构建、过期处理、ACL 更新须可回溯；检索时回源确认版本。知识由候选 → 审核 → 发布 → 失效，不默认自动学习用户纠正。

## 7. 延后和待决策

不预先引入 Kubernetes、Kafka、图数据库、全套 ABAC、微服务、微调平台。P0 明确实际内网限制、批准模型及资料、部署操作系统、硬件/并发/SLA、身份源及数据库；P1/P2 经实验确认 Qdrant、Wren AI、MetricFlow 等。具体许可证及方言兼容性未审计，不承诺直接迁移成功。重大技术变更须先讨论及记录 ADR，再实现；不合并 main 直至明确批准。

## 8. 参考资料

- [历史 Agent3.0 Context](https://github.com/Hunter-ZK/Agent3.0/tree/main/sql_pilot_engine/context)；[迁移说明](https://github.com/Hunter-ZK/DataAgent-dsh/blob/main/docs/MIGRATION.md)
- [MCP](https://modelcontextprotocol.io/)；[SQLGlot](https://github.com/tobymao/sqlglot)；[Qdrant](https://github.com/qdrant/qdrant)；[DuckDB 安全](https://duckdb.org/docs/stable/operations_manual/securing_duckdb/overview)
- [OpenMetadata](https://github.com/open-metadata/OpenMetadata)；[DataHub](https://github.com/datahub-project/datahub)；[Wren AI](https://github.com/Canner/WrenAI)；[MetricFlow](https://github.com/dbt-labs/metricflow)
- [Spring AI Alibaba DataAgent](https://github.com/spring-ai-alibaba/DataAgent)；[DB-GPT](https://github.com/eosphoros-ai/DB-GPT)；[Vanna](https://github.com/vanna-ai/vanna)；[Deep Agents](https://github.com/langchain-ai/deepagents)
- [Ragas](https://github.com/explodinggradients/ragas)；[Spider 2.0](https://github.com/xlang-ai/Spider2)；[OWASP GenAI Security](https://genai.owasp.org/)

参考仅用于后续组件调查，不表示已通过许可证或实测审查。


## 9. 行业标杆对标与技术决策

本轮对标的结论不是更换现有技术栈，而是用成熟产品校准领域模型、授权边界、SQL 测试、Agent 运行及交付标准。详细产品映射、源码入口、采用/不采用决策见[行业标杆对标记录](03-industry-benchmark.md)。

| 能力域 | 主要参考 | DataControl 决策 |
|---|---|---|
| 元数据目录与治理 | OpenMetadata、DataHub | 借鉴资产实体、所有权、版本、关系和治理生命周期；不部署完整数据中台 |
| 语义层与业务上下文 | Wren AI、dbt MetricFlow | 借鉴实体、粒度、关联路径和指标语义；保留 Agent3 Core，不引入第二套语义运行时 |
| SQL 工作台与权限交互 | Apache Superset | 借鉴 SQL Lab 编辑、资产浏览和权限呈现；不接入真实业务数据库 |
| SQL 单元测试 | SQLMesh、dbt Core | 借鉴 Fixture、预期结果、断言和差异报告；继续使用人工合成数据及独立测试环境 |
| 身份与管理 | Keycloak | 借鉴身份生命周期、会话与管理控制台；当前 Argon2id/服务端会话继续演进，SSO 需求明确后再评估 OIDC/Keycloak |
| Agent 编排 | Dify、LangGraph | 借鉴运行历史、节点状态、checkpoint 和人工中断；dsh 仍是唯一 Agent Loop |
| 可观测与评估 | OpenTelemetry、Langfuse | 将标准 Trace/Span/Metrics 纳入 P3.6/P4 选型；Langfuse 仅候选，须先验证离线、隐私和运维成本 |
| 任务并发 | Celery 等成熟队列 | 当前持久任务表继续使用；只有 SQLite/单 Worker 实测出现瓶颈且完成离线与一致性验证后才评估队列迁移 |

技术栈继续采用 Vue 3 + TypeScript、FastAPI、SQLAlchemy/Alembic、Agent3 Core、dsh、MCP、SQLGlot 与 DuckDB 合成测试。SQLite 继续作为开发/受控试点基线；正式多人数据库须通过 ADR、迁移、事务和并发测试后再选型。不得为追逐 Star 数量引入不必要的微服务、Kafka、Redis、Kubernetes 或完整第三方平台。
