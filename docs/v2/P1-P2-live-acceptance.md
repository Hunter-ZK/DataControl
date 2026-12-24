# P1/P2 2.0 真实模型验收入口

旧版 P3 question suite 的 SQL 评分此前允许缺失校验结果；质量门禁可能复用遗留报告。本轮要求绑定校验工具结果，使用每次独立报告、题集指纹及模型身份比较基线。旧 scripts/p3_agent_acceptance.py 的客户端 sessionId 续接已不符合新版 API，不作为本周期验收依据。

新增 scripts/evaluate_v2_live.py 使用官方 DeepSeek API 标准模式及经操作者确认的独立合成测试实例（2026-12-11 起），不自动播种或清空现有库，不上传结果，不执行生产 SQL。测试前确保该实例不含内部知识或真实数据。若实例不符合条件，不运行脚本。不得将报告中的回答或 SQL 自动加入案例库。

~~~powershell
.\.venv\Scripts\python.exe scripts/evaluate_v2_live.py --phase all --confirm-synthetic-corpus --output .local/p1-p2-live-01.json
~~~

9 项公开回归任务（P1 4 项、P2 5 项），按工具调用及成功返回、SQL/校验绑定、上下文及语义证据、执行边界评分；记录 checkout commit、题集 SHA256、模型、每题时延、失败原因及人工核验标准。中途失败保留已完成记录。每次使用新报告文件名。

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
