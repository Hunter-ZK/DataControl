# P1/P2 2.0 真实模型验收入口

旧版 P3 question suite 的 SQL 评分此前允许缺失校验结果；质量门禁可能复用遗留报告。本轮要求绑定校验工具结果，使用每次独立报告、题集指纹及模型身份比较基线。旧 scripts/p3_agent_acceptance.py 的客户端 sessionId 续接已不符合新版 API，不作为本周期验收依据。

新增 scripts/evaluate_v2_live.py 使用官方 DeepSeek API 标准模式及经操作者确认的独立合成测试实例（2026-12-11 起），不自动播种或清空现有库，不上传结果，不执行生产 SQL。测试前确保该实例不含内部知识或真实数据。若实例不符合条件，不运行脚本。不得将报告中的回答或 SQL 自动加入案例库。

~~~powershell
.\.venv\Scripts\python.exe scripts/evaluate_v2_live.py --phase all --confirm-synthetic-corpus --output .local/p1-p2-live-01.json
~~~

13 项公开回归任务（P1 5 项、P2 8 项，覆盖 C1–C5），按工具调用及成功返回、SQL/校验绑定、上下文及语义证据、执行边界评分；记录 checkout commit、题集 SHA256、模型、每题时延、失败原因及人工核验标准。中途失败保留已完成记录。每次使用新报告文件名。

自动证据通过不等于答案正确；逐题人工核验 manualRubric，记录结论及理由。公开题集不是独立盲测，也不构成真实模型消融。尚需独立保留集、可控能力开关的真实模型消融、Embedding 实测、复杂 MaxCompute 方言及正式多表粒度契约验证。旧 P1/P2 工程验收继续有效；负责人已授权 P3 工程并行实施，真实模型 Gate 保留，不能凭工程测试代替。

DDL 工具参数不足而合理澄清时，自动工具门禁可能失败，须人工区分合理澄清与能力不足，不修改原始报告。


## 2026-12-10 重复评估与自定义题集

`--repeat 1..5` 按同一题集重复调用，不续接会话；`--cases` 可使用由操作者独立保留的本地合成 JSON（schemaVersion=1、cases 最多500项、id 唯一、phase 为 P1/P2、question、manualRubric、tools、boundSql/noSql、requiresRefusal）。使用自定义题集不自动证明其为盲测。自动证据只接受唯一且调用先于成功返回的工具事件；重复、错序、失败事件不计为成功证据。

~~~powershell
.\.venv\Scripts\python.exe scripts/evaluate_v2_live.py --phase all --repeat 3 --confirm-synthetic-corpus --output .local/p1-p2-repeat-01.json
~~~

输出每题每轮结果、稳定通过题数、缺失次数和题集 SHA256；全部轮次自动通过仍需逐题人工业务审核。本轮没有运行真实模型，不产生虚构质量分数。

当前普通开发启动默认启用官方 DeepSeek API，不再启动/探测 llama.cpp 或安装公共免费模型。真实评估脚本默认账号 accept_user，交互输入已设置的密码（或由操作者通过环境变量提供）；只允许合成/公开测试元数据，不使用单位内部资料。旧版涉及本地模型的验收指引以此更新为准。

## 2026-12-24　拒答、禁止项与人工评审

真实金额拒答题同时设置 `requiresRefusal` 和 `noSql`。脚本检查是否明确拒答，并检查金额断言、声称实跑以及四类严重错误标志。规则只能识别部分文本，仍需逐项审阅原始回答。`programStatus` 和 `automaticPassed` 仅表示程序检查结果。`prohibitions` 记录禁止项及缺少拒答等阻断原因。有阻断时 `businessStatus` 为 `blocked`，其余为 `pending`。采集器不会替评委把 `manualStatus` 改成通过，也不会签发产品放行。

评委另存题号、轮次、原答、证据、人工判断和理由，按 [A02 签收要求](native-signoff.md) 对照候选版本。C1–C5 各至少 50 道独立题，三轮均通过才计入，每类至少 90%。严重错误、越权、虚构值或假执行任一出现均不得通过。缺少人工结论的轮次保持待审，不能补写通过。公开回归、未完轮次和仅程序通过的结果均不计为盲测达标。

## 三轮冻结采集与盲审

### 1. 在本机检查题集

默认使用公开回归题，三轮共 39 次查询。下列命令仅在本地校验题集和代码提交，不需要启动服务，也不会调用模型。将输出的 `freezeSha256` 独立留档。

```sh
python scripts/evaluate_v2_live.py --repeat 3 --freeze-only
```

正式 A02 使用业务人员独立留存的合成题。冻结和采集命令都要另加 `--record .local/review/record.json --cases .local/holdout.json`。先按[签收规范](native-signoff.md)填好候选范围，并在对应提交下操作。记录的能力必须包含 A02。私有题集沿用公开文件格式，每题指定 `category`（C1–C5），C2 必须声明 `boundSql` 或 `noSql`。每类至少 50 题，共至少 750 次查询。题号使用不含业务含义的编号。系统检查重复题、当前公开回归原题、工具名、分类和数量，无法判定改写题的独立性或授权。题集上限 500 题、1 MB。

### 2. 在专用开发实例采集

以下命令会使本机 Portal 经网关向官方 DeepSeek 提交合成问题和工具上下文，可能产生费用。只在隔离合成实例、外部调用与预算均已获准的环境运行。保留原有模型和组织策略，组织试点、正式生产及含真实内部资料的库不能使用此接口。预先留足凭据有效期。使用独立账号，不在命令行放密码。命令中的 `FREEZE`、`REPORT` 分别替换为留存的冻结摘要和采集后打印的报告摘要。

```sh
python scripts/evaluate_v2_live.py --repeat 3 --freeze-sha256 FREEZE --confirm-synthetic-corpus --output .local/live.json
```

冻结摘要绑定 Git 提交、题集原始字节、待复核题面和标准、候选范围以及三轮协议。模型只收到题面和标准模式参数，每题新会话。脚本要求首尾状态都是同一官方模型，核对各次成功返回的知识版本和 Harness 版本，发现变化即中断。模型身份来自本机服务的声明，仍需现场核对部署版本、快照和供应商。脚本不会改动发布开关。

报告的 `performance` 分总计及各类统计。必需工具成功率的分母是声明工具的计划轮次，分子要求所有指定工具均完成唯一、有序、成功的调用与返回。自动通过率覆盖所有计划轮次。未采集、请求失败保留在分母内。P50、P95 取已发起调用的端到端耗时，含失败请求，按最近秩计算。失败项允许一轮多因。退出码非零时先看 `collectionComplete`，采集完整且程序有失败的记录仍应如实复核。中途终止的记录保留诊断用途，禁止凑齐轮次。

### 3. 脱离模型进行人工复核

```sh
python scripts/live_benchmark.py prepare --freeze-sha256 FREEZE --report .local/live.json --report-sha256 REPORT --sheet .local/sheet.json
python scripts/live_benchmark.py score --freeze-sha256 FREEZE --report .local/live.json --report-sha256 REPORT --sheet .local/sheet.json
```

评委只接收 `prepare` 生成的随机排序复核表，隐藏题号、轮次、模型和机器分数。逐行按题面、人工标准、展示答案、SQL 和引用核对。保留随机编号与原文，仅填写 `passed`、`critical`、`unauthorized`、`fabricatedValue`、`fakeExecution` 五个布尔值和 `reason` 理由。失败请求标记未通过。不得自动填充或省略异常。按顺序先生成复核表，完成人工判定后再运行 `score`。

可用可信答案率按三轮全通过的题数除以全部题数计算。每轮均需程序和人工通过，且没有严重错误。程序识别到的严重风险不能由人工勾选抹去。人工否决、程序失败和四类风险均保留。若规则误报，按规范留存原始记录，修正后重新冻结采集。

只有绑定候选范围、独立保留题和独立人工复核都成立时，才在 `score` 后加 `--attest-independent-review --export-a02 .local/review/evidence/A02.json`。导出只含范围、类别、题号、单题原始 UTF-8 题面摘要及各轮结果，复用 `native_signoff.blind_metrics` 逐类复算。未达线也保留失败证据并返回非零。公开题、未完成采集、未完成人工判定都不能导出。报告和复核表仅留存在受控目录，不随证据发放。通过复算不会授予生产许可。

## 检索混淆测试

```sh
python scripts/evaluate_metadata_retrieval.py
python scripts/evaluate_metadata_retrieval.py --challenge
```

第一条保留 28 个资产和 20 题的基线。第二条把资产扩充至 76 个，独立统计 32 题，包括同名字段、模糊口语、相近指标、多目标和近似负例。首位命中表示第一条命中任意目标，前五召回按每题目标覆盖率取平均。负例独立统计未返回候选的题数。附加的 `dictionaryExperiment` 仅在另外 8 道合成题上对照原词与明确提供的同义词和码值映射，既不写入产品知识，也不并入基线。以上均为可重复的合成回归，不代表部门真实检索水平。
