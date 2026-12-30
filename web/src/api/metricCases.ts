import { isAxiosError } from 'axios'
import { http } from './client'
import { behaviors, frequencies, type Metric, type MetricDecision, type MetricFrequency,
  type MetricResult, type TimeBehavior } from './metricLibrary'

export const statusLabels={PENDING:'待审核',APPROVED:'已核准',RETURNED:'已退回',RETIRED:'已停用'}
export const eventLabels={submit:'送审',approve:'核准',return:'退回',retire:'停用'}
export type CaseStatus=keyof typeof statusLabels
export interface CaseTarget {
  period:string
  timeBehavior:TimeBehavior
  frequency:MetricFrequency
  dimensions:string[]
  geography:string
  unit:string
}
type Candidate = Pick<Metric,'id'|'versionId'>
export interface CaseProposal {
  requestKey:string
  title:string
  scope:string
  rationale:string
  target:CaseTarget
  selected:Candidate & Omit<MetricDecision,'decision'|'reasons'>
  excluded:(Candidate & {reason:string})[]
  sourceId?:string
}
export interface CaseSummary {
  id:string
  title:string
  status:CaseStatus
  revision:number
  departmentId:string
  departmentName:string|null
  period:string
  target:CaseTarget
  method:'AGGREGATE'|'DIRECT'
  code:string|null
  name:string|null
  flags:string[]
  canUse:boolean
  canCompare:boolean
  mine:boolean
}
export interface CaseDetails extends CaseSummary {
  scope:string
  rationale:string
  sourceId:string|null
  metric:Metric|null
  candidates:Candidate[]
  cell:MetricResult|null
  rollup:string[]
  reasons:string[]
  excluded:{id:string;code:string;name:string;reason:string;changed:boolean;version:number;
    timeBehavior:TimeBehavior;definition:string;filters:string}[]
  events:{action:keyof typeof eventLabels;at:string;note:string}[]
}
export type CaseTemplate=Pick<CaseDetails,'id'|'title'|'scope'|'target'>
export interface CasePage {data:CaseSummary[]; nextOffset:number|null}
export const casePageSize=10
const path='/scoped/metric-cases'
export const caseApi={
  list:async(period:string, q:string, mine:boolean, offset:number, signal:AbortSignal)=>
    (await http.get<CasePage>(path,{params:{period,q,mine,offset,limit:casePageSize},signal})).data,
  detail:async(id:string, period:string, signal:AbortSignal)=>
    (await http.get<{data:CaseDetails}>(path+'/'+encodeURIComponent(id),{params:{period},signal})).data.data,
  submit:async(body:CaseProposal,signal:AbortSignal)=>
    (await http.post<{data:Pick<CaseSummary,'id'|'status'|'revision'>}>(path,body,{signal})).data.data,
}
export const targetLabel=(goal:CaseTarget)=>[behaviors[goal.timeBehavior],frequencies[goal.frequency]+'度',
  goal.dimensions.join(' × ')||'全部合计',goal.unit,goal.geography].join(' · ')
export function caseError(cause:unknown){
  const response=isAxiosError(cause)?cause.response:undefined
  if(response?.status===409||response?.status===422){
    if(typeof response.data?.detail==='string')return response.data.detail
    return '检查目标条件、说明长度及坐标后重试。'
  }
  if(response?.status===404||response?.status===403)return '案例或所在部门不可用，请刷新后核对当前权限与版本。'
  return '暂时无法确认结果，请刷新后重试。'
}
export function caseText(row:CaseDetails){
  const {metric,cell}=row
  if(!row.canUse || !cell || !metric || row.status!=='APPROVED' || row.flags.length || metric.underReview)
    throw new Error('不可复用')
  return [row.title+' · 复用方案', '目标统计日 '+row.period+' · 原审核统计日 '+row.target.period,
    targetLabel(row.target),row.scope, metric.name+' · '+metric.code+' v'+metric.version,
    cell.formCode+' · 表样 '+cell.formVersion+' · '+cell.itemCode+' · '+cell.position,
    cell.tableName+'.'+cell.columnName,cell.conditions,metric.filters,metric.aggregation,metric.nullPolicy,
    row.rollup.length?'按'+row.rollup.join('、')+'汇总，保留'+(row.target.dimensions.join('、')||'全部合计'):'保持原粒度',
    row.rationale,...row.reasons,...row.excluded.map(x=>'排除 '+x.name+' · '+x.reason),
    metric.sourceTitle+' · '+metric.sourceClause,'仅供元数据核对，实际批次和报表数值仍需另行验证。'].join('\n')
}
