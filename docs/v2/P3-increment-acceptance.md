# P3 首批工程增量验收

P3 工程启动经负责人授权，P1/P2 正式产品 Gate 仍未签收。原有会话及工作区不变；业务任务单独持久化，复用 Gateway 与 dsh multi profile，不建设第二 Agent Loop。

## 数据和运行边界

- 三张新增应用数据库表：sys_agent_business_task / sys_agent_task_artifact / sys_agent_task_decision，迁移 20261209_0012。仅存用户业务需求、已确认决策、任务元数据及生成成果，不存真实业务明细。
- API 仅允许登录用户创建、查看及操作自己的任务。请求键幂等；任务状态版本、租约和尝试数用于隔离旧 Worker；草案按尝试编号保存，人工确认绑定版本和成果。
- Worker 仅允许 local-deepseek multi，单次领取，尝试总时长最多 600 秒，15 秒续租，最多 3 次尝试；失去租约后丢弃迟到成果并请求取消。不是自动驻留调度器，不保证 Gateway 在取消时已经立即停止。
- 人工确认后重新排队会使用原任务和已确认决策重新规划，不是假称恢复模型内部推理状态。审核通过仅表示人工审核任务成果，并非生产数据或 SQL 正确性证明。

## 验收

在已有开发目录停止服务，确认无未提交冲突并备份实际应用数据库，执行：

~~~powershell
git fetch origin
git switch feature/p1.3-business-rule-governance
git pull --ff-only
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_business_tasks.py backend/tests/test_business_task_worker.py backend/tests/test_migration_upgrade.py
.\scripts\dev.ps1
~~~

登录后打开智能工作台 → 业务任务 → 输入合成需求 → 加入队列。另一个终端（本地模型 multi 模式已就绪）：

~~~powershell
.\.venv\Scripts\python.exe -m backend.app.agent.business_task_worker
~~~

刷新任务，确认待人工审核/待确认口径；查看版本，填写决策。澄清或退回后再次运行 Worker。取消任务后验证旧 Worker 不可发布成果。检查普通会话不受影响。

## 待完成

结构化多阶段计划/阶段级 checkpoint、独立持续调度与启动管理、成果完整性规则与验证 DTO、模型消融和实际模型多步任务、工具级动态身份、跨进程故障和并发实测、综合交付保留集、真正的端到端评估及 P3 Gate。当前仅应用级隔离，不宣称完整多租户或 OS 沙箱能力。
