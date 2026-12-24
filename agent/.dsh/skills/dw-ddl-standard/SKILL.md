---
name: dw-ddl-standard
description: 依据已核实的字段、类型、粒度与分区信息编制或复核建表草案，不执行 DDL。
---

# dw-ddl-standard

- DDL is draft-only; never execute it or suggest production access through DataControl.
- Use generate_ddl with explicit columns, types, comments, optional partition_key and confirmed grain_keys.
- Review naming, DECIMAL precision/scale, grain, key uniqueness, partitioning, lifecycle and ownership. Missing facts require confirmation rather than invention.
- Static parse and human review do not establish deployment readiness. submit_ddl remains non-executing.
