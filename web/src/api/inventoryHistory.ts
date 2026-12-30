import { http } from './client'
import { pageSize, type OverviewRange } from './assetOverview'

export const selections = {
  events:'全部记录', opening:'期初在册', closing:'期末在册', registered:'新增登记', changed:'变更',
  retired:'下线', restored:'恢复上线', moved:'目录调类', inbound:'转入', outbound:'转出', assigned:'纳入授权', baseline:'基线登记'
}
export type Filter = keyof typeof selections
export interface HistorySelection {
  catalog?:string
  kind:Filter
  offset:number
  pointId?:string
}
type Counts=Record<Exclude<Filter,'moved'|'events'>|'openingFields'|'closingFields'|'revisions'|'balance',number>
export interface Ledger {
  totals:Counts
  groups:(Counts & {code:string;name:string})[]
  rows:{
    pointId:string|null;action:string;category:Filter;tableName:string|null;bizName:string|null
    catalog:string;previous:string|null;fieldCount:number|null;at:string
  }[]
  total:number
  at:string
  earliest:string|null
  missing:number
  incompleteOpening:number
  incompleteClosing:number
  drift:number
}
interface Diff {label:string;before:string;after:string}
interface Evidence {name:string;evidence:string;underReview:boolean}
export interface Snapshot {
  stamp:string;period:string;tableName:string;bizName:string;revision:number;action:string;category:Filter
  assetId:string|null;before:string|null;tableChanges:Diff[]
  fields:{
    name:string;cnName:string|null;state:'未变'|'在册'|'新增'|'移除'|'修改'
    changes:Diff[];facts:{label:string;value:string}[]
  }[]
  impact:null|{
    tables:{assetId:string;tableName:string;bizName:string;depth:number;columns:string[]}[]
    metrics:(Evidence & {id:string;code:string})[]
    reports:(Evidence & {itemId:string;versionId:string;reportCode:string;position:string})[]
    metricsEnabled:boolean
    truncated:boolean
  }
}
const path='/scoped/overview/history'
export async function ledger({from,to}:OverviewRange,{catalog,kind,offset}:HistorySelection,signal:AbortSignal){
  return (await http.get<{data:Ledger}>(path,{params:{from,to,catalog,kind,offset,limit:pageSize},signal})).data.data
}
export async function snapshot(id:string,period:string,signal:AbortSignal){
  return (await http.get<{data:Snapshot}>(path+'/'+encodeURIComponent(id),{params:{period},signal})).data.data
}
