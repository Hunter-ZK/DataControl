import type { Issue } from './scopedReports'
import type { WorkSummary } from './scopedWork'

// Summarise the most recent authorised page only. Never put a task payload,
// SQL, a ticket reason or a search term into notification labels or history.
export interface AttentionItem {
  key: string
  title: string
  hint: string
  tag: string
  tone: 'amber'|'blue'|'green'
  page: 'work'|'reports'
  context: {itemId:string;period:string} | {workId:string}
}
const workTags = {
  awaiting_input: '待补充', awaiting_review: '待复核', failed: '未完成', stale: '需更新',
} as const
export function attentionItems(work:WorkSummary[], tickets:Issue[]):AttentionItem[]{
  const pending:AttentionItem[]=[]
  for(const row of tickets){
    if(row.status!=='OPEN')continue
    pending.push({key:'issue-'+row.id, title:row.name,tag:'纠错中',tone:'amber',hint:row.period+' · 查看当期表项',
      page:'reports',context:{itemId:row.itemId,period:row.period}})
  }
  for(const row of work){
    if(!Object.prototype.hasOwnProperty.call(workTags,row.status))continue
    const tag=workTags[row.status as keyof typeof workTags]
    pending.push({key:'work-'+row.id, title:row.kind==='sql_diff'?'SQL 差异核对':'取数草案',
      tag,tone:row.status==='awaiting_review'?'blue':'amber',page:'work',context:{workId:row.id},
      hint:'第 '+row.revision+' 版 · '+new Date(row.updatedAt).toLocaleDateString('zh-CN')+' 更新'})
  }
  return pending
}
