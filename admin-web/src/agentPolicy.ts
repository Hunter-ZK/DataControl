import { http } from '@/api/client'

type Labels = Record<string, string>
export type Profile = {
  key:string; label:string; instruction:string; example:string; version:number
  focus:string; layout:string; exampleKey:string
}
export interface Version extends Profile {
  id:string; status:string; authorId:number; reviewerId:number|null; restoredFrom:number|null
}
export interface Settings {
  enabled:boolean; actorId:number; tools:Labels; levels:Labels; focus:Labels; layouts:Labels
  examples:Labels; profiles:Profile[]; history:Version[]
}
export type Classification = { datasetId:string; fieldId:string; level:string; revision:string|null }
export type Preview = {
  userId:number; departmentId:string; expiresAt:string|null; configured:string[]; revision:string|null
  effective:{tools:string[]; datasets:Labels; fields:Record<string,string[]>; revision:string}
  sources:{bindingId:string; role:string; permission:string}[]
  exceptions:{id:string; authorId:number; reviewerId:number|null; datasetId:string; fieldId:string; expiresAt:string; status:string}[]
}

export function policyApi(tenant:string) {
  const root = '/admin/organization/tenants/' + encodeURIComponent(tenant) + '/agent-policy'
  const dept = (id:string) => root + '/departments/' + encodeURIComponent(id)
  const member = (id:string, uid:number) => dept(id) + '/members/' + uid
  return {
    settings: async () => (await http.get<{data:Settings}>(root)).data.data,
    preview: async (id:string, uid:number) => (await http.get<{data:Preview}>(member(id,uid))).data.data,
    configure: (row:Preview, tools:string[], expiresAt:string|null) =>
      http.put(member(row.departmentId,row.userId), {tools,expiresAt,revision:row.revision}),
    list: async (id:string, datasetId='') =>
      (await http.get<{data:Classification[]}>(dept(id)+'/classifications',{params:{datasetId}})).data.data,
    classify: (id:string, row:Classification, level:string) => http.put(dept(id)+'/classifications',{...row,level}),
    request: (row:Preview, item:Classification, expiresAt:string) => http.post(member(row.departmentId,row.userId)+'/exceptions',
      {datasetId:item.datasetId,fieldId:item.fieldId,revision:item.revision,expiresAt}),
    decide: (row:Preview, id:string, action:string) =>
      http.post(member(row.departmentId,row.userId)+'/exceptions/'+encodeURIComponent(id),{action}),
    propose: (current:Profile, change:{restoreVersion:number}|{focus:string;layout:string;exampleKey:string}) =>
      http.post(root+'/profiles',{key:current.key,baseVersion:current.version,...change}),
    review: (id:string, action:string) => http.post(root+'/profiles/'+encodeURIComponent(id),{action}),
  }
}
