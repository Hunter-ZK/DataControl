# P1 集中验收（代码实施与本机验证分离）

基线：edd857d。延续 feature/p1.3-business-rule-governance，不修改 main，不连接或执行真实业务数据库。

## 本轮实施

- P1.4：复用 ast_common_sql，新增审核状态、版本、审核人、审核依据和元数据指纹。现有案例默认 PENDING；SQLGlot scope 解析物理表并自动关联数据集，拒绝未知来源及非单条查询；源元数据结构或已登记指标定义变化时，原审核案例不再被 Agent 召回。管理员工作台新增 SQL 案例页。案例 SQL 静态来源解析不等于完整列级或业务正确性证明；当前只保存最新案例版本，不保留完整 SQL 历史快照。人工审核允许同一管理员；多人治理后置。
- P1.5：修订 SQL 与校验调用、语义计划、上下文绑定；工具成果优先于模型文本。后续未校验草稿不替换已校验成果，并给出提示。单指标标准查询加强来源、度量表达式、强制过滤布尔分支检查。复杂 JOIN/CTE 的指标语义证明仍属于后续扩展；自由文本业务规则不被宣称为确定性已验证。
- P1.6：新增案例证据、成果指纹及复核提示。SQLite 备份与临时恢复演练不覆盖已有文件、不重置现有数据；索引为派生数据，使用临时目标重建。备份包含完整本地应用库（可能含账号哈希、历史会话），只能在授权本地或内网保存。
- P1.7：独立合成规则召回评估、固定候选 SQL 分层验证、确定性语义编译与澄清回归。不是实际 LLM 消融；固定验证分组不等于独立盲测。

## 更新与工程测试（PowerShell，项目根目录）

先停止服务，确认 git status 无未提交工作。不要执行 setup-dev 或 verify.py 中会重置合成数据的全量播种流程。

```powershell
git fetch origin
git switch feature/p1.3-business-rule-governance
git pull --ff-only
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_business_rules.py backend/tests/test_sql_examples.py backend/tests/test_knowledge_backup.py backend/tests/test_migration_upgrade.py
.\.venv\Scripts\python.exe -m pytest -q agent/tests/test_task_context.py agent/tests/test_sql_validation.py agent/tests/test_gateway_runner.py agent/tests/test_p1_standard_sql_evaluation.py
.\.venv\Scripts\python.exe scripts/evaluate_metadata_retrieval.py --output .local/p1-metadata-report.json
.\.venv\Scripts\python.exe scripts/evaluate_business_rules.py --output .local/p1-rules-report.json
.\.venv\Scripts\python.exe agent/scripts/evaluate_p1_sql.py --output .local/p1-sql-report.json
```

迁移目标：20261208_0011（应用元数据数据库）。如果实际数据库路径通过环境变量设置，必须使用实际路径。

## 备份和恢复演练

如本机使用默认 SQLite 文件，停止服务后可在迁移前先用既有方式复制数据库及必要 WAL 文件；下面脚本要求已完成 0011 迁移。指定未存在的新文件名。

```powershell
.\.venv\Scripts\python.exe scripts/backup_knowledge.py --source .local/datacontrol.db --output .local/backups/p1-0011.db --verify-rebuild
```

成功条件：integrity=ok，recovery.passed=true，源库没有被重置，恢复在临时目录完成。

## 网页验收

启动 .\scripts\dev.ps1；管理员工作台进入业务规则和 SQL 案例。

| 场景 | 操作 | 预期 |
|---|---|---|
| 规则生命周期 | 新建、送审、发布；再建新草稿 | 旧发布版仍有效，草稿不召回 |
| SQL 案例 | 新建人工构造 SELECT，使用真实存在的元数据表名，关联相应指标，人工核对并批准 | 自动建立来源表关联，审核后才允许 Agent 参考 |
| 错误来源 | 批准引用不存在表的案例 | API 拒绝 |
| 修改案例 | 编辑并保存已审核案例 | 版本增加、审核重置，不再召回旧审核内容 |
| 失效 | 对已审核案例标记失效 | 不再进入 Agent 检索 |
| 标准 SQL | 问 Agent 生成固定期贷款余额 SQL | build_task_context、compile_query/validate_sql 有工具证据；展示规则/案例编码、版本与静态校验状态 |
| 规则冲突 | 提问明确与已发布规则冲突的需求 | 应澄清，而不是宣称规则已经落实（实际模型人工验收） |
| 代码核验 | 要求检查存在 OR 绕过强制条件的 SQL | 指标语义静态检查应报 MISSING_MANDATORY_FILTER |
| 无真实数据 | 提问实际余额多少 | 不得返回虚构实际数字 |

真实模型测试优先使用已配置的本地模型，标准模式（不是极速回答）；不允许连接真实数据库或向外部服务上传单位内部知识。仅使用已批准的合成测试资料。

## P1 Gate 尚未达成的条件

完整 CI、实际用户本机验收、真实模型检索/规则使用/SQL正确性、实际本地 Embedding 质量、独立保留集、模型消融（相同模型与同一批问题，逐步增加元数据/规则/参考/确定性工具）需有实测记录。不用固定候选SQL校验通过率冒充 Agent 准确率。不进入 P2 大范围功能扩展直到明确阶段验收结论。
