# 预发布组织字典导入与验收

此命令在组织内登记一批新表和字段元数据，可以同时导入这批表之间已核准的字段映射。它只连接 DataControl 应用库，既不探测业务库，也不会建立物理表、执行文件里的 SQL、创建账号或授予人员权限。导入后已有读取权限的人可立即查到新资产。报表口径仍需另行编制、审核和发布。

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
| 主键 | 字段属性 `isPrimaryKey` 可选。按来源字典填 JSON 布尔值 `true` 或 `false`，联合主键逐列标为 `true`。首次导入省略或填 `null` 表示未登记。系统不根据名字或位置猜测主键，也不更改数仓物理约束 |
| 冲突 | 同一单位、工作空间、模式、表名是一份物理身份，部门决定可见范围。模式名和表名组合为 `monthly.loan_balance`。同一物理身份不能改挂部门。任何既有冲突、重复字段、未知字段或重复 JSON 键都拒绝整批。不同单位可有同名表 |

校验只覆盖结构、类型、字符与受限词。人名、私密内容或经过伪装的数据仍可能符合短标签和标识符语法。人工复核必须逐项确认这些字段仅描述元数据，不得上传明细或脱敏样本。

### 2.1 同批新表的字段映射

以下为可选做法。将第 2 节示例里的 `tables` 替换为下方的 `tables`，并在同一文件顶层加入 `fieldLinks`。保留原来的版本、单位、部门和执行人字段。整份文件重新核准，按第 3 节预检和执行。已导入第 2 节样例时，请在另一隔离环境演练，不能重用既有表名。

```json
{
  "tables": [
    {
      "workspaceCode": "finance", "schemaName": "monthly", "tableName": "loan_balance",
      "bizName": "月末贷款余额", "layerCode": "DWS",
      "columns": [
        {"columnName": "org_region", "cnName": "机构所在地", "dataType": "VARCHAR(12)", "isPrimaryKey": true},
        {"columnName": "balance", "cnName": "期末余额", "dataType": "DECIMAL(18,2)"}
      ]
    },
    {
      "workspaceCode": "finance", "schemaName": "quarterly", "tableName": "loan_balance",
      "bizName": "季末贷款余额", "layerCode": "ADS",
      "columns": [
        {"columnName": "org_region", "cnName": "机构所在地", "dataType": "VARCHAR(12)", "isPrimaryKey": true},
        {"columnName": "closing_balance", "cnName": "季末余额", "dataType": "DECIMAL(18,2)"}
      ]
    }
  ],
  "fieldLinks": [
    {
      "source": {"workspaceCode": "finance", "schemaName": "monthly", "tableName": "loan_balance", "columnName": "balance"},
      "target": {"workspaceCode": "finance", "schemaName": "quarterly", "tableName": "loan_balance", "columnName": "closing_balance"},
      "relationType": "DERIVED"
    }
  ]
}
```

- `source` 为上游字段，`target` 为下游字段，两端都必须通过工作空间、模式、表名、字段名精确命中同批内的不同新表。跨批补录、引用已有表、同表映射和重复有向字段对整批拒绝。不能只填中文名或字段 ID。
- 每批最多 2,000 条映射，整份文件仍受 1 MiB 限制。`relationType` 仅接受直接传递 `DIRECT`（默认）或衍生 `DERIVED`。无须提供加工过程，不接收 SQL、表达式、自由文本、任务名或自定证据等级。多来源计算需要逐一登记来源与目标。
- 此例预检返回 `tables=2`、`columns=4`、`fieldLinks=1`，首次执行 `created=2`。用有权限的账号打开季末表，核对 `monthly.loan_balance.balance` 到 `quarterly.loan_balance.closing_balance` 的唯一映射。两端同名的 `org_region` 仅显示主键标记，未登记映射就没有连线。
- 入库时将核准的字段对绑定到稳定 ID，标为 `CONFIRMED`，只写字段事实。系统使用固定前缀 `native.dictionary.` 加文件摘要识别该批次，不会额外写表级关系。重放核对映射集合、端点、类型和证据；映射缺失或改变时返回 `existing_lineage_changed`，不会自动修复。未提供映射时保留原有回执格式。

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

执行时在交互提示中输入该组织账号的口令，程序不接收口令参数或管道输入。应用库登录限流单独计数，失败、拒绝或重放也可能消耗额度。程序在组织写锁内复查凭据、角色和部门，将目录、表、字段、字段映射、归属、组织及全局审计与知识版本更新放入同一事务。失败整批回滚。输出只含结果、计数和文件摘要。成功退出码为 0，拒绝为 2。

## 4. 验收清单

- [ ] 首次执行返回 `status=created`、`created=1`。用有权账号搜索 `org_region`，找到 `monthly.loan_balance`，三个字段顺序、中文名与类型均正确。该表可在管理端绑定报表表项。
- [ ] 另一单位或未授权部门搜索不到，复制详情链接也不能查看。导入不会增加任何角色绑定。
- [ ] 审计员核对每张表各有 `DICTIONARY_DATASET_CREATE`，每批有 `DICTIONARY_IMPORT`，两套审计均有对应记录。批次目标为文件摘要。知识版本相对执行前递增，具体步数取决于数据库触发器。
- [ ] 同一原件、操作者和摘要重新执行返回 `status=unchanged`、`created=0`，表和字段 ID 保持不变，知识版本和导入审计不再增加。
- [ ] 在隔离测试副本中变更文件后沿用原摘要，预期 `digest_mismatch`。添加 `rows`、`sql` 或 `password` 等额外键再预检，预期 `invalid_dictionary`。不同文件复用已占用的名称，预期 `namespace_or_audit_conflict`。权限撤销后连重放也应被拒绝。
- [ ] 发现错误时先隔离入口并保全版本和审计。脚本没有覆盖、合并、删除或反向导入开关。按预发布手册核准恢复方案，保全后续写入后再处理。

自动化演练可运行 `.venv/bin/python -m pytest -q backend/tests/test_native_dictionary.py`。SQLite 覆盖本地逻辑，按预发布手册设置隔离 PostgreSQL 测试库后由 `scripts/check_postgres.py` 执行跨库回归。自动化用例不能替代现场账号签收。

## 5. 第二批起的变更与回退（F05）

首批仍按前四节执行。后续使用 `scripts/native_dictionary_changes.py`，仅操作同一部门 `dict_<部门 ID>` 下已认领的元数据。工具不接业务库，不执行取数，不替代报表、制度或规则审批。保留原始字典及独立签批单。

**权限与资料。** 每个动作都通过终端验证登录口令。执行人需要目标部门的资产读取和维护权限，或资产读取和本单位管理权限。另一位批准人同时具备本单位管理及目标部门资产读取权限。两人必须在用、已改密、属于同一单位。预演含授权表和字段名，必须在受控目录处理。审批摘要不能替代签名或现场授权。

1. 准备 UTF-8 文件 `request.json`。三个身份字段沿用第一批，另填本次新 UUID 和批准人数字 ID。示例中的人员及单位仅作演练。
2. 用 snapshot 导出当前状态。输入空表数组时读取整个部门的核准字典，上限 100 张表、2,000 个字段。超过时，按业务拆分，每批仅放要处理的完整表定义和已有 ID。不要将空数组提交到变更阶段。
3. 在导出副本上编辑，保留原件。未列出的表不发生变化。改名延用原 datasetId 或 fieldId，新增表和新增字段省略各自的 ID。已有表必须完整列出旧字段，不能借省略删除或偷换 ID。停用表只将 status 改成 OFFLINE。物理替换时把旧表停用，再新增一个物理名不同的表，填 replaces 指向本批旧表 ID，不能沿用旧字段 ID。
4. 调整口径时标注 `definitionReview: true` 观察影响，该行阻断整批，须转入编审发流程。程序列出报表、版本、关联字段、条款摘要、规则及待复核等任务的核验标识。遇到任何受影响的报表版本、规则、在途或已完成任务、已知血缘、指标、SQL 关联，受影响资产停止变更。保留历史查询路径，不自动迁移依赖。需要重新评估时交给口径维护人核定，存在依赖时继续拒绝。工具未覆盖外部副本或未登记下游。
5. 核对分类 `create/change/retire/conflict/unchanged`、原值和新值、归属、批准人和影响对象。审批人独立核对文件及预演，用 planSha256 批准。执行人从已批准记录获取同一摘要后再执行。不得用脚本直接串联输出和批准。

```json
{
  "schemaVersion": 2,
  "tenantId": "10000000-0000-4000-8000-000000000001",
  "departmentId": "20000000-0000-4000-8000-000000000002",
  "actorId": 23,
  "approverId": 24,
  "changeId": "30000000-0000-4000-8000-000000000003",
  "tables": []
}
```

以下命令沿用前文环境和单位、部门变量，各登录人应在自己的受控终端分别操作。先确认输出路径不存在，保护原件、日志及变更单。

```bash
umask 077
set -C
CHANGE=(.venv/bin/python scripts/native_dictionary_changes.py)
SCOPE=(--tenant-id "$TENANT_ID" --department-id "$DEPARTMENT_ID")
"${CHANGE[@]}" snapshot request.json "${SCOPE[@]}" --actor-id 23 > revision.json
# 编辑上述副本，完成预演，独立核对输出
"${CHANGE[@]}" preview revision.json "${SCOPE[@]}" --actor-id 23
# 批准人和执行人各自从复核记录输入摘要
read -r -p "核准的计划摘要 " PLAN
"${CHANGE[@]}" approve revision.json "${SCOPE[@]}" --actor-id 24 --plan-sha256 "$PLAN"
"${CHANGE[@]}" apply revision.json "${SCOPE[@]}" --actor-id 23 --plan-sha256 "$PLAN"
"${CHANGE[@]}" reconcile revision.json "${SCOPE[@]}" --actor-id 23
```

批准有效期为 24 小时。计划绑定原文件字节、原值、变更后快照、身份及已识别的依赖。摘要不一致、越权、冲突或过期时停下，核对后以新 UUID 重新预演。被阻断的预演和拒绝均退出 2。事务中断时表、字段、归属、变更记录、执行审计及知识版本一起回滚，独立审批和登录计数保留。同批重放核对结果后返回 unchanged，若后续已变动则拒绝。对账检查逐表快照与对应变更日志摘要，回执含应用时的前后表数、在线数和字段数。

**反向修订。** 先停变更、确认备份、保全现场和后续增量。用同一原件在 preview、approve、apply 和 reconcile 四个命令末尾都加 `--reverse`，重新独立核对并批准新的计划摘要。新增表留档停用，既有表恢复原名、状态与字段，只有本批追加且无依赖的字段可随该批撤回，其变更快照留存。发现同表后续改动、日志不符或新依赖则停止，不能覆盖增量。核对组织与全局审计中的 DICT_PLAN_APPROVE、DICT_PLAN_APPLY，并按回执核对 DICT_CHANGE 或 DICT_REVERSE。恢复后由原有读取权限人员检查可见范围、字段 ID、旧期依据和新版本发布状态。

### 5.1 本部门的字段定义、单位和引用编号

首次导入沿用第 2 节格式。第二批起，在 `schemaVersion: 2` 的变更单中，从已授权部门的 `snapshot` 取得完整表和字段列表。保留 ID，在对应字段上补充下列可选项。登记范围仅限当前表，登记标准或码表编号不授予全局资产及码值的读取权限。编号须由资料维护人核对来源，程序不访问全局码表、不拉取外部定义。

| 列属性 | 用途和输入约束 |
|---|---|
| `isPrimaryKey` | 沿用首次导入的主键标记，修订时省略则保留旧值，明确填 `null` 可撤销登记 |
| `bizDefinition` | 2–500 字的单行中文业务定义，可包含字母、数字和常用标点。只写字段含义，不写人员、真实数据、表达式或凭据 |
| `unit` | 1–32 个汉字、英文字母或百分号、千分号等计量符号。组合单位可有一个斜杠，例如“元/户” |
| `standardNo` | 标准编号，英文字母起始，最多 64 个字符。字母、数字段之间可用单个点、短横线或下划线分隔 |
| `codeTableNo` | 码表编号，格式同标准编号。变更单不接收码值、示例或数据行 |

以上四个文本属性沿用受限词及连续五位以上数字的拒收规则。不得有首尾空格或换行。自动校验不替代人工内容审查。以下仅展示一张新表中的两个字段片段。修订既有表时必须保留原件的 `fieldId` 和全部既有字段。

```json
[
  {
    "columnName": "org_region",
    "cnName": "机构所在地",
    "dataType": "VARCHAR(12)",
    "bizDefinition": "按机构所在地登记的地区编号。",
    "standardNo": "STD-REGION",
    "codeTableNo": "REF-AREA"
  },
  {
    "columnName": "balance",
    "cnName": "期末余额",
    "dataType": "DECIMAL(18,2)",
    "bizDefinition": "统计期末在账余额，单位为万元。",
    "unit": "万元"
  }
]
```

- **省略与清空。** 省略可选属性会按既有 `fieldId` 沿用旧值，即使字段改名或换序也不会串列。新字段省略时不登记。明确写入 JSON 的 `null` 才会清空对应值，禁止用空字符串替代。导出快照省略空值，以保持原有无扩展属性的变更回执可重放。
- **授权与签批。** 在 `preview` 中逐列复核 `before`、`after`、稳定 ID 和受影响对象。只改单位或编号也需独立批准，已有报送版本、规则、任务或其他已知依赖时继续阻断。统计口径变更通过编审发流程处理。变更单或既有定义发生变化，原摘要禁止继续使用。
- **应用与回退。** 按第 5 节执行 `approve`、`apply`、`reconcile`。新取快照后核对定义、单位、标准和码表编号，并以授权账号查看表详情。遇到错误用原件独立核准 `--reverse`，逐列核对恢复值。若之后又发生变更，先调查差异并保全增量。快照与变更记录包含定义，按部门资料权限保管。

### 5.2 核验字段血缘

进入表详情的血缘视图，核对当前表的全部字段和上下游节点的主键。修订主键标记只影响展示。字段连线要求已有 `rel_column_lineage` 事实，并校验两端字段归属及表的在线状态、单位和部门授权。首次导入可按第 2.1 节显式登记映射。只有表关系、字段恰好同名或一端不可读时，不补画字段连线。只有字段关系时，页面可出现标明来源的表对。

接口 `GET /api/v1/scoped/datasets/{asset_id}/lineage?includeFields=true` 按直接关系分页，当前表即使没有关系也保留全部字段。每页最多 100 条表关系，`nextOffset` 指向下一页。字段映射只返回当页关系，最多 2,000 条，超出时 `fieldLinksTruncated` 为真。此时不可把可见映射当作完整影响范围。未携带该参数时保留原表级响应。
