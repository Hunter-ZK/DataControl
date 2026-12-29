import { http } from '@/api/client'

export type TicketStatus = 'OPEN' | 'ANSWERED' | 'CLOSED'
export type Filter = TicketStatus | 'ALL'
export type Ticket = {
  id:string
  kind:'table'|'field'|'metric'|'lineage'|'standard'|'code'
  targetId:string
  label:string
  departmentId:string
  departmentName?:string
  attribute:string
  description:string
  proposal:string
  status:TicketStatus
  revision:number
  updatedAt:string
  events:{ action:'submit'|'reply'|'reopen'|'close'; note:string; at:string }[]
  canReply:boolean
}

const path='/admin/organization/corrections'
const pageSize=20
export async function listCorrections(filter:Filter, offset:number) {
  const params={offset,limit:pageSize,...(filter==='ALL' ? {} : {status:filter})}
  const { data }=await http.get<{code:string;data:Ticket[];nextOffset:number|null}>(path,{params})
  if(data.code!=='OK' || !Array.isArray(data.data))throw new Error('CORRECTIONS_UNAVAILABLE')
  return data
}

export async function replyTo(row:Ticket, note:string) {
  const { data }=await http.post<{code:string;data:Ticket}>(
    path+'/'+encodeURIComponent(row.id)+'/reply',{revision:row.revision,note:note.trim()})
  if(data.code!=='OK' || data.data?.id!==row.id || data.data.status!=='ANSWERED')
    throw new Error('REPLY_UNCONFIRMED')
  return data.data
}
