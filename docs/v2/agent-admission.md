# Agent 业务任务并发与恢复

本页适用于独立开发或测试环境中的业务任务及调用授权。组织试点继续使用 scoped work 队列。staging 禁用这个 Worker，生产环境保持关闭。所有连接都指向 DataControl 自身的应用库，不连接业务仓库。

## 默认行为和开启条件

| 应用库及模型 | 同时执行的业务任务 | 限制 |
| --- | --- | --- |
| SQLite 文件库 | 1 | 单机使用 |
| PostgreSQL，未显式启用 | 0 | 禁止创建和领取 |
| PostgreSQL，本地模型 | 1 | 本地模型全局共用一个运行名额 |
| PostgreSQL，已启用官方 DeepSeek 的开发实例 | 2 | 每个用户最多一个正在执行的任务 |

待处理和执行中的非终态任务合计上限为每用户 10 个、全库 100 个。相同用户和请求键重放不重复占用额度。模型运行凭证的上限覆盖所有业务任务和会话，合计 4 个。达到运行上限会退回排队并保留尝试次数。上述数字是调度限制，实际吞吐与响应时间需在目标环境另行测量。

1. 给 Portal 和 Worker 配置同一个隔离的 PostgreSQL 应用主库，使用 `postgresql+psycopg`、READ COMMITTED 和相同版本的表结构。按开发流程完成迁移，只装载允许用于测试的合成元数据。包含组织租户的库不接收这类任务。
2. 在这两个进程中显式设置 `DATACONTROL_AGENT_POSTGRES=1`。该开关只控制业务任务准入，不会更改模型选择、凭证或外部访问策略。保持所有进程的模型配置一致。
3. 单个轮询循环用 `python -m backend.app.agent.business_task_worker --serve`。已允许官方模型且有两名额的隔离开发环境可追加 `--concurrency 2`。也可启动两个独立 Worker，各自使用独立的事件日志文件。多个进程不会增加库内的名额上限。
4. 关闭时先停止发起任务，等待或取消进行中的尝试，再停 Worker 并撤去开关。保留原库。任务、版本、已保存检查点不需要迁移。

## 调度和恢复验证

- PostgreSQL 用两组短事务锁分别串行化任务和运行凭证的准入与续租。在取得锁后重新读取数据库时间和剩余额度。模型等待期间不持有事务。数据库主机与 Worker 主机的本地时间差不会改变租约判定。
- 领取时跳过已占名额的用户。过期任务可再次领取，原任务版本不能续租或发布草案。认证失败、用户禁用和知识版本变化沿用现有拒绝策略。
- 普通回归用 `python -m pytest -q backend/tests/test_agent_admission.py backend/tests/test_worker_process_recovery.py backend/tests/test_sqlite_foreign_keys.py`。设置 `DATACONTROL_ENV=test`，并给 `DATACONTROL_TEST_POSTGRES_URL` 配置本机独立、库名以 `dc_test_` 开头的合成库后，运行 `python scripts/check_postgres.py`。脚本仅在自建临时 schema 中建表，结束后移除该 schema。
- 重点核对争抢同一请求键、跨用户名额、超额拒绝、过期重领、旧版本拒写、令牌心跳、组织环境拒绝和双轮询重叠等待。测试不会向真实模型发请求。跨主机故障恢复、真实模型耗时和峰值容量仍需独立验证。

## SQLite 运维

本机可写文件库默认请求 WAL，写锁等待 5 秒，外键持续启用。内存库与只读 URI 不切换日志模式。WAL 允许读事务在写入提交期间继续使用原快照，仍然只有一个写者。应使用本机文件系统并保留同目录的 `-wal`、`-shm` 文件。备份使用 `scripts/backup_knowledge.py` 的在线备份流程，避免直接复制单个数据库文件。

兼容现有非 WAL 库时可设置 `DATACONTROL_SQLITE_WAL=0`，此值仅停止主动切换。已采用 WAL 的库会保留其持久日志模式。
