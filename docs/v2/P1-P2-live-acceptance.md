# P1/P2 2.0 真实模型验收入口

旧版 P3 question suite 的 SQL 评分此前允许缺失校验结果；质量门禁可能复用遗留报告。本轮要求绑定校验工具结果，使用每次独立报告、题集指纹及模型身份比较基线。旧 scripts/p3_agent_acceptance.py 的客户端 sessionId 续接已不符合新版 API，不作为本周期验收依据。

新增 scripts/evaluate_v2_live.py 仅使用本地模型标准模式及经操作者确认的独立合成测试实例，不自动播种或清空现有库，不上传结果，不执行生产 SQL。测试前确保该实例不含内部知识或真实数据。若实例不符合条件，不运行脚本。不得将报告中的回答或 SQL 自动加入案例库。

~~~powershell
.\.venv\Scripts\python.exe scripts/evaluate_v2_live.py --phase all --confirm-synthetic-corpus --output .local/p1-p2-live-01.json
~~~

9 项公开回归任务（P1 4 项、P2 5 项），按工具调用及成功返回、SQL/校验绑定、上下文及语义证据、执行边界评分；记录 checkout commit、题集 SHA256、模型、每题时延、失败原因及人工核验标准。中途失败保留已完成记录。每次使用新报告文件名。

自动证据通过不等于答案正确；逐题人工核验 manualRubric，记录结论及理由。公开题集不是独立盲测，也不构成真实模型消融。尚需独立保留集、可控能力开关的真实模型消融、Embedding 实测、复杂 MaxCompute 方言及正式多表粒度契约验证。旧 P1/P2 工程验收继续有效；P3 不启动，直到负责人明确签收。

DDL 工具参数不足而合理澄清时，自动工具门禁可能失败，须人工区分合理澄清与能力不足，不修改原始报告。
