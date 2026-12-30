import type { WorkDetail } from '@/api/scopedWork'

/** Serialize only the fresh response from the task owner’s scoped endpoint. */
export function renderWorkArtifact(prior:WorkDetail, fresh:WorkDetail, download:boolean) {
  const result=fresh.result
  if(!prior.result || prior.result.sqlExecuted!==false || !result || result.sqlExecuted!==false ||
    fresh.id!==prior.id || fresh.version!==prior.version || fresh.revision!==prior.revision ||
    fresh.status!==prior.status || fresh.kind!==prior.kind || fresh.datasetId!==prior.datasetId ||
    (fresh.status!=='completed' && (download||fresh.status!=='awaiting_review')))throw Error('任务已变化')
  const fields=fresh.kind==='extraction'
  const lines=[
    (fields?'字段定位核对单':'SQL 结构差异核对单')+' · '+(fresh.status==='completed'?'本人已复核':'草案 · 待本人复核'),
    fresh.question,'第 '+fresh.revision+' 版 · 更新于 '+new Date(fresh.updatedAt).toLocaleString('zh-CN',{hour12:false}),
    '来源表 · '+(fresh.sourceTable || '以授权依据为准'),
    fresh.period?'统计日 · '+fresh.period:'独立选表，未绑定报送统计日',
  ]
  const form=fresh.reportBinding
  if(form)lines.push('报表项 · '+[form.reportCode,form.position,form.name,'v'+form.version].join(' · '))
  lines.push('仅依据元数据，未读取业务明细，未执行 SQL。','','核对结论',result.summary)
  if(fields){
    if(result.reviewScope!=='fields_only')throw Error('复核范围无效')
    lines.push('仅核对字段定位，不具备取数条件。')
  }else{
    lines.push('仅核对语句结构差异，结果是否等价仍需验证。','','差异位置')
    if(!result.differences.length)lines.push('未发现支持范围内的结构差异。')
    for(const d of result.differences)lines.push(d.stage+' · '+d.before+' → '+d.after)
  }
  if(result.mappings.length)lines.push('',fields?'字段映射':'涉及字段',
    ...result.mappings.map(f=>[f.field,f.name,f.type,f.unit||'单位未登记'].join(' · ')))
  if(fields){
    lines.push('','取数前待核对')
    if(result.reviewChecklist?.length)lines.push(...result.reviewChecklist.map(c=>c.label+' · '+c.gap+
      (c.reference?' · 口径参考 '+c.reference:'')))
    else lines.push('度量、日期、单位、过滤、去重、汇总与空值规则均待确认。')
    if(result.sql)lines.push('','单表投影草案 · 未执行',result.sql)
  }
  lines.push('','复核要点',...result.steps,'','依据',...result.evidence)
  return lines.join('\n')
}
