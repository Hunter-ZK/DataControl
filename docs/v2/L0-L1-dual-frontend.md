# L0/L1: independent Portal and Admin frontends

## Product decisions
- Same repository and FastAPI application; independent Vue projects, routes, build outputs, and access entrypoints.
- Keep existing Portal styling and business pages. Move existing five administrator functions (Agent traces, Prompt/rules, business rules, SQL examples, metadata overview) to admin-web. Existing /admin is an information link, not a management screen. Admin has a distinct sidebar layout and an additional read-only audit view backed by /api/v1/admin/audit (ADMIN only).
- Same account store; admin requires an explicit login, admin:access and separate opaque cookie/token audience. Tokens include an audience prefix inside the hashed credential; editing a prefix invalidates its digest. Existing portal tokens remain compatible, not accepted by management APIs. Cookie path and local proxy boundaries are defense in depth; host-only cookies are not isolated by port. Formal deployment needs separate HTTPS hostnames and approved network boundaries.
- No new real DB connections. No changes to SQL test execution boundary. Production gate stays closed.
- Local development remains a synthetic pilot. Tenant/department scope, persistent role bindings, custom-role administration, dataset ownership and scoped audit have now been implemented for the pilot; scoped Portal currently exposes only authorized dataset listing, literal search, field details and authorized one-hop table lineage. Agent/MCP, SQL testing and knowledge governance remain blocked in organization mode. Production HTTPS, trusted proxy, SSO/step-up, OS isolation and capacity are not accepted. Do not import real or de-identified business details or expose this candidate as a production service.

## Local verification (two terminals after backend is ready)
Use the existing backend/Agent launch process. Install frontend dependencies once:
```powershell
npm --prefix web install
npm --prefix admin-web install
npm --prefix admin-web run dev
```
Existing launch starts Portal at http://127.0.0.1:5173; Admin starts at http://127.0.0.1:5174. Log in independently with an existing authorized ADMIN/DEVELOPER account. Use synthetic test data. Portal /admin only displays migration information. The two apps use independent routes and build artifacts. For builds, set VITE_ADMIN_URL and VITE_PORTAL_URL respectively to approved HTTPS origins; no default production URL is assumed. The deprecated /api/v1/activity/audit endpoint has been removed.

```powershell
npm --prefix web run build
npm --prefix admin-web run build
python -m pytest backend/tests/test_dual_surface.py -v
npm --prefix admin-web run test:e2e
npm --prefix web run test:e2e
```
Install Playwright Chromium with `npm --prefix admin-web exec -- playwright install chromium` if missing. Browser tests use mocked responses; backend integration tests use seeded synthetic SQLite DB. Full CI is the authority for build and regression status. Nginx example is not a released deployment config.

## Remaining gates
1. L0 all existing tests pass; not enough to fix the known syntax issue.
2. L1 tenant/department ownership, scoped role bindings, persistent policies, identity propagation through search/Agent/MCP, migration and negative isolation tests; organization and account management UI after scoped API contract. Do not expose unscoped global account administration.
3. Formal origin/trusted proxy/session policies, step-up authentication, secure deployment, actual load and isolation acceptance.


## 2026-12-10 状态修订

本文件前半部分的“尚无 tenant/department ACL、无动态角色管理”属于早期阶段记录，已被当前代码更新。当前已实现组织/部门/自定义角色/数据集归属/独立 Portal 与 Admin 会话及跨单位/部门负向 API 测试；组织模式仍仅开放受控资产列表、字面检索、字段详情和两端均授权的直接表血缘，Agent/MCP、SQL 测试、知识治理和完整组织 ACL 尚未开放。最新证据见[当前项目进度](04-current-progress.md)和[组织试点记录](L1-organization-pilot.md)。

## Later increment

The earlier knowledge-blocked status applies to legacy/global knowledge and organization Agent knowledge. A separate scoped department rule workflow is now available with three distinct accounts, versioning and published-only reader access. See [acceptance](P4-governance-and-delivery-acceptance.md).
