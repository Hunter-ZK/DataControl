# DataControl 2.1 行业标杆对标与技术选型记录

> 日期：2026-12-10 | 对应代码基线：`feature/p1.3-business-rule-governance` @ `221103e`
>
> 本文是[架构基线](01-architecture.md)和[P0–P4 路线图](02-development-roadmap.md)的技术参考补充，不建立新的研发阶段，不表示已安装或采用下列完整产品。

## 1. 结论

DataControl 不需要更换 Vue/FastAPI，也不需要把 OpenMetadata、Dify、Keycloak、LangGraph 等完整产品拼装成一个新平台。最合理的做法是：保留当前模块化单体和 Agent3/dsh 主线，按能力从成熟产品吸收可验证的设计、协议和局部组件。

本轮对标形成三类结论：

1. **保留现有技术主干**：Vue 3 + TypeScript、FastAPI、SQLAlchemy/Alembic、SQLite 开发基线、Agent3 Core、dsh、MCP、SQLGlot、DuckDB 合成测试。
2. **加强工程及产品验收**：统一授权语义、元数据治理、SQL Fixture/结果断言、Agent 运行可观测性、并发与恢复、正式部署供应链。
3. **不因行业产品流行而引入新依赖**：Keycloak、Dify、LangGraph、Langfuse、OpenMetadata、DataHub、Wren、MetricFlow、Qdrant、Celery/Redis 均须先做针对性验证；当前没有一项被批准为必须运行的第三方完整平台。

## 2. 对标产品及具体学习目标

| 标杆产品 | 主要能力 | 建议借鉴 | 不照搬的部分 |
|---|---|---|---|
| [OpenMetadata](https://github.com/open-metadata/OpenMetadata) | 元数据目录、资产详情、所有权、治理 | 资产实体、版本、责任人、治理状态和关系呈现 | 不部署整套数据治理平台；不连接真实业务库 |
| [DataHub](https://github.com/datahub-project/datahub) | 元数据模型、资产关系、所有权 | 实体契约、关系建模、变更及治理事件 | 不复制其完整服务栈 |
| [Wren AI](https://github.com/Canner/WrenAI) | 语义层、业务上下文、Text-to-SQL | 业务实体、指标、粒度和受治理关联 | 不引入第二套 SQL 规划/语义运行时 |
| [dbt MetricFlow](https://github.com/dbt-labs/metricflow) | 指标语义、实体键、Join Graph | 关联路径、粒度和 fan-out 风险约束 | 不将其当作当前 MaxCompute 生产编译器 |
| [Apache Superset](https://github.com/apache/superset) | SQL Lab、数据浏览、权限管理 | SQL 编辑器、对象浏览、历史/结果布局及权限呈现 | 不启用其真实数据源连接和 BI 执行能力 |
| [SQLMesh](https://github.com/TobikoData/sqlmesh) | SQL 测试、模型验证 | Fixture、预期结果、测试生命周期和差异报告 | 不迁移其完整调度/生产执行体系 |
| [dbt Core](https://github.com/dbt-labs/dbt-core) | SQL 单元测试 | 输入样本与期望输出分离、边界反例 | 不要求接入真实数仓 |
| [Keycloak](https://github.com/keycloak/keycloak) | 身份、会话、角色、管理控制台 | 账户生命周期、会话撤销、管理对象分层 | 当前不替换自有认证；需要 AD/LDAP/OIDC/SSO 时再评估 |
| [Dify](https://github.com/langgenius/dify) | 工作流、运行记录、调试 | 节点状态、执行轨迹、版本和错误呈现 | 不建设通用低代码 Agent 平台 |
| [LangGraph](https://github.com/langchain-ai/langgraph) | Agent 状态、checkpoint、中断恢复 | 持久状态、恢复语义、人工介入边界 | 不替换 dsh，不建设第二 Agent Loop |
| [Langfuse](https://github.com/langfuse/langfuse) | Trace、数据集、实验及评估 | 运行追踪、实验比较、反馈闭环 | 暂不作为必需运行依赖；先验证离线和数据留存 |
| [OpenTelemetry](https://opentelemetry.io/) | Trace、Metrics、Logs 标准 | 统一跨 Portal/Gateway/Worker/MCP 的 Trace/Span 关联 | 目前是 P3.6/P4 的技术候选，尚未接入完整链路 |

## 3. 对应源码与文档入口

- OpenMetadata 授权：[DefaultAuthorizer.java](https://github.com/open-metadata/OpenMetadata/blob/main/openmetadata-service/src/main/java/org/openmetadata/service/security/DefaultAuthorizer.java)；资产 Schema：[table.json](https://github.com/open-metadata/OpenMetadata/blob/main/openmetadata-spec/src/main/resources/json/schema/entity/data/table.json)。
- DataHub 资产模型：[DatasetProperties.pdl](https://github.com/datahub-project/datahub/blob/master/metadata-models/src/main/pegasus/com/linkedin/dataset/DatasetProperties.pdl)。
- Superset 权限：[security/manager.py](https://github.com/apache/superset/blob/master/superset/security/manager.py)；SQL Lab：[SqlEditor](https://github.com/apache/superset/blob/master/superset-frontend/src/SqlLab/components/SqlEditor/index.tsx)。
- Keycloak 用户管理：[UsersResource.java](https://github.com/keycloak/keycloak/blob/main/services/src/main/java/org/keycloak/services/resources/admin/UsersResource.java)。
- Dify 工作流：[workflow_entry.py](https://github.com/langgenius/dify/blob/main/api/core/workflow/workflow_entry.py)；运行 UI：[workflow/run](https://github.com/langgenius/dify/tree/main/web/app/components/workflow/run)。
- LangGraph 检查点：[checkpoint/base](https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint/langgraph/checkpoint)。
- SQLMesh 测试：[sqlmesh/core/test/definition.py](https://github.com/TobikoData/sqlmesh/blob/main/sqlmesh/core/test/definition.py)。
- Langfuse 评估：[Evaluation 文档](https://langfuse.com/docs/evaluation/overview)。

以上是代表性源码/文档阅读入口，不构成对上游项目全部代码的安全审计、许可证审计或实机性能比较。

## 4. DataControl 当前技术选型决策

| 领域 | 当前实现/候选 | 决策 |
|---|---|---|
| 前端 | Vue 3、TypeScript、Element Plus；独立 `web` 与 `admin-web` | 保留，不因 Superset/Keycloak 使用 React 而迁移 |
| 后端 | FastAPI、SQLAlchemy、Alembic | 保留模块化单体；按领域边界拆模块，不拆微服务 |
| 应用数据库 | SQLite 开发/受控合成试点；PostgreSQL 或单位批准关系库待 ADR | 不把 SQLite 的单机/单进程表现当作 50–200 用户容量证明 |
| 认证 | Argon2id、服务端不透明会话、Portal/Admin 独立 audience、Cookie/Origin 校验 | 继续完善；SSO/LDAP 需求明确后再评估 Keycloak/OIDC |
| 授权 | 旧 Casbin 与组织范围关系授权并存 | 统一授权语义和策略入口是正式发布前工作；不能把两套决策当作已统一 |
| 检索 | SQLite FTS5 派生索引、字面检索、智能词法及可选本地向量 | 先测召回、延迟和 ACL 过滤；Qdrant/OpenSearch 不预先引入 |
| 语义 | Agent3 Core、指标定义、QueryIR、现有编译器 | 借鉴 Wren/MetricFlow 的实体、粒度和关系契约，不复制第二套编译器 |
| SQL 分析 | SQLGlot 薄适配 | 保留 Scope/AST/Lineage/Diff 成熟能力；MaxCompute 方言覆盖单独验证 |
| SQL 测试 | DuckDB、人工合成 Fixture、独立 expected result、子进程资源限制 | 继续完善测试工作台；DuckDB 本身不是安全沙箱，OS/容器隔离另行验收 |
| Agent Runtime | dsh 主循环、Agent3 Core、Gateway、MCP | 保留唯一 Agent Loop；LangGraph 仅作为 checkpoint/恢复机制参考 |
| 任务并发 | 持久任务表、幂等键、租约/fencing、SQLite 准入限额 | 当前限于 SQLite 验证；多主机/更高吞吐需求明确后再做 Celery/Redis 技术验证 |
| 可观测性 | 结构化安全日志、运行事件、部分审计 | P3.6/P4 评估 OpenTelemetry；Langfuse 先做离线与隐私评估 |
| 发布 | CI、候选 SBOM/扫描、备份恢复脚本 | 正式锁定依赖、离线制品、签名、目标 OS 安装及恢复演练仍未完成 |

## 5. 本次对原路线图的增量

不新增 P0–P4 阶段，不改变现有业务主线。将以下要求写入对应阶段验收：

- **P1**：元数据质量、资产责任人、知识版本/适用范围、业务规则编审职责分离、检索权限过滤和回源校验。
- **P2**：SQL 编辑与结果验证工作台、可复用 Fixture、独立预期结果、边界反例、失败差异报告；模拟通过不得标记为生产正确。
- **P3**：Trace/Span/Metrics、任务与工具调用关联、Agent 评估集/实验、Worker 并发/取消/恢复压力测试。
- **P4**：独立管理端、组织/部门授权贯通所有开放模块、正式数据库和网络拓扑、离线发布/备份/恢复/回滚及单位验收。

## 6. 明确暂不引入的技术

没有实测瓶颈或明确单位要求前，不引入：Kubernetes、Kafka、Redis/Celery、微服务拆分、图数据库、OpenSearch、完整 OpenMetadata/DataHub 服务、完整 Dify/LangGraph Runtime、Keycloak 替换当前认证、Langfuse 常驻服务、真实业务数据库连接。

任何依赖引入或源码迁移均需登记上游仓库、固定 commit、许可证、传递依赖、离线可用性、安全审查、维护责任和回归测试。只参考产品交互或架构思想，不等于复制其源代码。
