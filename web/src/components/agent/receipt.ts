import { inject, provide, type InjectionKey } from 'vue'
import { ElMessage } from 'element-plus'
import { agentApi, type BoundAssetRef } from '@/api/client'
import type { AgentConversation, AgentMessage, ContextAsset } from './types'

export function boundTable(asset?: ContextAsset | null): BoundAssetRef[] {
  if(!asset?.assetId)return []
  const {assetId,period,asOf,versionId}=asset
  return [{type:'TABLE',id:assetId,period,asOf,versionId}]
}

// The server decides visibility and validates final SQL. The rendering guard also
// rejects incomplete receipts on older, interrupted or inconsistent responses.
export function safeMessage(item: AgentMessage): AgentMessage {
  if(item.role!=='assistant')return item
  const trust=item.evidence?.sqlTrust
  const blocked=item.sql && (item.validationState!=='passed' || !item.validation?.valid ||
    item.validation.issues?.some(i=>i.blocking===true) || trust?.executionPerformed || trust?.finalTextMismatch)
  if(blocked)return {role:'assistant',text:'SQL 尚未通过本轮静态校验，已暂停展示。请核对口径或重新提交。'}
  const events=item.events?.filter(e=>e.type==='tool_call' || e.type==='tool_result')
    .map(({type,callId,tool,status})=>({type,callId,tool,status}))
  return {...item,events}
}
export function cleanHistory(rows:AgentConversation[]) {
  return rows.map(row=>({...row,sessionId:null,messages:row.messages.map(safeMessage)}))
}
export function sameDelivery(left:AgentMessage,right:AgentMessage) {
  const comparable=(row:AgentMessage)=>JSON.stringify([row.role,row.text,row.summary,row.sql,row.validationState,
    row.validation,row.evidence,row.events,row.clarification])
  return left.role==='assistant' && comparable(left)===comparable(right)
}

type Check=(message:AgentMessage)=>Promise<boolean>
const receiptKey:InjectionKey<Check>=Symbol('agentReceipt')
export function provideReceiptCheck(
  identity:()=>string|null|undefined,
  messages:()=>AgentMessage[],
  clear:()=>void,
  strict:()=>boolean,
) {
  const check:Check=async item=>{
    const id=identity()
    const index=messages().indexOf(item)
    const current=()=>identity()===id && messages()[index]===item
    if(id && index>=0) {
      try {
        const row=(await agentApi.conversations()).find(c=>c.id===id)
        if(!current())return false
        // The server retains a bounded suffix. Match from the end, including the
        // preceding user turn, so a later response cannot validate an old one.
        const remoteIndex=(row?.messages.length || 0)+index-messages().length
        const remote=row?.messages[remoteIndex] as AgentMessage|undefined
        const request=row?.messages[remoteIndex-1]
        if(remote && request?.role==='user' && messages()[index-1]?.text===request.text &&
           sameDelivery(item,strict()?safeMessage(remote):remote))return true
      } catch { /* A failed recheck cannot fall back to the browser's cached text. */ }
    }
    if(current()) {
      clear()
      ElMessage.warning('授权、内容或版本未能确认，已关闭原结果。请重新打开会话。')
    }
    return false
  }
  provide(receiptKey,check)
  return check
}
export const useReceiptCheck=()=>inject(receiptKey,async()=>false)
