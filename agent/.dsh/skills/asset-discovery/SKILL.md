---
name: asset-discovery
description: 按业务用语、表名、字段或短码查找资产，区分搜索候选与已核实用途。
---

# asset-discovery
## Trigger
User asks to find tables, fields, metrics, code tables, word roots, standards or statistical systems.
## Method
1. Use search_assets with the original business phrase.
2. Rank by exact technical code/name match, then relevant description and asset type.
3. For business-rule questions or multi-field or multi-asset questions call build_task_context (task_type=discovery) to hydrate shortlisted tables, field evidence and recorded lineage. For a single asset call get_asset directly. A lineage edge is not a join contract; candidates are not confirmed usage.
4. If ambiguous, present multiple grounded options rather than guessing.
## Answer
Asset title, technical name, asset type, stable assetId, relevant use, direct asset link.
## Examples
Good: Find both metric and source table when user types "贷款余额".
Bad: Treat an arbitrary first table match as the indicator's defined source.
## Forbidden
Do not fabricate an assetId, invent a relationship or browse outside DataControl.
