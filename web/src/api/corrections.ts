import type { InjectionKey, Ref } from 'vue'
import { http } from './client'

export const enabledKey: InjectionKey<Readonly<Ref<boolean>>> = Symbol('scopedCorrections')
export const labels={table:'数据表',field:'字段',metric:'指标',lineage:'血缘',standard:'标准',code:'码表'}
export const states={OPEN:'待答复',ANSWERED:'待我确认',CLOSED:'已关闭'}
export const actions={submit:'提交',reply:'维护员答复',reopen:'提出异议',close:'确认关闭'}
export type Kind=keyof typeof labels
export type State=keyof typeof states
export interface Target {
  kind:Kind;targetId:string;departmentId?:string;period?:string;versionId?:string
}
export interface Ticket extends Target {
  id:string;label:string;description:string;proposal:string;attribute:string;departmentName?:string
  revision:number;updatedAt:string;status:State
  events:{at:string; action:keyof typeof actions; note:string}[]
}
const route='/scoped/corrections'
export const corrections={
  submit:async(value:Target & {attribute:string;description:string;proposal:string})=>
    (await http.post<{data:Ticket}>(route,value)).data.data,
  mine:async(status:State|'',offset=0,limit=10)=>
    (await http.get<{data:Ticket[];nextOffset:number|null}>(route,{params:{status:status||undefined,offset,limit}})).data,
  decide:async(row:Ticket,action:'close'|'reopen',note='')=>
    (await http.post<{data:Ticket}>(route+'/'+encodeURIComponent(row.id)+'/decision',
      {revision:row.revision,action,note})).data.data,
}
