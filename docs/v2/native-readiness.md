# 单部门门户的离线核验（R02–R04）

适用对象为负责原生门户的现场平台、安全、业务和独立复核人员。桌面验收包仍用原来的启动文件。此处的工具只读取材料，不连接数据库，不请求服务，不执行安装，不修改任何放行开关。生产启动保护继续生效。没有主管批准或真实现场数据时保留待审状态。

## 1. 从同一候选收集证据

由独立复核机运行可信版本的脚本。将运行包、新还原的安装目录与验收材料分开放置。安装目录使用 R01 的 `native_offline_layout.py install` 产物，在创建虚拟环境前核验，精确到目标平台、Python 补丁版本、依赖锁、清单与文件。验证时目录保持只读。切勿执行待验包提供的核验程序。

```sh
python scripts/native_readiness.py template "$REVIEW"
```

命令只创建全新的目录，含 3 个记录模板和 11 个分项模板。全为空白或待审，不会生成批准、测试结果或签名。所有时间按 UTC 整秒记录，格式为 `YYYY-MM-DDTHH:MM:SSZ`。摘要按原始文件计算 SHA-256，使用 64 位小写十六进制。不要提供明细、账号口令、密钥、连接串或真实提示词。

1. 在各模板中填写完全相同的 `scope`。沿用[现场签收记录](native-signoff.md)的提交号、Linux 平台、部门 ID、清单摘要、配置版本、数据快照。单位、部门、操作身份必须与独立渠道取得的值完全一致。
2. 平台人员导出脱敏运行配置摘要 `runtime.json`。按下一节填入现场观察结果，禁止以目标值代替实际值。独立保存原始配置及其指纹。此文件的摘要写入各分项和批准记录。
3. 各分项在 `evidence/P01.json` 至 `evidence/P11.json` 登记实际执行人、完成时间、脱敏原件与摘要、结构化观察结果。原件置于同一 `evidence` 目录下并填写 `rawFile` 和 `rawSha256`，每项原件独立。验收人必须独立于执行人。用各分项 JSON 的摘要填写 `record.json`，保留原签收脚本要求的检查范围、人员和时效。
4. 最后由平台、安全与业务三方独立复核并封存 `approval.json`。签批人、部署身份、审核名册分离。填写两份材料摘要 `runtimeSha256`、`recordSha256`，记录签批时间、失效时间及独立批准凭据 `receiptFile`、`receiptSha256`。仅对已经获准开展单部门门户复核的候选使用 `approve-one-department-portal-review`。完成测试后才能复核，复核后才能签批。

## 2. 核对运行条件与停用（R02）

| 配置项 | 核对要求 |
|---|---|
| 组织与身份 | `operator`、`tenantId` 与批准记录及外部核定值一致。仅允许 `departmentIds` 中的一个已核定部门。至少两台独立 Linux 主机记录在 `hostIds`。 |
| 访问边界 | 用户端与管理端分别使用规范的 HTTPS 域名，不含端口、路径或参数。管理网以规范的私有 CIDR 登记。独立会话、管理强认证、关闭注册均为真。 |
| 数据与凭据 | `database=postgresql-application`，`schema=20261225_0030`，`databaseTLS=verify-full`，`credentials=managed`，`metadataOnly=true`，`testCredentials=false`，`demoAccounts=0`。 |
| 入口 | `surfaces` 依序仅含 `portal`、`admin`。Agent、Worker、SQL、外连和停止标记均为假。停止标记为真时拒绝核验通过。 |

运行摘要只描述被检查的拟部署配置。脚本不能读取实际网段策略、凭据来源、运行身份、数据库现状或证书信任。平台与安全人员另行核实，保留独立原件。人员、授权、配置、制品或证据变更后重新申请。发现撤权失效、错版、跨部门可见或无审核发布，现场先停流，保存变更与审计记录，再查证和回退。

## 3. 分项数据与硬性判定（R03、R04）

模板已列每组键名。布尔检查必须逐项有原件支持，不能用数字 1 代替。以下为嵌套内容和计算约定。

- P01–P04 覆盖双机离线安装、空库与 0023 升级、并发变更、双域、共享出口登录与撤权。60 秒至少 50 次、300 秒至少 200 次合法登录，误限为零。`units` 是单位 ID 到部门 ID 数组的映射，至少两个单位，每个至少两个部门，须含目标部门。所有入口越权读取为零。
- P05 至少 100 张允许表和 20 张受限表。每条 `questions` 记录包含唯一的 `questionSha256`、类型 `kind`、目标 ID 数组 `expected`、按顺序返回的 ID 数组 `returned`。至少 200 题，完整规范名 `canonical` 须首位全对。它与其他单目标 `single` 合计前五命中率至少 95%。多目标 `multi` 以各题找回目标数之和除以目标总数，至少 95%。
- P06 要求编审发分离、并发、未来版本、撤回、旧期反馈、受控交接和跨页日期一致均有证据。
- P07 的 `sessions` 每行填写匿名编号 `participant`、部门 `department`、顺序 `order`（`old-first` 或 `new-first`）、等难异题编号 `oldTask` 与 `newTask`、`equivalent`、两次用时 `oldSeconds` 和 `newSeconds`，并独立记录 `independent`、`region`、`period`、`source`。至少 10 人、两部门并含目标部门，两种顺序均须出现。120 秒内独立完成并答对三项的占比至少 90%，两组中位用时比较要求缩短至少 30%。
- P09–P11 包括告警到人、脱敏追踪、停止接流、恢复、离线验签、安全、回退与许可证。P10 的 `sourceHost` 和 `targetHost` 必须不同，且独立集群。两份表名到内容摘要的映射必须完全一致，覆盖 0030 版本的 62 张表。备份后批准与撤权的匿名事件 ID 数组均不可为空，逐项核对追补集合，旧会话下一次读取必须拒绝。恢复时间不超过 1800 秒，丢失窗口不超过 300 秒，治理记录差异为零。月可用性另行观察。

### P08 报送高峰实测

发压机 `loadHost` 与 `serviceHosts` 分开。每次记录端到端耗时，保留脱敏原始样本、排队、资源与网络记录。默认 `approval.workload` 为 `mixed`，每个场景须提供关闭任务的 `control` 与同档 `mixed`。隔离测试长任务与慢模型场景不开放正式入口。单门户如获明确豁免才可改用 `portal-only-exception`，另交独立凭据 `exceptionFile` 和 `exceptionSha256`。豁免仅省去慢模型组及叠加任务，混合结果填 null，仍测其余四档。短测和同机测试不能代替以下记录。

| scenario | 轮次 | 每秒动作数 | 每轮持续秒数 |
|---|---:|---:|---:|
| steady、slowModel、nodeExit | 各 1–3 | 20 | 1800 |
| burst | 1–3 | 40 | 300 |
| endurance | 1 | 20 | 28800 |

- `runs` 每行提供 `scenario, round, sessions, warmupSeconds, seconds, rate, control, mixed, nodeExited, recoverySeconds`。至少 200 个预建会话，预热至少 600 秒。仅节点退出场景将 `nodeExited` 标为真。突发后 300 秒内恢复，其余场景的恢复值填 null。
- `control` 与 `mixed` 分别填唯一 `runId`、`planned, sent, missed, errors, wrongEmpty, queueMs, responses, pageP95Ms, approvalMs, publicationMs, tasks, taskP95Ms`。计划和实际发出数等于速率乘持续时间，漏发、错误和错误空结果均为零。页面、审批、可搜分别不超过 2500、2000、60000 毫秒。叠加任务为每分钟 1 个，突发另加 3 个。`taskP95Ms` 有任务时按 `ack, firstAnswer, claim` 分别不超过 1000、8000、30000 毫秒，无任务时填空对象。
- `responses` 按 `field, reports, table, definition, me` 分别记录 `count, p95Ms, p99Ms`，占比为 30%、20%、20%、20%、10%。各接口 P95 不超过 1000 毫秒，P99 不超过 2000 毫秒。逐轮逐接口比较叠加任务后 P95 增幅，超过 10% 拒绝。脚本复算动作数和阈值，不替代从原始样本复算分位数的独立复核。

## 4. 独立执行

从已验证的独立渠道取得批准记录的预期摘要、部署身份、单位和部门。严禁在待验目录中现算摘要再把它当作可信基准。

```sh
python scripts/native_readiness.py verify \
  --approval "$REVIEW/approval.json" --approval-sha256 "$APPROVAL_SHA256" \
  --operator "$OPERATOR_ID" --tenant "$TENANT_ID" --department "$DEPARTMENT_ID" \
  --runtime "$REVIEW/runtime.json" --record "$REVIEW/record.json" \
  --artifacts "$CANDIDATE" --installed "$PRISTINE_INSTALL"
```

缺证、过期、错配和不达标均返回非零。分项数据不合格时 `failedCheck` 提供编号。0 只表示输入、制品和结构化证据符合检查条件。结果固定保留 `signatureVerified=false`、`identityVerified=false`、`liveConfigurationVerified=false`、`monthlyAvailabilityVerified=false`、`productionApproved=false` 和 `runtimeEnabled=false`。没有任何自动上线、签署或启停操作。
