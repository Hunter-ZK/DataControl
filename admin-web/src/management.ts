import type { OrganizationAudit, OrganizationDetail } from '@/api/client'

// Filter only the audit entries and identities already returned for the selected unit.
export function auditEvents(rows: OrganizationAudit[], users: OrganizationDetail['users'], query: string, action: string) {
  const names = new Map(users.map(user => [user.id, user.displayName || user.username]))
  const term = query.trim().toLocaleLowerCase()
  return rows.filter(row => !action || row.action === action)
    .map(row => ({...row, actor: names.get(row.actorId)}))
    .filter(row => !term || [row.actorId, row.actor, row.action, row.objectId, row.createdAt].some(
      value => value != null && String(value).toLocaleLowerCase().includes(term)))
}

export function departmentSummary(detail: OrganizationDetail) {
  const people = new Map<string, Set<number>>()
  const roles = new Map<string, Set<string>>()
  for (const row of detail.bindings) {
    const id = row.departmentId
    if (!id) continue
    if (!people.has(id)) people.set(id, new Set())
    if (!roles.has(id)) roles.set(id, new Set())
    people.get(id)?.add(row.userId)
    roles.get(id)?.add(row.roleCode)
  }
  return detail.departments.map(row => ({
    ...row,
    users: people.get(row.id)?.size ?? 0,
    roles: roles.get(row.id)?.size ?? 0,
  }))
}
