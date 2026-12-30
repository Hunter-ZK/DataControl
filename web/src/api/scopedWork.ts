import { http } from './client'

export type WorkKind = 'extraction' | 'sql_diff'
export type WorkBucket = 'all' | 'active' | 'todo' | 'done' | 'cancelled'
export type WorkAction = 'approve' | 'revise' | 'cancel' | 'retry'
export type WorkState = 'queued' | 'running' | 'awaiting_input' | 'awaiting_review' | 'completed' | 'failed' | 'cancelled' | 'stale'
export interface WorkSummary {
  id: string
  datasetId: string
  sourceTable?: string
  reportBinding?: {reportCode:string;position:string;name:string;version:number}
  question: string
  kind: WorkKind
  status: WorkState
  canCancel?: boolean
  updatedAt: string
  revision: number
  version: number
  attempt: number
}
export type WorkReminder = Pick<WorkSummary,'id'|'kind'|'status'|'revision'|'updatedAt'>
export interface WorkDetail extends WorkSummary {
  fields: string[]
  sqlBefore: string | null
  sqlAfter: string | null
  error: string | null
  itemId: string | null
  period: string | null
  events: { seq: number; status: WorkState; at: string; message: string }[]
  result: null | {
    summary: string
    reviewScope?: "fields_only"
    reviewChecklist?: {label: string; gap: string; reference: string}[]
    sqlExecuted: false
    evidence: string[]
    steps: string[]
    sql?: string
    differences: { stage: string; before: string; after: string }[]
    mappings: { field: string; name: string; type: string; unit: string }[]
  }
}

type Changes = { fields: string[] } | { sqlBefore: string; sqlAfter: string }
type NewWork = Changes & {
  question: string
  datasetId: string
  kind: WorkKind
  requestKey: string
  itemId?: string
  period?: string
}
type Decision = { action: WorkAction; version: number; requestKey: string; note?: string } & Partial<Changes>
type Envelope<T> = { code: string; data: T }
const base = '/scoped/work'
export const workApi = {
  reminders: async (offset:number) =>
    (await http.get<Envelope<WorkReminder[]>>(base, { params: { offset, limit: 21, reminders:true } })).data.data,
  list: async (offset = 0, bucket:WorkBucket='all', kind?:WorkKind) =>
    (await http.get<Envelope<WorkSummary[]> & {nextOffset:number|null}>(base,
      { params: { offset, bucket, kind, limit: 10 } })).data,
  detail: async (id: string) =>
    (await http.get<Envelope<WorkDetail>>(base + '/' + encodeURIComponent(id))).data.data,
  create: async (body: NewWork) =>
    (await http.post<Envelope<WorkDetail>>(base, body)).data.data,
  decide: async (id: string, body: Decision) =>
    (await http.post<Envelope<WorkDetail>>(base + '/' + encodeURIComponent(id) + '/decisions', body)).data.data,
}
