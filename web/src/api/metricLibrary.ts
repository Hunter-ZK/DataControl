import { http } from './client'

export type MetricKind = 'BASE' | 'DERIVED' | 'COMPOSITE'
export type MetricFrequency = 'DAY' | 'MONTH' | 'QUARTER' | 'YEAR'
export type TimeBehavior = 'SNAPSHOT' | 'FLOW' | 'RATIO' | 'AVERAGE'
export const metricKinds: Record<MetricKind, string> = {
  BASE: '基础指标', DERIVED: '派生指标', COMPOSITE: '复合指标',
}
export const frequencies: Record<MetricFrequency, string> = {
  DAY: '日', MONTH: '月', QUARTER: '季', YEAR: '年',
}
export const behaviors: Record<TimeBehavior, string> = {
  SNAPSHOT: '时点值', FLOW: '期间发生额', RATIO: '比率', AVERAGE: '平均值',
}
interface FixedCell {
  datasetId: string
  columnId: string
  formCode: string
  itemCode: string
  position: string
  formVersion: string
}
export interface MetricResult extends FixedCell {
  tableName: string
  columnName: string
  bizName: string
  frequency: MetricFrequency
  dimensions: string[]
  additiveDimensions: string[]
  conditions: string
}
export interface MetricRef {
  itemId: string
  versionId: string
  reportCode: string
  itemCode: string
  formVersion: string
  position: string
  reportName: string
  datasetId: string
}
interface RelatedMetric { id: string; code: string; name: string }
export interface Metric extends RelatedMetric {
  uses?: number
  views?: number
  systemCode?: string
  systemName?: string
  departmentName?: string
  departmentId?: string
  matchReasons?: string[]
  versionId: string
  version: number
  topic: string
  kind: MetricKind
  definition: string
  unit: string
  geography: string
  timeBehavior: TimeBehavior
  formula: string
  dependencies: string[]
  filters: string
  aggregation: string
  nullPolicy: string
  sourceTitle: string
  sourceClause: string
  validFrom: string
  validTo: string | null
  results: MetricResult[]
  references: MetricRef[]
  inputs: RelatedMetric[]
  dependents: RelatedMetric[]
  underReview: boolean
  blockedReasons: string[]
}
export type Usage = 'COPY'|'COMPARE'|'LOCATE'
export type ActivitySort = 'uses'|'usesAsc'|'views'|'viewsAsc'
export interface MetricQuery {
  days?: MetricDays
  usage?: Usage
  sort?: ActivitySort
  period: string
  q?: string
  kind?: MetricKind
  topic?: string
  systemCode?: string
  frequency?: MetricFrequency
  timeBehavior?: TimeBehavior
  hasResult?: 'yes' | 'no'
}
export type MetricView = 'search' | 'rankings' | 'recent' | 'cases'
export type MetricDays = 7 | 30
export interface MetricSystem {
  code: string
  name: string
  count: number
  topics: {name: string; count: number}[]
}
export interface MetricSummary extends RelatedMetric {
  topic: string
  systemCode: string
  systemName: string
  kind: MetricKind
  views: number
  visitors: number
  lastViewedAt: string | null
}
export interface MetricDiscovery {
  activity?: {day:string;uses:number;views:number}[]
  kinds?: Partial<Record<MetricKind,number>>
  systems: MetricSystem[]
  total: number
  withResults: number
  rankings: MetricSummary[]
  recent: MetricSummary[]
  days: MetricDays
}
export interface MetricVersion {
  versionId: string
  version: number
  name: string
  topic: string
  systemCode: string
  systemName: string
  effectiveFrom: string
  effectiveTo: string | null
  filters?: string
  definition: string
  grain: string
  unit: string
}
export interface MetricPage {
  data: Metric[]
  total: number
  topics: string[]
  nextOffset: number | null
}
export interface ReuseRequest {
  period: string
  versionId: string
  frequency: MetricFrequency
  dimensions: string[]
  geography: string
  unit: string
}
export interface MetricDecision extends FixedCell {
  decision: 'DIRECT' | 'AGGREGATE' | 'REJECT' | 'REVIEW'
  reasons: string[]
}
export function resultKey(cell: FixedCell) {
  return JSON.stringify([cell.datasetId, cell.columnId, cell.formCode, cell.itemCode, cell.formVersion, cell.position])
}
const portal = '/scoped/metrics'
const path = (id: string) => portal + '/' + encodeURIComponent(id)
export const metricApi = {
  discovery: async (period: string, days: MetricDays, systemCode: string | undefined, signal: AbortSignal, usage?: Usage) =>
    (await http.get<{data: MetricDiscovery}>(portal + '/discovery', {params:{period, days, systemCode, usage}, signal})).data.data,
  history: async (id: string, period: string, signal: AbortSignal) =>
    (await http.get<{data: MetricVersion[]}>(path(id) + '/history', {params:{period}, signal})).data.data,
  recordUsage: async (id:string,period:string,versionId:string,action:Usage) =>
    http.post(path(id) + '/usage',{period,versionId,action}),
  recordView: async (id: string, period: string, versionId: string, signal: AbortSignal) =>
    http.post(path(id) + '/views', {period, versionId}, {signal}),
  list: async (filter: MetricQuery, offset: number, limit: number, signal: AbortSignal) =>
    (await http.get<MetricPage>(portal, {params: {...filter, offset, limit}, signal})).data,
  detail: async (id: string, period: string, signal: AbortSignal) =>
    (await http.get<{data: Metric}>(path(id), {params:{period}, signal})).data.data,
  assess: async (id: string, body: ReuseRequest, signal: AbortSignal) =>
    (await http.post<{data: MetricDecision[]}>(path(id) + '/assess', body, {signal})).data.data,
}

// Deliberately distinct from catalog access. Never retry an Agent denial via the public catalog.
const agentBase = '/scoped/agent/metrics'
const agentPath = (id: string) => agentBase + '/' + encodeURIComponent(id)
export const agentMetricApi: Pick<typeof metricApi,'list'|'detail'|'assess'> = {
  list: async (filter, offset, limit, signal) =>
    (await http.get<MetricPage>(agentBase, {params: {...filter, offset, limit}, signal})).data,
  detail: async (id, period, signal) =>
    (await http.get<{data: Metric}>(agentPath(id), {params:{period}, signal})).data.data,
  assess: async (id, body, signal) =>
    (await http.post<{data: MetricDecision[]}>(agentPath(id) + '/assess', body, {signal})).data.data,
}

// Explanatory guidance only. The registry decides whether each result is reusable.
export const useNotes: Record<TimeBehavior,string> = {
  SNAPSHOT: '时点数不能跨期相加',
  FLOW: '合并前排查累计值与期间重叠',
  RATIO: '合并时用分子、分母重算',
  AVERAGE: '合并前核对权重和统计范围',
}
