# DataControl documentation · V3 / 2.0 roadmap

## DataControl 2.0（新周期）

- [P1.1 智能元数据检索](v2/P1.1-smart-retrieval.md)：本轮实施、模型配置、评估与验收。

- [项目架构基线](v2/01-architecture.md)：自主内网部署、开源模块复用、分层架构、系统治理、安全、数据契约。
- [开发文档与 P0–P4 推进计划](v2/02-development-roadmap.md)：功能清单、组件验证、代码与数据建设、阶段任务及 Gate、伪代码和评估。
- [P0 工程基线审查与首轮修复记录](v2/P0-baseline-audit.md)：代码基线、问题证据、安全修复、未解决阻断项和验证方法。

2.0 文档为新的研讨及开发规划，不表示现有功能已经完成，也不改变生产 SQL 禁止执行的边界。下列 V3 文档及历史 P0–P4 保留，用于理解当前源码及迁移过程。

## Current product boundary (historical V3 baseline)
DataControl is a **read-only data asset service portal**. Its four product pillars are:
1. asset browsing and unified asset views;
2. asset search;
3. relationship / lineage tracing;
4. intelligent Q&A through dsh + Agent3.

The platform does **not** currently build DataWorks/MaxCompute ingestion, asset-entry UI, governance/approval workflows, SQL execution, or production-data preview.

## Approved changes from the V2 source material
- Java/Spring/MyBatis/Lucene stack replaced by Python/FastAPI/SQLAlchemy and an embedded search abstraction.
- standalone scheduling calendar removed; schedule/operation metadata moves into dataset detail.
- stable `asset_id` becomes the persistent identity; table/field names are mutable technical identifiers.
- development model provider may be DeepSeek or Qwen; future internal model is a provider configuration, not a portal rewrite.
- model chain-of-thought is never exposed; UI shows activity/tool summaries only.
- existing 9-screen prototype is an information-architecture and visual-direction reference, not a pixel-perfect implementation target.

## Historical P0 documents
- `00-project-scope.md`: scope and exclusions
- `01-architecture.md`: system architecture and frozen boundaries
- `02-product-requirements.md`: V3 product requirements baseline
- `03-data-model.md`: stable identity and P0 domain model
- `04-api-contract.md`: P0 public API contract
- `05-agent-integration.md`: dsh/Agent3 boundary
- `06-demo-data.md`: synthetic validation datasets
- `07-frontend-design.md`: UI/design-system direction
- `08-security.md`: security boundary
- `09-development-standards.md`: coding rules
- `10-plan.md`: historical P0–P4 plan
- `11-acceptance.md`: P0 verification
- `12-environment.md`: local environment

P1 will expand the P0 data/API documents into the complete backend contract before full portal UI work starts.
