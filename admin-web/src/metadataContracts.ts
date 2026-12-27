import { http } from '@/api/client'
import type { AssetOption, ContractAsset, GrainContract, GrainDraft, JoinCandidate, JoinContract, JoinDraft } from '@/api/metadataContracts'

export interface Register {
  enabled:boolean; actorId:number; assets:AssetOption[]; asset:ContractAsset|null
  contract:GrainContract|null; history:(GrainContract|JoinContract)[]
  candidates:JoinCandidate[]; relations:JoinContract[]; target?:ContractAsset; targetContract?:GrainContract|null
}
export type Choice='approve'|'reject'|'revoke'
export function registry(tenantId:string,departmentId:string){
  const root='/admin/organization/tenants/'+encodeURIComponent(tenantId)+'/metadata-contracts/'+encodeURIComponent(departmentId)
  return {
    read:async(datasetId?:string,targetId?:string)=>(await http.get<{data:Register}>(root,
      {params:{datasetId:datasetId||undefined,targetId:targetId||undefined}})).data.data,
    propose:(row:GrainDraft,baseVersion:number)=>http.post(root+'/datasets',{...row,baseVersion}),
    join:(row:JoinDraft,baseVersion:number)=>http.post(root+'/joins',{...row,baseVersion}),
    template:(row:JoinDraft,baseVersion:number)=>http.post(root+'/templates',{...row,baseVersion}),
    decide:(ids:string[],action:Choice)=>http.post(root+'/decisions',{ids,action}),
  }
}
