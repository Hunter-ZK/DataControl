// Keep only typed references in the current workspace. Every preview, hand-off
// and export resolves them again via the same scoped APIs as the original tabs.
import { http } from './client'
import { permits, type GuidanceAnswer, type GuidanceStatus, type ProfileKey } from './guidance'
import { agentMetricApi, frequencies, resultKey, type MetricDecision, type ReuseRequest } from './metricLibrary'
import { planApi, deliverable, modes, sameBinding, type PlanInput } from './contractPlans'
import { fieldLabel, cardinalities } from './metadataContracts'
import { workApi } from './scopedWork'
import { containsSensitiveInput } from '@/utils/metadataInput'

export const sources = {report:'报送口径', metric:'指标复用', plan:'关联依据', work:'字段定位'}
export const verdicts = {DIRECT:'可直接复用', AGGREGATE:'需要汇总', REVIEW:'需要复核', REJECT:'不可复用'}
export type Reference = {id:string; period:string} & (
  | {kind:'report'; profile:ProfileKey; profileVersion?:number; revision:number; itemId:string; versionId:string}
  | {kind:'metric'; request:ReuseRequest; key:string; decision:MetricDecision['decision']}
  | {kind:'plan'; input:PlanInput; receipt:string}
  | {kind:'work'; version:number}
)
export interface SourceField {datasetId:string; columnId:string; columnName:string; itemId?:string}
export interface ReportBinding {itemId:string;versionId:string}
export interface Section {
  title:string
  facts:string[]
  gaps:string[]
  report?:ReportBinding
  field?:SourceField
  expires?:number
}
function ensure(valid:unknown): asserts valid {
  if(!valid)throw Error('依据已变化')
}

export async function resolveReference(ref:Reference, day:string, status:GuidanceStatus, signal:AbortSignal):Promise<Section> {
  ensure(status.v2 && day && day===ref.period)
  const technical=permits(status,'technical')
  if(ref.kind==='work'){
    ensure(status.work && permits(status,'task') && technical)
    const task=await workApi.detail(ref.id)
    const result=task.result
    ensure(task.id===ref.id && task.version===ref.version && task.kind==='extraction' && task.status==='completed'
      && (!task.period || task.period===day) && result?.sqlExecuted===false && result.reviewScope==='fields_only')
    return {title:'字段定位 · 本人已复核第 '+task.revision+' 版',
      facts:[task.period?'已绑定当期报送表项':'独立字段定位，未绑定统计日',...result.mappings.map(m=>[m.field,m.name,m.type,m.unit].filter(Boolean).join(' · ')),
        ...result.evidence],
      gaps:result.reviewChecklist?.length ? result.reviewChecklist.map(c=>c.label+' · '+c.gap+(c.reference?' · 参考 '+c.reference:''))
        : ['度量、日期、单位、过滤、去重、汇总与空值规则待核对。']}
  }
  ensure(status.available && permits(status,'guidance'))
  if(ref.kind==='report'){
    const row=(await http.get<{data:GuidanceAnswer}>('/scoped/guidance/'+encodeURIComponent(ref.id),
      {params:{profile:ref.profile},signal})).data.data
    const item=row.evidence[0]
    ensure(row.id===ref.id && row.revision===ref.revision && row.state==='ready' && row.period===day
      && row.rightPeriod===day && row.evidence.length===1 && !item.underReview && item.itemId===ref.itemId
      && item.versionId===ref.versionId && !row.assumptions?.some(a=>a.label==='资料截止日')
      && row.perspective?.key===ref.profile && row.perspective?.version===ref.profileVersion)
    const field=technical && item.tableName && item.columnName && item.datasetId && item.columnId
      ? {datasetId:item.datasetId,columnId:item.columnId,columnName:item.columnName,itemId:item.itemId} : undefined
    return {title:[item.name,item.reportCode,item.itemCode,'v'+item.version].join(' · '),field,
      facts:[item.definition,[item.sourceTitle,item.sourceClause].join(' '),
        [item.geography,item.grain,item.unit].filter(Boolean).join(' · '),
        ...[item.aggregation,item.filters,item.nullPolicy,item.reconciliation].filter(Boolean),
        field ? '来源字段 '+item.tableName+'.'+item.columnName : '',item.citation].filter((x):x is string=>!!x),
      gaps:field?[]:['来源字段需另行核对。']}
  }
  if(ref.kind==='metric'){
    const request=ref.request
    ensure(permits(status,'metric') && request.period===day
      && !containsSensitiveInput(request.geography, request.unit, ...request.dimensions))
    const metric=await agentMetricApi.detail(ref.id,day,signal)
    ensure(metric.id===ref.id && metric.versionId===request.versionId && !metric.underReview)
    const matches=metric.results.filter(x=>resultKey(x)===ref.key)
    ensure(matches.length===1)
    const result=matches[0]
    const decisions=await agentMetricApi.assess(ref.id,request,signal)
    const verdict=decisions.filter(x=>resultKey(x)===ref.key)
    ensure(verdict.length===1 && verdict[0].decision===ref.decision && Object.prototype.hasOwnProperty.call(verdicts,ref.decision))
    const usable=ref.decision==='DIRECT'||ref.decision==='AGGREGATE'
    const field=usable && technical && result.tableName && result.columnName && result.datasetId && result.columnId
      ? {datasetId:result.datasetId,columnId:result.columnId,columnName:result.columnName} : undefined
    // The reported source can differ from the ADS coordinate. Only bind a
    // uniquely approved form reference, never infer one from the table name.
    const position=(v:string)=>v.toUpperCase().replace(/^([A-Z]+)0*([1-9][0-9]*)$/, '$1$2')
    const refs=metric.references.filter(x=>x.reportCode.toLowerCase()===result.formCode.toLowerCase()
      && x.itemCode.toLowerCase()===result.itemCode.toLowerCase() && x.formVersion===result.formVersion
      && position(x.position)===position(result.position))
    const report=refs.length===1?{itemId:refs[0].itemId,versionId:refs[0].versionId}:undefined
    return {report,title:[metric.name,metric.code,'v'+metric.version,verdicts[ref.decision]].join(' · '),field,
      facts:['需求 · '+[frequencies[request.frequency],request.dimensions.join(' × ')||'全部合计',request.unit,request.geography].join(' · '),
        metric.definition,[metric.sourceTitle,metric.sourceClause].join(' '),
        metric.filters && '适用范围 · '+metric.filters,metric.aggregation && '汇总方式 · '+metric.aggregation,
        '报表位置 · '+[result.formCode,result.formVersion,result.itemCode,result.position].join(' · '),
        '登记粒度 · '+[frequencies[result.frequency],result.dimensions.join(' × ')||'全部合计',metric.unit,metric.geography].join(' · '),
        field ? '结果字段 '+result.tableName+'.'+result.columnName : '',
        field && result.conditions ? '定位条件 · '+result.conditions : '',...verdict[0].reasons].filter(Boolean),
      gaps:!usable ? ['当前结果不能直接用于取数，请核对替代口径。'] :
        ref.decision==='AGGREGATE'?['需按已登记的可加维度汇总，核对重复计量风险。']:[]}
  }
  ensure(technical && status.contracts && status.associationPlans &&
    ['lineage','draft','sql_generate','sql_validate'].every(k=>permits(status,k)) && ref.input.period===day)
  const [plan,view]=await Promise.all([planApi.restore(ref.id),planApi.explore(ref.input.datasetId,day)])
  const relation=view.relations.find(edge=>edge.id===ref.input.relationId)
  ensure(plan.id===ref.id && deliverable(plan) && plan.period===day && plan.profile===ref.input.profile
    && plan.receipt===ref.receipt && sameBinding(plan.request,ref.input) && view.asset.datasetId===ref.input.datasetId
    && view.contract?.id===ref.input.contractId && view.contract.status==='approved'
    && relation?.status==='approved' && relation.targetContract?.status==='approved')
  return {title:[modes[plan.request.mode],view.asset.tableName+' → '+relation.target.tableName].join(' · '),
    expires:Date.parse(plan.expiresAt),
    facts:[cardinalities[relation.cardinality]+' · 保留左表 · 同日对齐 · 空值不匹配',
      ...relation.pairs.map(pair=>fieldLabel(view.asset,pair.left)+' = '+fieldLabel(relation.target,pair.right)+' · '+pair.role),
      ...plan.evidence],
    gaps:['仅核验该条关联。唯一性来自登记声明，实际重复率与匹配率待核对。']}
}

export function specification(day:string, note:string, sections:Section[]) {
  ensure(sections.length && !containsSensitiveInput(note) && sections.every(s=>s.expires===undefined || s.expires>Date.now()))
  return ['取数需求单 · 待复核','统计日 '+day,'需求描述（本人填写） '+(note.trim()||'未填写'),
    '仅依据本次核验可见的元数据。未读取业务数据，未执行 SQL。','',
    ...sections.flatMap((s,i)=>[(i+1)+'. '+s.title,...s.facts.map(x=>'  '+x),...s.gaps.map(x=>'  待核对 · '+x),'']),
    '交付前待核对','各项依据独立复核，尚未验证跨表、跨指标或跨步骤的一致性。',
    '请确认统计范围、过滤条件、去重、汇总、空值规则、数据批次与勾稽关系。'].join('\n')
}
