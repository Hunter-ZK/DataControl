# P4 治理、SQL 工作台与交付工程核验

> 2026-12-10；工程基线 `5eb1ad4`。所有操作仅针对独立合成数据开发环境；真实模型、容量与正式安全 Gate 未签收。

## 1. 更新与迁移

先停止 Portal/Admin/Worker/Gateway 等使用相关应用数据库的进程。保留本地未提交工作，不强制重置。

~~~powershell
git status
git fetch origin
git switch feature/p1.3-business-rule-governance
git pull --ff-only
~~~

新增应用数据库 Alembic revision `20261210_0023`。普通开发实例先备份原有合成应用 SQLite 数据库，然后在确认配置指向该应用库后执行 `python -m alembic upgrade head`。绝不连接实际业务数据库。

已有组织试点必须使用专用升级入口，不要用普通默认数据库迁移替代：

~~~powershell
.\.venv\Scripts\python.exe scripts/organization_pilot.py upgrade
.\.venv\Scripts\python.exe scripts/organization_pilot.py serve
~~~

升级自动创建独立 SQLite 快照并检查完整性。首次试点使用 `init` 而非 `upgrade`；不删除或覆盖旧数据库。另按已有双前端启动流程启动 Portal/Admin，默认用户端 5173、管理端 5174。

## 2. 部门知识治理

在合成试点创建两个单位、至少两个部门和已归属数据集。用三个不同账号分别授予同一部门 BASIC + AUTHOR、BASIC + REVIEWER、BASIC + PUBLISHER。角色叠加不允许自审或自行发布。编制账号保存草稿并送审，审核账号提交审核意见，发布账号发布；新版本发布后替代旧版本。用户端仅可读取有资产权限的已发布版本。

验证跨部门、跨单位、未发布、撤销权限、过期 revision、自审和同一审核发布人均不能越权。旧全局规则与 Verified SQL 没有自动迁移；组织 Agent 不得访问这些新规则。

## 3. 本地文件式 SQL 工作台

使用普通非组织合成开发实例进入 `/workbench/sql-test`，编辑 SQL、人工 Fixture、人工预期结果，导出 JSON。页面不执行 SQL 或向服务器上传数据。复制导出文件至受控目录，在独立合成环境执行：

~~~powershell
.\.venv\Scripts\python.exe -m agent3.evaluation.sql_test_cases --input .local/synthetic-case.json --output .local/synthetic-report-01.json
~~~

输出文件必须不存在。导入报告，检查输入 SHA-256、预期/实际/差异；修改用例后旧报告必须失效。摘要匹配并不证明报告由可信执行器签发。恶意多用户执行服务仍不开放；隔离容器流程见部署 SQL 测试说明。

## 4. 自动化测试

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_scoped_knowledge.py backend/tests/test_organization_api.py backend/tests/test_migration_upgrade.py backend/tests/test_worker_process_recovery.py backend/tests/test_run_grants.py backend/tests/test_grant_telemetry.py backend/tests/test_knowledge_backup.py backend/tests/test_release_manifest.py
.\.venv\Scripts\python.exe -m pytest -q agent/tests/test_sql_test_cases.py agent/tests/test_transport_telemetry.py agent/tests/test_gateway_stream.py
npm --prefix web run build
npm --prefix admin-web run build
npm --prefix web run test:e2e
npm --prefix admin-web run test:e2e
~~~

CI 结论以最终提交对应的实际工作流为准。日志仅通过同一 run ID 关联 Portal grant / Gateway execution / MCP transport 和 Worker，不能当作完整 OpenTelemetry 或全链路审计。

## 5. 备份与候选交付

仅对已迁移的合成应用库运行备份。备份包含组织规则、用户与其他应用数据，不应上传或外发。

~~~powershell
.\.venv\Scripts\python.exe scripts/backup_knowledge.py --source .local/organization-pilot.db --output .local/pilot-backup-01.db --verify-rebuild
~~~

独立恢复核验使用 `--verify-snapshot PATH --expected-sha256 TRUSTED_DIGEST`；摘要应经独立可信渠道保管。临时恢复会撤销复制库中的会话/运行授权并重置运行态，不覆盖原库。备份加密、保留、异机实测尚未完成。

离线候选目录清单命令及限制见 [offline-candidate.md](../../deploy/linux/offline-candidate.md)。清单完整性校验不等于签名、依赖锁定、归档内容审查或正式部署批准。

## 6. 剩余 Gate

- 真实模型/Embedding/保留集、质量基线及真实负载必须在批准环境执行。
- 组织 Agent/MCP/SQL 执行、任务和成果 scope 必须覆盖每个数据访问工具及缓存，不能仅靠前端或入口角色检查。
- 正式 OS 隔离、HTTPS/可信代理/SSO、应用数据库选型、容量、离线锁定制品与签名、加密备份和恢复演练待验收。
- 不连接真实业务数据库，不执行生产 SQL/DDL，不解除生产 Gate；未完成全部阶段验收。

## 7. 2026-12-11 验收反馈修复

SQL 案例：管理员可以检索已登记的完整表名，保存前校验必填项，审核前使用“检查 SQL 来源”；错误明确显示未登记表名或字段校验原因。来源检查不执行 SQL、不证明字段及业务正确性。表单保留草稿与审核机制。

SQL 合成测试：默认表单分开编辑 SQL、人工测试表和人工预期结果，可载入 SUM=5 或同比正增长=2 的示例。导出用例至 .local/synthetic-case.json，在项目根目录复制并执行界面所示 PowerShell 命令，导入报告，核对实际和预期结果。高级 JSON 保留用于精确数值或复杂数据。仍未开启服务端任意 SQL 执行；CLI 仅在受控合成测试环境运行。

普通开发启动只启用官方 DeepSeek API，使用已有私有 .env 或 DEEPSEEK_API_KEY 环境变量。Worker 独立终端启动时需要设置 DATACONTROL_OFFICIAL_DEEPSEEK_DEV=1、DATACONTROL_ENV=development 和 DATACONTROL_ALLOW_EXTERNAL_TEST=0，再按现有 --serve 命令启动。历史本地/免费模型会话保留读取，新建官方会话。组织试点及正式发布门禁不变。只允许合成/公开测试数据发送外部 API。
