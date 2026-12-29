import { http } from './client'
import type { AssetOption, ContractDetails } from './metadataContracts'
import type { ProfileKey } from './guidance'

export const modes = {fields:'字段映射',snapshot:'期末快照',distinct:'去重计数',quarter_end:'季末快照'}
export interface PlanInput {
  datasetId:string; contractId:string; relationId:string; period:string; profile:ProfileKey
  mode:keyof typeof modes; fieldIds:string[]; targetFieldIds:string[]; metricFieldId?:string
}
export type SavedPlan = Pick<PlanInput,'period'|'mode'|'profile'> & {id:string;createdAt:string}
export interface Plan {
  id:string; status:'ready'|'blocked'; period:string; profile:ProfileKey; summary:string
  checks:{label:string;status:'passed'|'blocked'|'pending';detail:string}[]
  normalized?:boolean; sql?:string; sqlExecuted:boolean; expiresAt:string; request:PlanInput; receipt?:string; evidence:string[]
}
export interface ContractExplorer extends ContractDetails {
  lineage:(AssetOption & {direction:'upstream'|'downstream'; source:string})[]
}
export interface AssetList {data:AssetOption[]; total:number; nextOffset:number|null}
const contracts='/scoped/agent/contracts', plans='/scoped/agent/plans'
const url=(id:string)=>plans+'/'+encodeURIComponent(id)
export interface JointPlan {
  topology:'shared_source'|'chain'; sql:string; status:'ready'; sqlExecuted:false
  receipt:string; period:string; evidence:string[]; summary:string; expiresAt:string
}
export const planApi={
  compose:async(sources:{id:string;receipt:string}[],previewReceipt?:string)=>
    (await http.post<{data:JointPlan}>(plans+'/compose',{sources,previewReceipt})).data.data,
  catalog:async(period:string,q='',offset=0)=>
    (await http.get<AssetList>(contracts,{params:{period,q,offset,limit:50}})).data,
  explore:async(id:string,period:string)=>
    (await http.get<{data:ContractExplorer}>(contracts+'/'+encodeURIComponent(id),{params:{period}})).data.data,
  create:async(body:PlanInput)=>(await http.post<{data:Plan}>(plans,body)).data.data,
  recent:async()=>(await http.get<{data:SavedPlan[]}>(plans,{params:{limit:10}})).data.data,
  restore:async(id:string)=>(await http.get<{data:Plan}>(url(id))).data.data,
  copy:async(id:string,receipt:string)=>(await http.post<{data:Plan}>(url(id)+'/copy',{receipt})).data.data,
  repair:async(id:string,receipt:string)=>(await http.post<{data:Plan}>(url(id)+'/repair',{receipt,action:'normalize'})).data.data,
}
export function deliverable(row:Plan|undefined) {
  return !!row && row.status==='ready' && row.sqlExecuted===false && !!row.receipt && !!row.sql?.trim()
    && Date.parse(row.expiresAt)>Date.now() && !!row.checks.length && row.checks.every(c=>c.status==='passed')
}
export function sameBinding(a:PlanInput,b:PlanInput) {
  const keys=['datasetId','contractId','relationId','period','profile','mode'] as const
  return keys.every(key=>a[key]===b[key]) && (a.metricFieldId||'')===(b.metricFieldId||'')
    && JSON.stringify(a.fieldIds)===JSON.stringify(b.fieldIds)
    && JSON.stringify(a.targetFieldIds)===JSON.stringify(b.targetFieldIds)
}
