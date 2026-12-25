import { http } from './client'

export type MetricKind = 'BASE' | 'DERIVED' | 'COMPOSITE'
export type MetricFrequency = 'DAY' | 'MONTH' | 'QUARTER' | 'YEAR'
type TimeBehavior = 'SNAPSHOT' | 'FLOW' | 'RATIO' | 'AVERAGE'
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
export interface MetricQuery {
  period: string
  q?: string
  kind?: MetricKind
  topic?: string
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
  list: async (filter: MetricQuery, offset: number, limit: number, signal: AbortSignal) =>
    (await http.get<MetricPage>(portal, {params: {...filter, offset, limit}, signal})).data,
  detail: async (id: string, period: string, signal: AbortSignal) =>
    (await http.get<{data: Metric}>(path(id), {params:{period}, signal})).data.data,
  assess: async (id: string, body: ReuseRequest, signal: AbortSignal) =>
    (await http.post<{data: MetricDecision[]}>(path(id) + '/assess', body, {signal})).data.data,
}
