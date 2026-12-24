# 预发布组织字典导入与验收

此命令在已有组织的空资产库里新建表和字段元数据。它只连接 DataControl 应用库，既不探测业务库，也不会建立物理表、执行文件里的 SQL、创建账号或授予人员权限。导入后已有读取权限的人可立即查到新资产。报表口径仍需另行编制、审核和发布。

## 1. 准备和授权

1. 按[预发布手册](../../deploy/linux/portal-staging.md)执行离线部署和数据库迁移，完成初始管理员创建。使用管理端建单位、部门、组织账号和角色绑定，无需初始化演示数据。首次登录先完成改密。
2. 从管理端组织详情取得单位 ID、部门 ID 和执行人数字 ID。执行人必须是该单位的在用组织账号，具有本单位 `org:manage` 或目标部门 `asset:maintain`。平台初始管理员、待改密或已停用账号均不可代替。验收读取另用具有目标部门 `asset:read` 的账号。
3. 在受控 Linux 终端使用与部署相同的应用环境。显式设置 `DATACONTROL_ENV=staging`、`DATACONTROL_SCOPED_PILOT=1` 和应用库 `DATACONTROL_DATABASE_URL`，其余预发布配置遵循手册。用密钥管理渠道提供连接参数。命令行、JSON、工单和日志均不得包含口令或连接串。隔离开发和测试可指定 `development` 或 `test`。生产环境始终拒绝。
4. 先备份应用库。文件放在受控目录，执行账号只读，禁止软链接和硬链接。由业务负责人和安全人员先审阅内容，再通过独立渠道交付核准文件的 SHA-256 摘要。摘要只证明字节一致，不能证明签署人的身份。保留原始签批、操作者和目标环境记录。

## 2. 合成样例

下列样例没有真实表、客户、金额或连接信息。将三个身份字段换成当前演练的组织标识后保存为 UTF-8 文件 `dictionary.json`，再送审。换行、空格或身份字段变动都会改变摘要。

```json
{
  "schemaVersion": 1,
  "tenantId": "10000000-0000-4000-8000-000000000001",
  "departmentId": "20000000-0000-4000-8000-000000000002",
  "actorId": 23,
  "tables": [
    {
      "workspaceCode": "finance",
      "schemaName": "monthly",
      "tableName": "loan_balance",
      "bizName": "地区贷款余额",
      "layerCode": "DWS",
      "columns": [
        {"columnName": "org_region", "cnName": "机构所在地", "dataType": "VARCHAR(12)"},
        {"columnName": "customer_region", "cnName": "客户所在地", "dataType": "VARCHAR(12)"},
        {"columnName": "balance", "cnName": "期末余额", "dataType": "DECIMAL(18,2)"}
      ]
    }
  ]
}
```

| 项目 | 接收规则 |
|---|---|
| 身份 | 单位和部门采用小写 UUID。执行人是正整数。三项与命令行逐项一致 |
| 规模 | 文件最多 1 MiB，每批 1–100 张表，每表 1–500 个字段，总数最多 2,000。字段数组顺序决定显示顺序 |
| 命名 | 工作空间、模式、表和字段分开填写，各段最多 63 字符，用小写英文字母开头，可跟小写字母和数字，各段用单个下划线连接。禁止连续五位以上数字和受限词。层级接受 ODS、DWD、DIM、DWS、ADS、DM |
| 标签 | 中文短标签 2–64 个汉字。不接收备注、示例值、表达式、数据行、统计量、连接配置、SQL、凭据和自由文本 |
| 类型 | BIGINT、INTEGER、SMALLINT、BOOLEAN、DATE、TIMESTAMP、DOUBLE、STRING、CHAR(n)、VARCHAR(n)、DECIMAL(p,s)。长度 1–9999，精度 1–38，小数位 0 至精度值 |
| 冲突 | 同一单位、工作空间、模式、表名是一份物理身份，部门决定可见范围。模式名和表名组合为 `monthly.loan_balance`。同一物理身份不能改挂部门。任何既有冲突、重复字段、未知字段或重复 JSON 键都拒绝整批。不同单位可有同名表 |

校验只覆盖结构、类型、字符与受限词。人名、私密内容或经过伪装的数据仍可能符合短标签和标识符语法。人工复核必须逐项确认这些字段仅描述元数据，不得上传明细或脱敏样本。

## 3. 预检与执行

在项目根目录用 Bash 设置三个标识和文件路径。这里的标识与上方合成示例一致，在目标机替换为经核准的值。

```bash
TENANT_ID=10000000-0000-4000-8000-000000000001
DEPARTMENT_ID=20000000-0000-4000-8000-000000000002
ACTOR_ID=23
FILE=/approved/dictionary.json
ARGS=("$FILE" --tenant-id "$TENANT_ID" --department-id "$DEPARTMENT_ID" --actor-id "$ACTOR_ID")
.venv/bin/python scripts/native_dictionary.py preflight "${ARGS[@]}"
```

预检只读取，检查声明的操作者权限、结构和命名冲突。预期 `status=ready`、`tables=1`、`columns=3`、`created=0`。预检不验证操作者的口令。复核人可以在独立机器上用 `sha256sum dictionary.json` 复算核准文件摘要。执行人比对预检结果与独立签批记录。禁止将预检输出自动传入执行步骤。

```bash
read -r -p "输入独立签批记录中的 SHA-256 摘要 " APPROVED_SHA256
.venv/bin/python scripts/native_dictionary.py apply "${ARGS[@]}" --approved-sha256 "$APPROVED_SHA256"
```

执行时在交互提示中输入该组织账号的口令，程序不接收口令参数或管道输入。应用库登录限流单独计数，失败、拒绝或重放也可能消耗额度。程序在组织写锁内复查凭据、角色和部门，将目录、表、字段、归属、组织及全局审计与知识版本更新放入同一事务。失败整批回滚。输出只含结果、计数和文件摘要。成功退出码为 0，拒绝为 2。

## 4. 验收清单

- [ ] 首次执行返回 `status=created`、`created=1`。用有权账号搜索 `org_region`，找到 `monthly.loan_balance`，三个字段顺序、中文名与类型均正确。该表可在管理端绑定报表表项。
- [ ] 另一单位或未授权部门搜索不到，复制详情链接也不能查看。导入不会增加任何角色绑定。
- [ ] 审计员核对每张表各有 `DICTIONARY_DATASET_CREATE`，每批有 `DICTIONARY_IMPORT`，两套审计均有对应记录。批次目标为文件摘要。知识版本相对执行前递增，具体步数取决于数据库触发器。
- [ ] 同一原件、操作者和摘要重新执行返回 `status=unchanged`、`created=0`，表和字段 ID 保持不变，知识版本和导入审计不再增加。
- [ ] 在隔离测试副本中变更文件后沿用原摘要，预期 `digest_mismatch`。添加 `rows`、`sql` 或 `password` 等额外键再预检，预期 `invalid_dictionary`。不同文件复用已占用的名称，预期 `namespace_or_audit_conflict`。权限撤销后连重放也应被拒绝。
- [ ] 发现错误时先隔离入口并保全版本和审计。脚本没有覆盖、合并、删除或反向导入开关。按预发布手册核准恢复方案，保全后续写入后再处理。

自动化演练可运行 `.venv/bin/python -m pytest -q backend/tests/test_native_dictionary.py`。SQLite 覆盖本地逻辑，按预发布手册设置隔离 PostgreSQL 测试库后由 `scripts/check_postgres.py` 执行跨库回归。自动化用例不能替代现场账号签收。
