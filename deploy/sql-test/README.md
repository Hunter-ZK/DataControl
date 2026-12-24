# Synthetic SQL test isolation candidate

Build on a trusted development/build machine, not in the air-gapped environment:
```sh
docker build -f deploy/sql-test/Dockerfile -t datacontrol-sql-test:dev .
docker run --rm -i --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m --cap-drop ALL --security-opt no-new-privileges --memory 256m --cpus 1 --pids-limit 32 datacontrol-sql-test:dev < deploy/sql-test/example.json
```

Exit 0 means fixture assertion passed; 1 means execution/rejection/assertion failure; 2 means invalid test case.
The image has no application credentials, no host volume or Docker socket, no network, no production database, and runs as a non-root user. Only synthetic fixtures are permitted. The container settings are a candidate, not a certified hostile multi-tenant boundary. Do not expose this as a public API or give Portal/Agent access to a Docker socket. Final deployment requires target-host isolation, resource exhaustion, concurrency, cleanup and independent review. Production startup remains blocked.

The example Dockerfile resolves dependencies at build time; it is not an approved locked offline release. Build the final image from vetted locked dependencies and a digest-pinned base; transfer verified artifacts only.

## 报送场景验收

仅使用版本库中的合成数字和匿名字符。每个 JSON 文件单独送入上述容器的标准输入。不要从生产查询、上传记录或脱敏明细生成输入。

| 文件 | 验收重点 | 预期 |
|---|---|---|
| `cases/institution_first.json` | 客户 A 在 X、Y 两家机构分别持有 6、8。先在机构内按客户汇总并筛选 ≥10，再去重 | 0 人 |
| `cases/customer_first.json` | 同一输入先按客户跨机构合并，再筛选 ≥10 | 1 人 |
| `cases/threshold_boundary.json` | 6+4 刚好等于门槛，9 低于，11 高于，全空组不满足 | A 为 10，C 为 11 |
| `cases/duplicates_and_nulls.json` | 该例保留重复行。COUNT(*) 含空值，COUNT(amount) 不含空值 | A 共 3 行、有效 2 行、合计 10。B 合计为 NULL，C 为 0 |
| `cases/fixed_precision.json` | 定点金额以字符串输入，在 SQL 中转换为 DECIMAL(20,2)，对照输出保留两位小数 | A 为 10.00，C 为 9007199254740992.01。9.99 被排除 |

在开发环境使用已安装的项目 Python 运行以下回归。首条命令仅验证合成计算和预期判定。第二条使用内存中的测试元数据复现 HTTP 422 并校验更正后的来源。第三条验证浏览器中文错误提示。

```sh
python -m pytest -q agent/tests/test_sql_acceptance_cases.py agent/tests/test_sql_test_cases.py agent/tests/test_synthetic_sandbox.py
python -m pytest -q backend/tests/test_sql_examples.py
(cd web && npm run test -- src/api/sqlExampleError.test.ts)
```

SQL 案例管理的 422 诊断覆盖案例编码格式、适用问题过短、方言无效、缺失指标和不完整表名。合成目录中的表名为 `demo.loan`。仅写 `loan` 会触发 422，更正为完整表名后预检返回 200 且 `executionPerformed=false`。现场原请求与表目录未随案例提供，仍需由验收人使用已批准的合成输入核对原触发条件。隔离执行器只读取本地合成表名，与来源登记预检分开验证。

在 Actions 的 `sql-test-isolation` 中确认逐项输出 `completed passed`。反例须分别输出 `rejected not_run`、`completed failed`、`invalid_test_case not_run`，并验证每次容器已清理。正式验收仍须在目标宿主复验资源隔离，并由业务复核人独立确认并签署每例的预期口径、数据和结果。
