# P2 交付及验收边界

## 技术与产品交付

- P2.1：见 P2.1-technical-selection.md。保留现有编译器及 SQLGlot，MaxCompute 使用 Hive 近似，不引入 Wren/MetricFlow 服务。
- P2.2：analyze_sql / compare_sql 支持复杂 CTE、作用域、列值来源、AST 差异及过滤、连接、窗口、分组证据；列值血缘不代表完整行级依赖，集合运算血缘和语义等价不作确认。
- P2.3：diagnose_sql 检查连接基数未知、右侧过滤、行数与客户数、显式分组粒度及既有单指标规则。风险提示不是实际数据错误证明。
- P2.4：离线人工样本 runner，子进程、固定表、函数白名单、禁外部访问及扩展、时间/结果/引擎内存预算。不是面向敌对多租户的 OS 安全沙箱，不注册 MCP，不接真实库。
- P2.5：DDL/ETL/DQ 草案增量，显式粒度、DECIMAL 范围、目标映射顺序、类型证据、同周期分区及检查。已有 Portal 未提供完整分区契约的场景仍标记未验证；不推断 JOIN 或跨表转换。
- P2.6：review_sql 四级静态报告，原 SQL 和语法修正候选分开指纹。只允许 INSERT OVERWRITE 缺失 TABLE 的单一语法修正，须解析 AST 相同、重新校验通过且人工确认。任何业务条件修改都不自动进行。

## P2 粒度诊断补强

- 对 ROLLUP/CUBE/GROUPING SETS 等特殊分组、无显式分组的空粒度契约、多来源同名字段和限定来源的契约，禁止仅凭字段名宣称匹配；提示人工核对。不将风险判断升级为业务正确性证明。
- SQL 结构比较增加完整 GROUP BY 子句证据，避免仅比较普通字段列表而遗漏特殊分组变化。
- 新增对应回归测试；未扩展生产执行、语义编译或多表关联治理能力。

## Windows 本机验收（现有项目目录）

先停止服务，确认 git status 无未提交冲突，再执行：

~~~powershell
git fetch origin
git switch feature/p1.3-business-rule-governance
git pull --ff-only
.\.venv\Scripts\python.exe -m pip install -e "./agent[all,dev]"
.\.venv\Scripts\python.exe agent/scripts/check_architecture.py
.\.venv\Scripts\python.exe -m pytest -q agent/tests
.\.venv\Scripts\python.exe agent/scripts/evaluate_p1_sql.py
.\.venv\Scripts\python.exe agent/scripts/evaluate_p2_sql.py --output .local/p2-sql-report.json
~~~

上述评估不会重置本地知识资产。P2 相对 92c20ca 无新增数据库迁移；若本机仍停留 P1 之前，按 P1 文档执行必要迁移。启动已有开发环境：

~~~powershell
.\scripts\dev.ps1
~~~

## 产品验收

1. 在 Agent 标准模式粘贴含 CTE、分组、连接的 SQL，要求分析列来源及中间粒度。观察 analyze_sql、diagnose_sql、review_sql。
2. 给出两个 SQL 版本，要求定位 WHERE、JOIN、GROUP BY 的变化。观察 compare_sql，不应声称实际金额差异已证实。
3. 给出具体源表字段和目标字段，要求生成 DDL / ETL / DQ 草案；核查分区、映射及类型证据，不允许执行。
4. 已确认规则适用时调用现有指标语义校验；未确认的规则或连接基数不得伪造。
5. 检查 .local/p2-sql-report.json：12 个静态判断、10 个合成结果反例。报告必须明确无真实数据库、未调用模型、业务正确性未验证。

## 新增结果反例

以人工构造固定样本验证跨机构分组去重后加总、客户余额先汇总再筛阈值、LEFT JOIN 后在 WHERE 过滤历史期，以及 SUM(DISTINCT amount) 错误地丢弃相同金额。最后一个反例仅展示数值去重行为，不将跨期余额合计视为业务正确口径。每项均要求参考及变体查询成功执行、符合独立手算预期且结果不同。

## 未关闭的产品 Gate

真实模型端到端使用率、真实业务 SQL 方言覆盖（尤其复杂 MaxCompute 扩展）、正式可治理多表关系与粒度契约、生产引擎的真实语义/性能、OS 级强隔离及内部推广部署，均不在本次自动化结果证明范围。P2 不新增真实业务数据库连接、写入、执行工具。人工验证仍需进行，未通过不得宣称产品已全面验收。
