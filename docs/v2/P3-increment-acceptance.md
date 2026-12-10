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

## 当前剩余工作（2026-12-10）

阶段级 checkpoint、三阶段数据提取计划、版本化成果包、Portal 签发的 run-grant、Gateway 身份激活/续租、MCP 请求级身份上下文及 SQLite 任务准入锁已实现。当前仍需完成：真实模型多步任务与独立保留集评估；组织试点账户的 Agent/MCP runtime grants（组织模式目前仍阻断 Agent/MCP）；多进程/多 Worker 故障与容量实测；组织范围任务/成果授权；标准化 Trace/Span/Metrics；OS/容器级隔离。当前仅证明应用级任务状态与受限执行，不宣称完整多租户生产能力或 OS 安全沙箱。

## 第二轮：数据提取专项与阶段恢复（0013）

更新后运行现有启动脚本（会迁移应用数据库），在另一个终端启动连续 Worker：

~~~powershell
.\.venv\Scripts\python.exe -m backend.app.agent.business_task_worker --serve
~~~

关闭该终端或 Ctrl+C 停止 Worker；待领取任务仍保留。模型未就绪时不领取任务。不再要求逐次手动启动 Worker，但独立 Worker 服务需显式启动；不修改既有启动器和进程管理。

工作台选择「数据提取专项」，输入人工合成需求。阶段依次为需求与资产定位、统计方案与字段映射、SQL与勾稽验证。阶段内使用原 dsh multi profile，Portal 只做阶段边界调度。前两阶段须有已组装的资产上下文证据且不生成独立 SQL；最后阶段须有绑定静态验证的 query SQL。检查点事务性写入，执行故障重试时只执行缺失阶段。用户澄清或退回修订会新建计划修订，旧阶段保留不自动复用。未验证草案可以查看但不可审核完成。

专项回归：

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_business_tasks.py backend/tests/test_business_task_worker.py backend/tests/test_business_task_api.py backend/tests/test_task_plan.py backend/tests/test_extraction_worker.py backend/tests/test_migration_upgrade.py
~~~

合成 Gateway 仅证明编排、状态、持久化和审核约束，不证明实际 LLM 输出质量。阶段方案、字段映射和勾稽文本为模型草案；业务正确性需人工核验。当前为固定版本的顺序计划，不宣称任意 DAG 或自研 Agent Loop。


## 2026-12-10 状态修订

早期“工具级动态身份待完成”已部分推进：Portal 签发 run-grant，Gateway 激活/续租并在结束时复核，MCP 通过请求级身份上下文执行最小权限工具调用；同时加入服务认证、输出限制、SQLite 准入锁和任务配额。组织试点模式仍阻断 Agent/MCP，OS 级隔离、跨进程压力和真实模型综合任务仍未验收。请以[当前项目进度](04-current-progress.md)为最新状态。


## 2026-12-10 P3.6 工程增量

- Worker 以 `--event-log` 可选写入本地 JSONL；以 taskId + fenceVersion 关联独立尝试，stage + runId 关联阶段执行。日志只记录服务器生成的 ID、时间、状态和耗时。
- `scripts/summarize_worker_events.py` 汇总匹配的尝试与阶段 p50/p95、失败/容量等待、未闭合及重复事件，不输出任务 ID，不代表容量 SLA 或完整 OpenTelemetry。
- 新增独立进程竞争领取、进程退出后模拟租约过期、旧 Worker 结果拒绝、超时关闭 stream、请求 Gateway cancel 的回归。合成测试不证明真实模型进程已停止。
- 当前仍需新提交完整 CI、本机真实模型、正式多 Worker 并发与故障注入、跨服务追踪、组织运行授权和生产隔离验收。见[P3.6 核验](P3.6-engineering-acceptance.md)。
