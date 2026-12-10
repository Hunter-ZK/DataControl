# L1 organization pilot (synthetic only)

This increment is an intentionally limited vertical slice, not shared-tenant production acceptance. It keeps Portal and Admin separate, the existing application database technology, no real business database access, and the S0 release gate.

## Implemented
- Persistent tenant, flat department, single tenant membership per account, built-in and custom roles, department-specific role bindings, dataset ownership. Permissions and department scopes are evaluated together, not unioned independently. Unassigned datasets are denied.
- Platform bootstrap creates units, provisions unit administrators, and assigns existing synthetic dataset IDs. Unit administrators can manage their unit's departments, users, custom roles and bindings; cannot create other units, grant unit administrator, or operate on another tenant's account. A unit admin has no default dataset read permission.
- Managed accounts require first/reset password change, revocation on account status/password/binding changes, and separate admin/portal sessions. Usernames are unique across the application instance. Roles are created from fixed permission codes; custom role editing revokes affected sessions, and deletion is allowed only without bindings. Built-ins are immutable. Unit status changes revoke all member sessions; departments can be renamed and managed display names edited. Scoped provisioning audit is read-only and limited to the chosen unit.
- Scoped Portal dataset list, literal search, field detail and authorized one-hop table lineage. New scoped accounts cannot use legacy routes. In scoped mode all legacy business APIs, global search/knowledge/Agent and unscoped internal service access are blocked for every account. Existing worker refuses the organization database. Legacy launcher refuses startup if the database has organizations and pilot mode is disabled.
- Department-scoped rule author/reviewer/publisher permissions now enable the separate synthetic rule workflow, intersected with asset:read in the same department. Agent, SQL execution, other knowledge features, asset maintenance and auditor capabilities are not enabled runtime features. Do not interpret role assignment as ability to run them. Full legacy mode is still available on the separate original synthetic development database.

## Local acceptance (Windows PowerShell)
Stop existing backend, Agent/Worker and frontends first; port 8000 must be free. In the same repository/venv:
```powershell
python -m pip install -e ".[dev]"
npm --prefix web install
npm --prefix admin-web install
python scripts/organization_pilot.py init
python scripts/organization_pilot.py serve
```
The init command prompts for a strong bootstrap password. It only creates .local/organization-pilot.db and refuses to overwrite it. Do not substitute a real metadata DB or copy sensitive assets. Subsequent starts use serve only.
Two other terminals:
```powershell
npm --prefix web run dev
npm --prefix admin-web run dev
```
1. Open http://127.0.0.1:5174, sign in as pilot_admin using the chosen password.
2. Create Unit A and Unit B; create departments A1/A2/B1 respectively.
3. In A create user member_a and in B create member_b with distinct temporary passwords. Assign BASIC to member_a scoped to A1, BASIC to member_b scoped to B1. Create a custom role with asset:read and try binding it in a second department. Use the explicit unit admin role only for a separate managed administrator.
4. In platform Admin's dataset ownership page assign PILOT_A1 to A1, PILOT_A2 to A2, PILOT_B1 to B1. Assign each dataset once; reassignment requires a later reviewed migration.
5. Open http://127.0.0.1:5173/login and sign in as member_a; first set a different strong password, then re-login. Verify only the granted department's datasets/fields are visible. Use member_b in a separate browser profile. Verify unauthorized asset ID requests return 404 and legacy endpoints 403; disable or revoke the account from Admin and verify old session is invalid. Edit a custom role, confirm the user's session is revoked and effective grants change; verify a bound role cannot be deleted. Inspect provisioning audit and disable/re-enable a unit; existing sessions must not revive.
6. To return to original development, stop this pilot backend and run the original launcher without changing the original DB. Never run two backends on the same port.

Automated checks:
```powershell
python -m pytest backend/tests/test_scoped_permissions.py backend/tests/test_organization_api.py backend/tests/test_migration_upgrade.py -v
npm --prefix web run build
npm --prefix admin-web run build
```

## Still blocking L1 full acceptance
- Hierarchical department tree, role change version history, department-level business audit, cross-department shared assets and verified migration of the original metadata.
- Scoped Verified SQL, knowledge migration and conflict governance, search index/relations/standards/metrics, task artifacts, Agent/MCP runtime grants, SQL test product workflow, load/OS isolation and complete deployment acceptance.
- SQLite writes now obtain a tenant write lock and recheck authorization; foreign-key enforcement and multi-process revocation races need further review. Do not enable real shared-tenant deployment. Current relational scoped policy evaluation is separate from the legacy Casbin adapter; consolidate before formal release.


## 2026-12-10 状态修订

当前 Admin 已增加单位启停、部门重命名、用户显示名称编辑、自定义角色编辑/删除约束、授权变更会话撤销和单位范围管理审计。主 CI 17/17、双前端 4/4 jobs 通过。上述仍是合成组织试点，不构成共享租户生产验收；组织模式下 Agent/MCP、SQL 测试、知识治理等尚未开放。完整限制见本文件上一节及[当前项目进度](04-current-progress.md)。


## 2026-12-10 直接血缘增量

`GET /api/v1/scoped/datasets/{asset_id}/lineage` 先校验中心资产，再使用同一授权查询限制源和目标数据集，按稳定顺序分页。仅返回两端授权资产标识、名称、表名、证据状态，不返回任务名称、隐藏节点计数或穿越隐藏节点的多跳路径。组织试点页面只展示首50条；旧全局关系接口仍禁止。新增 API 负向用例覆盖跨部门、跨单位、授权撤销和旧版全局关系拒绝；浏览器回归使用 mocked response。组织 Agent、知识和 SQL 测试仍不开放。

## Later increment: department knowledge and upgrade

The preceding historical status predates the department-rule slice. Current pilot supports separate rule versions and three distinct actors, published-only reader access and tenant/department audit. Existing pilot databases must be upgraded with `python scripts/organization_pilot.py upgrade` after stopping services; a pre-migration snapshot is created. Agent/MCP and organization SQL execution remain denied. See [acceptance](P4-governance-and-delivery-acceptance.md).
