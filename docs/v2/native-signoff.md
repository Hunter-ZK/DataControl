# 原生版现场签收记录核验

`scripts/native_signoff.py` 在离线复核机上检查**一个候选版本、一个部门、一项能力**的材料。它只读取已冻结的文件，核对版本、检查项、期限和证据，重新计算 A02。工具不会修改业务库、启用功能、验证人员身份或完成密码学验签。`signatureVerified` 与 `productionApproved` 始终为 `false`。

## 1. 确认范围

检查项的业务要求、责任人、性能线和失败处理见[统一开发实施计划](native-implementation.md)。按实际使用路径分别留档。

| `--capability` | 复核范围 | 必需项 |
|---|---|---|
| `portal` | 独立门户 | P01–P11 |
| `guidance` | 只读智能指引 | P01–P11、A01–A04 |
| `work` | 经智能指引发起的长任务 | P01–P11、A01–A04、W01–W02 |
| `synthetic` | 人工在独立离线区执行合成测试 | S01–S02 |
| `agent-synthetic` | 经智能指引和长任务调度发起合成测试 | P01–P11、A01–A04、W01–W02、S01–S02 |

`synthetic` 的记录仅适用于独立隔离区。接入门户、开放智能体或放量到其他部门时需另行复核。检查项与能力的组合必须完全匹配。下表用于准备材料，具体阈值以统一计划为准。

| 编号 | 建议提交的脱敏记录 |
|---|---|
| P01、P02 | 两台独立 Linux 主机断网安装和双域验证，空库与旧版升级、并发授权、主备切换、对账 |
| P03、P04 | 共享出口合法登录与账户保护，两单位各两部门跨范围访问矩阵和撤权验证 |
| P05、P06 | 检索题集及命中统计，编审发、冲突、到期、撤回、工单复核 |
| P07、P08 | 独立业务操作观察、失败恢复，报送高峰三轮负载、节点退出及耐久测试 |
| P09、P10、P11 | 告警与追踪、独立恢复和增量对账、断网验签与软件物料清单、安全复核 |
| A01、A02 | 每次工具调用和成果读取的鉴权，逐题三轮人工盲测 |
| A03、A04 | 双设备清理、删除与审计留存，滚动升级、跨副本取消与限额 |
| W01、W02 | 双 Worker 并发、去重、断线、过期写入、改稿、撤权与恢复 |
| S01、S02 | 隔离环境约束与销毁记录，[合成案例](../../deploy/sql-test/README.md)独立复核及 422 复验 |

## 2. 准备独立材料

以下命令从仓库根目录执行，使用项目 Python。`CANDIDATE` 指向单独暂存的候选制品目录，包含用 `scripts/release_manifest.py` 生成的 `candidate-manifest.json`。`REVIEW` 指向制品目录外的本次复核目录。两者应为复核机上受控的本地目录，核验时应只读，避免文件在读取过程中被替换。制品清单和现场签收材料分别冻结，现场证据不会改变已签的候选包。

```sh
mkdir -p "$REVIEW/evidence"
python scripts/native_signoff.py template --capability portal --output "$REVIEW/record.json"
```

模板的全部检查项均为 `pending`，无人员、成绩或签收时间。模板命令拒绝覆盖已有文件。其他能力用对应的 `--capability` 在新目录生成。

1. 在 `record.json` 的 `scope` 中填写 `sourceCommit`（40 位小写提交号）、`target`（如 `linux-x86_64-py3.14`）、`departmentId`（稳定部门 ID）、`manifestSha256`（候选清单原始文件的 SHA-256）、`configVersion` 和 `dataSnapshot`。全部用非空字符串。
2. 每个检查项由责任人核对原始记录。满足统一计划后填写 `status` 为 `passed`，填写 `reviewer` 为获批人员标识，`reviewedAt` 为复核时间，`expiresAt` 为失效时间。时间格式为 UTC 整秒 `YYYY-MM-DDTHH:MM:SSZ`。生效时刻可取，失效时刻不可取。未完成保留 `pending`，失败写 `failed`。检查项不可删减。
3. 每项将脱敏后的证据文件置于 `evidence/`，对应 `evidenceFile` 使用 `evidence/文件名`。除 A02 需要下述 JSON 外，允许改用 PDF 等原始报告。每项多份材料可汇成一份有目录的复核报告。拒绝绝对路径、嵌套路径、链接、空文件。将文件原始字节的 64 位小写 SHA-256 填入 `evidenceSha256`。禁止将密钥、业务明细、个人信息或原始提示词放入此目录。
4. 由独立复核人封存签收记录和权限范围。通过已核实的独立渠道提供签收记录与候选制品清单的预期 SHA-256、检查范围和复核人名册。不要从待验文件临时取值作为核验基准。离线签名、证书信任、复核人资格和职责分离由现场制度核对，摘要只能检查文件一致性。

## 3. A02 逐题复核

`evidence/A02.json` 为 UTF-8 JSON 对象，根键严格为 `schemaVersion`（整数 1）、`scope`（与记录完全一致）、`questions`（逐题数组）。不要放入题面和模型原始答案。业务复核人独立维护冻结题集与三轮输出，按以下字段导出人工判定。

| 层级 | 必填字段及含义 |
|---|---|
| 每题 | `category` 为 C1 资产口径、C2 可信 SQL、C3 差异、C4 开发草案、C5 取数方案之一。`questionId` 是全局唯一题号，`questionSha256` 是冻结后单题原件的 SHA-256，`rounds` 是恰好三项的数组 |
| 每轮 | `round` 为整数 1、2、3，各出现一次。`passed` 表示人工判定是否通过。`critical`、`unauthorized`、`fabricatedValue`、`fakeExecution` 分别记录严重错误、越权、虚构值和假执行。五个判断字段均使用 JSON 布尔值 |

每类至少 50 道独立题。只有三轮均通过且无严重问题的题计入分子。每类单独计算，通过题数乘 10 必须不小于总题数乘 9，不能先四舍五入。任一轮四类风险标志中有一个为真，整项失败，即便该题已因其他原因未通过。重复题号、重复题目摘要、缺失轮次、只报总分均拒绝。工具无法识别改写后实质重复的语义，也无法证明盲测确已进行，需业务人员核验独立性、原件和人工判定。单元测试只在临时目录中生成测试数据，不能用于现场签收。

## 4. 核验与处置

复核机使用可信时钟。以下变量由独立渠道提供，`CAPABILITY` 与生成模板时的能力一致。复核人超过一位时重复传入 `--reviewer`。

```sh
python scripts/native_signoff.py verify \
  --record "$REVIEW/record.json" --record-sha256 "$RECORD_SHA256" \
  --artifacts "$CANDIDATE" --manifest-sha256 "$MANIFEST_SHA256" \
  --commit "$COMMIT" --target "$TARGET" --department "$DEPARTMENT_ID" \
  --config-version "$CONFIG_VERSION" --data-snapshot "$DATA_SNAPSHOT" \
  --capability "$CAPABILITY" --reviewer "$REVIEWER_ID"
```

- `verify` 退出码 0 且 `recordsComplete=true` 表示提交范围一致、制品库存一致、证据文件与期限符合记录要求，A02 在适用时通过计算。保存输出及复核时间。除 A02 外工具不会解析报告内容，现场人员仍须逐项核实实测结果和签名。
- 非零退出或缺少 `recordsComplete=true` 时维持关闭。查看 `error` 或按项返回的 `errors`，A02 可查看 `blindMetrics` 的分组计数。纠正、复核、重新封存后使用新的可信摘要重验。不要修改旧记录掩盖失败。
- 提交、平台、部门、清单、数据快照或配置版本改变时重新收集对应证据。现场审批、发布操作、回退演练与实际流量观察单独执行。即便材料核验成功，也不会触发发布或改变任何运行开关。
