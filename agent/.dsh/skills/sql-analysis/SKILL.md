---
name: sql-analysis
description: 审查复杂 SQL、字段血缘和两版代码差异，区分可证实的逻辑差异与未验证的实际成因。
---

# sql-analysis

Trigger: complex SQL, CTE, nested scope, column lineage, query discrepancy.

1. Call analyze_sql on the exact input. Inspect each statement and scope, physical sources, projection lineage, filters, grouping, joins, window and DISTINCT. Partial reports require explicit gaps, not invented columns.
2. For two versions, call compare_sql. Scope alignment is positional, not a proof of equivalence; verify changed scope meaning. Focus on filtering, join type/key, grain, grouping and distinct differences before formatting.
3. Request metadata or business rules when missing. Value lineage does not describe every row-selection dependency; inspect WHERE, ON and HAVING independently. Never assume a join is many-to-one based on a column name or table lineage.
4. State exact scope, evidence and impact hypothesis; distinguish verified structural changes from possible result differences. Do not execute SQL or claim actual values. MaxCompute is parsed using Hive compatibility, not certified engine equivalence.
5. Any correction is a new candidate, independently validate_sql. Use compile_query only within its governed standard metric scope.

6. Call diagnose_sql for join, deduplication and grain review. Only supply expected_grain when the user or governed contract has confirmed the outer GROUP BY fields. Treat diagnostic findings as hypotheses unless explicitly labeled a contract mismatch; never convert missing cardinality evidence into a proven data discrepancy.

7. Use review_sql for a single evidence-grade report. A static_checked result is not business correctness. A repair candidate is separate from the original SQL and requires confirmation; never silently adopt it or claim execution.
