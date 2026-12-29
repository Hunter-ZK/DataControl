import { isAxiosError } from 'axios'
import { http } from './client'

export interface ReportDraft {
  approvedAlias?: string
  departmentId: string
  topic: string
  reportCode: string
  reportName: string
  formVersion: string
  itemCode: string
  position: string
  name: string
  definition: string
  geography: string
  unit: string
  grain: string
  aggregation: string
  filters: string
  nullPolicy: string
  joinContract: string
  reconciliation: string
  sourceTitle: string
  sourceClause: string
  datasetId: string
  columnName: string
  predecessorIds?: string[]
  validFrom: string
  validTo: string | null
}

export interface Report extends Omit<ReportDraft, 'departmentId'> {
  itemId: string
  versionId: string
  version: number
  revision: number
  tableName: string
  departmentId: string
  columnId: string
  standardNo?: string | null
  codeTableNo?: string | null
  publishedAt: string | null
  status: string
  citation: string | null
  underReview?: boolean
  matchReason?: string
}

export interface AdminReport extends Report {
  departmentId: string
  authorId: number
  reviewerId: number | null
  publisherId: number | null
  reviewNote: string | null
  withdrawalNote: string | null
  changes: Record<string, [unknown, unknown]>
}

export type TicketStage='OPEN'|'ESCALATED'|'OBJECTED'|'EXPLAINED'|'CORRECTED'
export interface Issue {
  stage?:TicketStage
  events?:{revision:number;action:TicketStage;note:string;clause?:string;review?:string;dueDate?:string;recordedAt:string}[]
  id: string
  itemId: string
  versionId: string
  name: string
  reason: string
  period: string
  resolvedVersionId?: string | null
  status: 'OPEN' | 'RESOLVED'
  resolution: string | null
  revision: number
  createdAt: string
}

export type IssueReminder = Pick<Issue,'id'|'name'|'period'|'status'|'stage'> & {updatedAt:string}

export interface Comparison {
  left: Report
  right: Report
  comparable: boolean
  dimensions: {
    key: string
    label: string
    left: string | null
    right: string | null
    status: 'same' | 'different' | 'unknown' | 'incomparable'
  }[]
}

export interface Lookup {
  includeTopics?: boolean
  columnId?: string
  period: string
  q?: string
  asOf?: string
  datasetId?: string
  topic?: string
}
interface Envelope<T> { code: string; data: T }
export interface ReportPage<T> extends Envelope<T[]> { topics?:{name:string;count:number}[]; total: number; nextOffset: number | null }
export type FormIdentity = Pick<Report,'departmentId'|'reportCode'|'formVersion'>
const portal = '/scoped/reports'
const admin = '/admin/organization/reports'
const versionPath = (id: string) => admin + '/versions/' + encodeURIComponent(id)
export const reportApi = {
  fixedForm: async (key:FormIdentity, period:string, asOf:string|undefined, offset:number, limit:number) =>
    (await http.get<ReportPage<Report>>(portal+'/forms', {params:{departmentId:key.departmentId,
      reportCode:key.reportCode,formVersion:key.formVersion,period,asOf,offset,limit}})).data,
  object:async(id:string,revision:number,reason:string)=>
    (await http.post<Envelope<Issue>>(portal+'/issues/'+encodeURIComponent(id)+'/object',{revision,reason})).data.data,
  recheck:async(id:string,period:string)=>
    (await http.get<Envelope<{current:Report;sameVersion:boolean}>>(portal+'/citations/'+encodeURIComponent(id),{params:{period}})).data.data,
  items: async (filters: Lookup, offset = 0, limit = 30) =>
    (await http.get<ReportPage<Report>>(portal + '/items', { params: { ...filters, offset, limit } })).data,
  detail: async (itemId: string, period: string, asOf?: string) =>
    (await http.get<Envelope<Report>>(portal + '/items/' + encodeURIComponent(itemId), { params: { period, asOf } })).data.data,
  compare: async (leftId: string, rightId: string, period: string, rightPeriod: string, asOf?: string, rightAsOf?: string) =>
    (await http.post<Envelope<Comparison>>(portal + '/comparisons', { leftId, rightId, period, rightPeriod, asOf, rightAsOf })).data.data,
  feedback: async (versionId: string, reason: string, period: string) =>
    (await http.post<Envelope<Issue>>(portal + '/issues', { versionId, reason, period })).data.data,
  issues: async (offset = 0, issueId?:string) =>
    (await http.get<ReportPage<Issue>>(portal + '/issues', { params: { offset, limit: 30, issueId } })).data,
  reminders: async (reminders:Issue['status'], offset:number) =>
    (await http.get<ReportPage<IssueReminder>>(portal + '/issues', { params: { reminders, offset, limit: 20 } })).data,
}

export interface Decision { revision: number; actorId: number; action: string; note: string | null; recordedAt: string }
export type Action = 'submit' | 'approve' | 'reject' | 'publish' | 'withdraw'
export const reportAdmin = {
  detail: async (itemId: string, period: string) =>
    (await http.get<Envelope<Report>>(admin + '/items/' + encodeURIComponent(itemId), {params: {period}})).data.data,
  decisions: async (id: string) =>
    (await http.get<Envelope<Decision[]>>(versionPath(id) + '/decisions')).data.data,
  columns: async (departmentId: string, datasetId: string) =>
    (await http.get<Envelope<{ columnName: string; cnName: string | null }[]>>(admin + '/columns', { params: { departmentId, datasetId } })).data.data,
  versions: async (departmentId: string, offset = 0) =>
    (await http.get<ReportPage<AdminReport>>(admin + '/versions', { params: { departmentId, offset, limit: 30 } })).data,
  create: async (draft: ReportDraft, baseVersionId?: string) =>
    (await http.post<Envelope<AdminReport>>(admin + '/versions', { ...draft, baseVersionId })).data.data,
  edit: async (draft: ReportDraft, versionId: string, revision: number) =>
    (await http.put<Envelope<AdminReport>>(versionPath(versionId), { ...draft, revision })).data.data,
  transition: async (versionId: string, revision: number, action: Action, note: string) =>
    (await http.post<Envelope<AdminReport>>(versionPath(versionId) + '/transition', { revision, action, note })).data.data,
  issues: async (departmentId: string, offset = 0) =>
    (await http.get<ReportPage<Issue>>(admin + '/issues', { params: { departmentId, offset, limit: 30 } })).data,
  resolve: async (id: string, revision: number, resolution: string, versionId: string) =>
    (await http.post<Envelope<Issue>>(admin + '/issues/' + encodeURIComponent(id) + '/resolve',
      { revision, resolution, versionId })).data.data,
}

export function today() {
  const date = new Date()
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-')
}

function responseStatus(cause: unknown) {
  return isAxiosError(cause) ? (cause.response?.status ?? 0) : 0
}
export function isConflict(cause: unknown) { return responseStatus(cause) === 409 }
export function isUnavailable(cause: unknown) {
  return [401, 403, 404, 410].includes(responseStatus(cause))
}
export function reportError(cause: unknown) {
  const status = responseStatus(cause)
  const detail = isAxiosError(cause) ? cause.response?.data?.detail : undefined
  if (isUnavailable(cause)) return '当前授权或表项状态已变化，请刷新后重新检索。'
  if (status === 409) return typeof detail === 'string' ? detail : '版本冲突，请刷新后核对最新状态。'
  if (status === 422) return typeof detail === 'string' ? detail : '请核对必填项、长度和有效期。'
  return '服务暂时不可用，请稍后重试。'
}

export interface WorkspaceRequest {
  issueId?: string
  itemVersionId?: string
  topic?: string
  resumeOffset?: number
  originDatasetId?: string
  asOf?: string
  originItemId?: string
  originVersionId?: string
  period?: string
  itemId?: string
  datasetId?: string
  q?: string
}
