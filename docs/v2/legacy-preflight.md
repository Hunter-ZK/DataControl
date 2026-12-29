# 旧指标和知识规则迁移前核对

在受控环境使用 DataControl 应用库的隔离副本。此工具仅供有权查看全库盘点结果的维护人员使用。它不会修改原库、双写、复制全局规则、给用户授权或改变门户的可见范围。

1. 设置 `DATACONTROL_ENV=test` 和 `DATACONTROL_DATABASE_URL`。推荐使用 SQLite 备份文件的绝对路径，如 `sqlite:////tmp/dc-review.db`。Windows 路径示例为 `sqlite:///C:/review/dc.db`。PostgreSQL 只接受本机 `postgresql+psycopg` 驱动、数据库名以 `dc_test_` 开头的隔离测试库。不要使用业务库或把连接凭据写到命令行。
2. 运行 `python scripts/legacy_preflight.py`。查看知识修订号、全局指标和规则版本总量、在线指标与已发布规则数、未完成对照数量。未归属有效部门的指标、需要确认依赖的指标、无法定位到唯一有效归属表的规则分别统计，可能重叠。
3. 在授权范围内人工核实每项归属和口径，通过原治理流程编制、复核、发布。按盘点时的修订号填写本地对照表，将其保存在仓库外。下面是合成示例。旧指标填写资产 ID，旧规则填写版本行的数字主键，目标均填写确切的已发布版本 ID。
4. 运行 `python scripts/legacy_preflight.py --plan <本地对照表路径>`，按分组和从 1 开始的行号核对原因。输出不含标识、正文、SQL、审批意见、DSN 或凭据。

```json
{
  "knowledgeRevision": 7,
  "period": "2026-01-31",
  "metrics": [
    {"tenantId":"unit","departmentId":"dept","legacyId":"source","versionId":"mv"}
  ],
  "rules": [
    {"tenantId":"unit","departmentId":"dept","legacyId":42,"versionId":"rv"}
  ]
}
```

| 检查结果 | 后续处理 |
| --- | --- |
| `coverage_gap`、`duplicate_pair`、`stale_plan` | 补齐有效项的一对一对照，或重做修订号变更后的盘点 |
| `source_unavailable`、`target_unavailable` | 核对所属单位和部门、在线状态、审批记录，以及指标在统计日的生效版本 |
| `missing_field`、`invalid_ads_binding`、`code_mismatch` | 核对字段、冻结结果坐标及编码，禁止凭名称自动合并 |
| `dependency_review`、`lineage_review` | 另验派生依赖或跨表加工链路，工具不会推定口径等价 |
| `rule_scope_review`、`legacy_approval_review`、`rule_content_review` | 多表或细粒度规则需单独核定适用范围，补齐三人分工证据并人工比对变化 |

退出码 1 表示存在阻断，2 表示环境、库或对照表不可用。退出码 0 仅表示结构核对可交人工审查。规则正文在数据库内比对，指标的单位、公式、时间行为、筛选、表项争议和授权仍需业务复核。所有结果都保持 `migrationAllowed=false`。历史版本和未发布草稿计入排除数，不做迁移或删除。
