import type { IssueReminder } from './scopedReports'
import type { WorkReminder } from './scopedWork'

// Never put a task payload, SQL, a ticket reason or a search term into
// notification labels or history. Reopen by id and recheck on the server.
export interface AttentionItem {
  key: string
  title: string
  hint: string
  tag: string
  tone: 'amber'|'blue'|'green'
  updatedAt: string
  page: 'work'|'home'
  context: {issueId:string} | {workId:string}
}
const workTags = {
  awaiting_input: '待补充', awaiting_review: '待复核', failed: '未完成', stale: '需更新',
} as const
function ticket(row:IssueReminder):AttentionItem {
  const resolved=row.status==='RESOLVED'
  const tag=resolved ? row.stage==='EXPLAINED'?'已说明':row.stage==='CORRECTED'?'已更正':'已解决'
    : row.stage==='ESCALATED'?'已转主管':row.stage==='OBJECTED'?'异议复核':'纠错中'
  return {key:'issue-'+row.id, title:row.name,tag,tone:resolved?'green':'amber',updatedAt:row.updatedAt,
    hint:row.period+' · '+(resolved?'查看工单处理结果':'查看工单进度'), page:'home',context:{issueId:row.id}}
}
export function outcomes(tickets:IssueReminder[]){
  return tickets.filter(row=>row.status==='RESOLVED').map(ticket)
}
export function attentionItems(work:WorkReminder[], tickets:IssueReminder[]):AttentionItem[]{
  const pending=tickets.filter(row=>row.status==='OPEN').map(ticket)
  for(const row of work){
    if(!Object.prototype.hasOwnProperty.call(workTags,row.status))continue
    const tag=workTags[row.status as keyof typeof workTags]
    pending.push({key:'work-'+row.id, title:row.kind==='sql_diff'?'SQL 差异核对':'取数草案',updatedAt:row.updatedAt,
      tag,tone:row.status==='awaiting_review'?'blue':'amber',page:'work',context:{workId:row.id},
      hint:'第 '+row.revision+' 版 · '+new Date(row.updatedAt).toLocaleDateString('zh-CN')+' 更新'})
  }
  return pending.sort((l,r)=>Date.parse(r.updatedAt)-Date.parse(l.updatedAt))
}
