# DataControl 2.1 系统架构与安全专项（S0）

基线 d4a8d7e；负责人已批准按 S0–S6 增量改造。此文件是实施约束，不是生产认证。

## 不变量与信任边界
- 数据域：仅应用账户、元数据、知识、任务及成果；永不连接真实业务数据库，不导入真实/脱敏业务明细，不执行生产 SQL/DDL。测试 SQL 仅人工合成库。
- 用户浏览器不可信；Portal 负责认证、授权及应用事务。普通用户不能访问他人私有成果；元数据默认需登录，是否按资产细分授权由单位确定。
- Gateway/MCP 是内部服务，loopback 不是认证。正式部署须验证服务主体及短时任务授权，用户身份由 Portal 注入，不由模型声明；MCP 和元数据访问最终执行授权。
- Agent/模型/工具输出均是不可信输入。Harness 不持有应用数据库、签名密钥及无关环境变量；正式环境仅允许批准的内网模型和工具，默认禁止公网出站。
- 保留 Vue、FastAPI、SQLAlchemy、SQLGlot、Agent3、MCP 及 dsh；模块化单体、独立受限执行进程。不得为重构复制 Agent Loop。
- SQLite 为开发/单用户基线；多人数据库 PostgreSQL 或单位批准关系库须经 ADR、迁移与并发验证后采用。现阶段不引入 Redis/Kafka/K8s。
- 数据库迁移、依赖安装、演示初始化及验证分离；应用数据不因 repair/verify 重置。索引可重建，权威数据不可静默覆盖。
- 正式发布默认拒绝；已知阻断项未消除时不得用环境变量宣称通过。开发模式仅允许受控本机、合成测试；不要导入内部敏感元数据。

## 目标拓扑
Browser -> HTTPS reverse proxy -> Portal/BFF (identity, authorization, knowledge, task control)
Portal/Worker -> authenticated Gateway -> restricted Harness -> task-authorized MCP -> scoped Portal facts
Harness -> approved local inference only; synthetic runner is evaluation-only with OS isolation.
Portal -> application DB; derived search index. No business database connection.
Audit/limits/config/backup/release across all boundaries.

## Threat model (STRIDE + Agent)
| Boundary | Threat | Required control / negative test |
|---|---|---|
| Browser/Portal | impersonation, IDOR, CSRF, credential theft | default auth, role and object checks, session revocation, cookie/CSRF |
| Portal/Gateway | direct API calls, replay, unauthorized cancel/resume | service identity, audience/task ownership, expiry and revocation |
| Gateway/Harness/MCP | injected instructions, excessive agency, credential inheritance | deny-by-default tool policy, scoped delegation, environment allowlist, OS sandbox |
| Metadata/knowledge | poisoned rule, stale context, race during approval | independent review, atomic revision, provenance and version binding |
| Model/embedding | external disclosure | approved endpoints, offline profiles, network egress deny |
| Queue/worker | duplicate writes, starvation, memory exhaustion | fencing, atomic claims, global quotas, bounded output, failure taxonomy |
| Build/release | compromised dependency, mutable artifact | locked dependencies, SBOM, SCA/SAST/secret scan, offline signed/checksummed release |
| Setup/backup | destructive seed, leaked local data | explicit synthetic seed, isolated verification, access-controlled backup/restore |

## ADR
- ADR-S01: retain modular monolith + process boundaries, no framework migration.
- ADR-S02: formal startup fail closed until identity propagation, service isolation, deployment and release gates actually implemented; do not permit overriding through a fake readiness flag.
- ADR-S03: separate human sessions and service credentials. Standard server-side sessions (or approved OIDC) preferred; existing HMAC tokens are transition-only, not production sign-off.
- ADR-S04: SQLite development compatibility remains; formal DB selection pending unit requirements and transaction/load tests.
- ADR-S05: no external providers in protected profiles; development provider compatibility only for synthetic tests.

## Implementation order
S0 architecture/deny release and destructive setup protections; S1 default auth/session/service identity; S2 model policy, restricted process, MCP delegation; S3 transactional governance and knowledge snapshots; S4 shared execution admission; S5 supply chain, audit, backups, deployment; S6 system acceptance. Each phase commits with regression and records residual risk. No main merge. CI passing alone is not security sign-off.
