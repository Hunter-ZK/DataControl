import type { FieldKind, ScopedColumn, ScopedDatasetDetail } from '@/api/client'
import { formatsFor, validDay, type DateFormat, type ScopedDraftOptions } from './scopedSqlDraft'

export const kindLabels: Record<FieldKind,string> = {
  dimension:'维度', measure:'指标（度量）', identifier:'业务标识', time:'时间',
  attribute:'描述属性', technical:'技术', unknown:'待归类',
}
export const kindHints: Record<FieldKind,string> = {
  dimension:'用于分组、筛选或关联，例如机构代码、合同期限档次。数字编码也不能直接求和。',
  measure:'描述业务的数量或金额。能否加总取决于粒度、单位与时间口径。',
  identifier:'标识一条业务记录或对象，可用于定位或按口径去重。',
  time:'表示业务发生、统计归属或生效时间。仅登记为统计日期的列参与统计日筛选。',
  attribute:'补充说明对象特征，例如名称或备注。',
  technical:'用于分区、装载或版本管理。分区值由已登记规则推导。',
  unknown:'未核准该字段的业务分类。请按数据字典核实。',
}
export function usageLabels(c:ScopedColumn) {
  const fmt = c.dateFormat === 'manual' ? '非日期分区' : c.dateFormat || '格式待确认'
  return [c.businessKey && '业务键', c.snapshotMeasure && '时点值 · 不跨期求和',
    c.isBusinessDate && '统计日期 '+fmt, c.partitionOrder && '分区 '+c.partitionOrder+' · '+fmt].filter(Boolean)
}
export function fieldGroups(cols:ScopedColumn[]) {
  const buckets = new Map<string,number>()
  for(const col of cols){
    const key=col.fieldKind || 'unknown'
    buckets.set(key,(buckets.get(key)||0)+1)
  }
  return Object.entries(kindLabels).map(([key,label])=>({key,label,count:buckets.get(key)||0})).filter(g=>g.count)
}
export function normalizeDay(value:string) {
  const day=value.trim().replace(/^(\d{4})(\d{2})(\d{2})$/,'$1-$2-$3')
  return validDay(day) ? day : ''
}
// Isolate only legacy literal names with embedded % or hyphen. Never quote arbitrary text.
export function legacyName(c:ScopedColumn) {
  return /^[A-Za-z_]\w*(?:[%\-]\w+)+$/.test(c.columnName)
}

export function dateBindings(row:ScopedDatasetDetail, input:string) {
  const profile=row.queryProfile
  const business=row.columns.filter(c=>c.isBusinessDate)
  const parts=row.columns.filter(c=>c.partitionOrder!=null).sort((a,b)=>a.partitionOrder!-b.partitionOrder!)
  const day=normalizeDay(input)
  const blocked=(warning:string)=>({warning,options:{} as ScopedDraftOptions})
  if(profile?.state==='withdrawn' || profile?.state==='stale')return blocked('字段定义已撤回或与表结构不一致，请重新核准。')
  if(profile?.state==='missing')return blocked('尚未核准统计日期和分区定义，仅预览字段结构。')
  if(input && !day)return blocked('请填写有效的统计日，例如 20261231 或 2026-12-31。')
  if(profile?.partitionState==='unknown')return blocked('分区规则尚未核准，仅预览字段结构。')
  if(business.length>1 || parts.some((c,i)=>c.partitionOrder!==i+1)
      || (!parts.length && (profile?.requiredPartition || profile?.partitionState==='ordered')))
    return blocked('日期或分区登记不完整，请核实字段及顺序。')
  if(!parts.length && !business.length){
    if(input && profile)return blocked('未登记统计日期或日期分区，无法按统计日筛选。')
    return {warning:'',options:{} as ScopedDraftOptions}
  }
  if(!profile || !['approved','demo'].includes(profile.state))return blocked('缺少已核准的日期定义。')
  const offset=profile.partitionDayOffset || 0
  if(!Number.isInteger(offset)||Math.abs(offset)>31||(offset && parts.includes(business[0])))
    return blocked('分区偏移与统计日期定义冲突。')
  for(const c of [...business,...parts]){
    if(legacyName(c))return blocked('日期或分区列名不支持安全引用。')
    if(c.dateFormat==='manual')return blocked('含非日期分区，无法由统计日决定取值，请复核分区规则。')
    if(!formatsFor(c).includes(c.dateFormat as DateFormat))return blocked('日期或分区格式缺失，或与存储类型不匹配。')
  }
  if(!day)return blocked('输入统计日后自动补齐条件，当前仅预览字段结构。')
  if((profile.validFrom && day<profile.validFrom)||(profile.validTo && day>=profile.validTo))
    return blocked('统计日不在当前核准版本的有效期内，请核实适用版本。')
  const partitionDate=new Date(day+'T00:00:00Z')
  partitionDate.setUTCDate(partitionDate.getUTCDate()+offset)
  const partitionDay=partitionDate.toISOString().slice(0,10)
  if(!validDay(partitionDay))return blocked('分区日期超出允许范围。')
  const binding=(c:ScopedColumn)=>({fieldId:c.assetId,format:c.dateFormat as DateFormat})
  const options:ScopedDraftOptions={day,businessDate:business[0] && binding(business[0]),
    partitions:parts.filter(c=>!c.isBusinessDate).map(c=>({...binding(c),day:partitionDay}))}
  return {warning:'',options}
}
