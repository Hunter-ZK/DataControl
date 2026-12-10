# DataControl infrastructure and SQL test increment

Baseline 92d8ed9; this increment implements local code and acceptance candidates, not S6 sign-off.

## Fixed boundaries
- Existing application/metadata SQLite remains; no business DB connections. Only artificial fixtures in independent DuckDB test environments.
- Production/staging startup remains denied. Never expose a developer profile for organizational use.
- The SQL test CLI distinguishes execution success from explicit expected-result assertions. Expected results are independently supplied; passing is limited to the tested fixtures and compatible dialect, not production correctness.

## Changes and acceptance
- Argon2id via argon2-cffi; verify old scrypt hashes and CAS-upgrade at login. Casbin permission decisions default deny; ADMIN/DEVELOPER behavior preserved. Resource owner checks remain mandatory. Configurable roles and independent review policy still require product confirmation.
- SQL test-case schema, bounded rows/tables/columns and payload, identifier/type allowlists, parameterized fixture insertion, bounded subprocess and exact column/row assertions. Local runner remains unexposed; Docker candidate with independent CI smoke and negative tests. No real data, no DDL from user, no automatic fixture inference.
- Nginx example provides TLS, request limits and blocks internal routes. Not enabled: formal domain, trusted proxy and cookie/CSRF policy remain S1/S6 gates. Verify CSP against the built Vue UI, rather than shipping an untested policy.
- k6 metadata baseline: run only against a controlled synthetic environment. Set DC_BASE_URL, DC_TEST_TOKENS (comma-separated independent user sessions), DC_VUS=10/50/100 and DC_DURATION. This is not Agent or SQL load acceptance.
- SQLite task admission now serializes quota checks with writes; defaults are 10 nonterminal tasks per user and 100 globally (initial engineering limits, not measured capacity). Idempotent replays remain allowed and terminal tasks free slots. Non-SQLite admission is denied pending a verified replacement. Concurrent submission regression test added.
- Existing business-task Worker retains domain state, idempotency key, lease/fence/checkpoints. Celery/Redis migration is not approved until a spike proves Python 3.14, offline dependencies, durable dispatch/outbox, duplicate delivery, cancellation and preserved domain state. No new broker or task execution interface was installed here.
- Existing security-evidence CI is retained. uv lock, SBOM, artifact signing/checksum, offline build and scans still need independent acceptance; no invented lockfile or audit result.
- See docs/08-security.md and S0-system-architecture.md for remaining S1–S6 requirements.

## References
- https://casbin.apache.org/docs/python-rbac-tutorial/
- https://argon2-cffi.readthedocs.io/
- https://duckdb.org/security
- https://docs.getdbt.com/docs/build/unit-tests
- https://docs.celeryq.dev/
- https://grafana.com/docs/k6/


## 2026-12-10 最新实现补充

- SQL 测试用例已支持参数化合成 Fixture、表/字段/类型白名单、独立 expected-result 断言及执行成功/结果正确性分离；测试 CLI 仍不暴露为普通 Agent 任意工具。
- `synthetic_sandbox.py` 使用受限子进程、超时、内存/线程/临时空间和结果规模限制；仅人工合成数据。该实现不是针对敌对多租户的完整 OS/容器安全边界。
- [SQL 测试隔离 workflow 48447570412](https://github.com/Hunter-ZK/DataControl/actions/runs/48447570412) 当前代码基线 1/1 job 通过。
- SQLite 任务准入已在事务中串行化额度检查；默认每用户 10 个非终态任务、全局 100 个，并发回归覆盖竞争场景。此限额不是经压测得出的容量承诺；非 SQLite 的准入路径仍需经过验证。
- Worker 的租约/fencing/checkpoint 继续使用业务任务状态，不依赖 Celery/Redis。是否迁移成熟队列，须先证明 Python 3.14、离线依赖、可靠投递、重复消息、取消和状态恢复均满足要求。
- k6 目前是元数据 HTTP 负载测试基线，不是 Agent/模型/SQL Worker 的容量验收；未有真实 50–200 用户容量结论。


## 2026-12-10 Fixture 测试增强

输入类型与列声明严格匹配，避免 DuckDB 的隐式转换掩盖样本错误；非有限浮点拒绝。结果比较区分列名、行多重集及显式顺序，报告缺失/多余行的计数与最多10个样本，保留精确类型比较；使用同一人工预期结果反驳错误 INNER JOIN 和非严格正增长。仍仅 offline CLI / 合成测试；不接入普通 Agent/MCP，不支持真实业务数据或生产执行。正式容器逃逸、方言等价及工作台仍待验收。

## Follow-up increment

Standard Portal `/workbench/sql-test` edits and exports local synthetic JSON and imports a CLI result whose SHA-256 matches the exact input bytes. No HTTP SQL execution or server-side library is opened. Use `python -m agent3.evaluation.sql_test_cases --input CASE.json --output REPORT.json` in a separate synthetic execution environment; output must not already exist. Input hash binding is not a signed attestation. See [acceptance](P4-governance-and-delivery-acceptance.md).
