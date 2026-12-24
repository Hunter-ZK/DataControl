import { http } from '@/api/client'
import type { Issue, AdminReport, Decision } from '@/api/scopedReports'

export interface RoutedReport extends AdminReport {
  handlerId?: number
  contributorIds?: number[]
}

export interface HandoverDecision extends Decision {
  fromId?: number
  toId?: number
}

export interface CaseEvent {
  revision: number
  action: 'ESCALATED' | 'EXPLAINED' | 'OBJECTED' | 'CORRECTED'
  note: string
  clause?: string | null
  review?: string | null
  dueDate?: string | null
  recordedAt: string
  recipientId?: number | null
  actorId: number
  resolvedVersionId?: string | null
}
export type ManagedIssue = Omit<Issue,'events'> & {
  reviewVersionId?: string
  reporterId?: number
  stage?: 'OPEN' | CaseEvent['action']
  events?: CaseEvent[]
  version?: number
}

export interface Recipient { id: number; name: string }
export type Purpose = 'transfer' | 'escalate'
const prefix = '/admin/organization/reports'
export async function eligible(departmentId:string, purpose:Purpose) {
  return (await http.get<{data:Recipient[]}>(prefix + '/assignees', {params:{departmentId,purpose}})).data.data
}
export function assign(purpose:Purpose, key:string, revision:number, recipientId:number, reason:string, dueDate:string) {
  const endpoint = purpose === 'transfer' ? '/versions/' : '/issues/'
  return http.post(prefix + endpoint + encodeURIComponent(key) + '/' + purpose,
    {revision,recipientId,reason,...(purpose === 'escalate' ? {dueDate} : {})})
}
export function explain(key:string, revision:number, reason:string, clause:string, review:string) {
  return http.post(prefix + '/issues/' + encodeURIComponent(key) + '/explain', {revision,reason,clause,review})
}
