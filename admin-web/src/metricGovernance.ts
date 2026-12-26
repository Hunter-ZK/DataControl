import { http } from '@/api/client'
import { isAxiosError } from 'axios'
import type { Metric, MetricResult } from '@/api/metricLibrary'

export const statuses = {
  DRAFT: '草稿', PENDING_REVIEW: '待审核', APPROVED: '待发布',
  PUBLISHED: '已发布', REJECTED: '已退回', WITHDRAWN: '已撤回',
}
export const actions = {
  submit: '送审', approve: '审核通过', reject: '退回', publish: '发布', withdraw: '撤回',
}
export type Action = keyof typeof actions
export type Result = Omit<MetricResult, 'bizName' | 'columnName' | 'tableName'>
export type Spec = Pick<Metric, 'code' | 'name' | 'systemCode' | 'topic' | 'kind' | 'definition' | 'unit' |
  'geography' | 'timeBehavior' | 'formula' | 'dependencies' | 'filters' | 'aggregation' |
  'nullPolicy' | 'sourceTitle' | 'sourceClause' | 'validFrom'> & { results: Result[] }
export interface Version extends Omit<Spec, 'results'> {
  departmentId: string
  id: string
  versionId: string
  version: number
  isLatest?: boolean
  revision: number
  status: keyof typeof statuses
  authorId: number
  reviewerId: number | null
  publisherId: number | null
  reviewNote: string
  results: MetricResult[]
}
export interface Asset {
  datasetId: string
  tableName: string
  bizName: string
  columns: {columnId: string; columnName: string; cnName: string}[]
}
interface Page<T> { data: T[]; total: number; systems?: string[] }

const path = '/admin/organization/metrics'
const versionPath = (row: Version) => path + '/' + encodeURIComponent(row.versionId)
export const limit = 50
export const governance = {
  list: async (departmentId: string, offset: number, signal: AbortSignal, filter:{q:string;systemCode:string;status:string}) =>
    (await http.get<Page<Version>>(path, {params:{departmentId, offset, limit, ...filter}, signal})).data,
  previous: async (row: Version, signal: AbortSignal) => {
    const params={ departmentId: row.departmentId, metricId: row.id, beforeVersion: row.version, status: 'PUBLISHED', limit: 1 }
    const page=(await http.get<Page<Version>>(path, {params,signal})).data
    return page.data.find(v=>v.id===row.id && v.departmentId===row.departmentId && v.status==='PUBLISHED' && v.version<row.version)
  },
  assets: async (departmentId: string, q: string, offset: number, signal: AbortSignal) =>
    (await http.get<Page<Asset>>(path + '/assets', {params:{departmentId, q, offset, limit}, signal})).data,
  create: async (departmentId: string, spec: Spec, baseVersionId?: string) =>
    (await http.post<{data:Version}>(path, {departmentId, spec, baseVersionId})).data.data,
  edit: async (row: Version, spec: Spec) =>
    (await http.put<{data:Version}>(versionPath(row), {revision:row.revision, spec})).data.data,
  act: async (row: Version, action: Action, note: string) =>
    (await http.post<{data:Version}>(versionPath(row) + '/actions', {revision:row.revision, action, note})).data.data,
}

export function errorText(cause: unknown) {
  const response = isAxiosError(cause) ? cause.response : undefined
  const detail = response?.data?.detail
  if (response?.status === 409 || response?.status === 422) {
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail) && typeof detail[0]?.msg === 'string')
      return detail[0].msg.replace(/^Value error, /, '')
    return response.status === 409 ? '版本或绑定已变化，请刷新后再试。' : '请检查指标口径和结果定位。'
  }
  return '未能确认操作结果，请刷新版本列表后核对。'
}
