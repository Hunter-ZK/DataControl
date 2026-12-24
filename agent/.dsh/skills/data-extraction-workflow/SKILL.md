---
name: data-extraction-workflow
description: 多阶段统计取数需求，先核定范围，再设计字段映射与粒度，确认后交付只读 SQL 草案。
---

# data-extraction-workflow

## Trigger
DataControl data extraction and multi-stage statistical task.

## Method
- Scope: output requirement breakdown, reference period and comparison period, population and denominator, business identity and aggregation grain, governed asset references, published rules and unresolved choices. Use build_task_context; ask for missing business definitions through clarification. No SQL at this stage.
- Design: map each requested output field to source table/field and transformation, then describe aggregation order, join cardinality, cross-institution deduplication, cohort, historical missing values, unit and boundary conditions. Rebuild current context; do not blindly trust earlier draft. No SQL at this stage.
- Delivery: generate only read-only query SQL from confirmed scope and design. Bind the exact displayed SQL to validate_sql or governed compile_query. Provide reconciliation formulas, synthetic boundary scenarios and expected checking method. Never claim checks were executed on production data. If current metadata conflicts with earlier stage, ask for clarification rather than silently changing scope.
- Preserve source identifiers and versions. No invented tables, metrics, results or rule approvals. Keep stage output concise without dropping necessary definitions.

## Output
Each stage produces its own visible draft. Only the final delivery contains executable-form SQL text; DataControl never executes it. Static validation and user review are separate from business correctness.
