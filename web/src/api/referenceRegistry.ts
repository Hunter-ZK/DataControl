import {http} from './client'
import type {CodeValue, ReferenceMode} from './assetReferences'
import type {NavigationRequest} from './portalNavigation'

export const names={standards:'数据标准',codes:'码表',definitions:'统计制度'} as const
export interface Coordinate {reportCode:string;itemCode:string}
export interface Clause {number:string;text:string;items?:Coordinate[]}
export interface ReferenceSpec {
  kind:ReferenceMode
  code:string
  name:string
  domain:string
  source:string
  scope:string
  definition:string
  validFrom:string
  validTo:string|null
  retirement:boolean
  reason:string
  dataType:string
  unit:string
  codeTable:string
  values:CodeValue[]
  clauses:Clause[]
}
export interface RegistryVersion {
  id:string
  version:number
  validFrom:string
  validTo:string|null
  retirement:boolean
  active:boolean
  publishedAt:string
}
export interface RecordSummary extends RegistryVersion {
  kind:ReferenceMode
  departmentId:string
  department:string
  name:string
  code:string
  domain:string
}
export interface AppliedField {
  datasetId:string;columnId:string;tableName:string;bizName:string;columnName:string;cnName?:string
  dataType:string;unit?:string;codeTable?:string
  differences:{attribute:string;expected:string;actual:string}[]
}
export interface RecordDetail extends RecordSummary {
  versions:RegistryVersion[]
  spec:ReferenceSpec
  dictionaryId?:string
  bindings?:{total:number;different:number;fields:AppliedField[]}
  previousVersion?:number
  previousValues?:CodeValue[]
  reports?: (Coordinate & {
    number:string;itemId:string;versionId:string;datasetId:string;position:string;name:string;topic:string
    version:number;citationMatches:boolean;underReview:boolean
  })[]
}
export interface RegistryPage {data:RecordSummary[];total:number;domains:string[]}
export interface RegistryRequest extends NavigationRequest {
  registry?:boolean
  registryId?:string
  registryDomain?:string
  registryArchive?:boolean
  registryMismatches?:boolean
  registryFieldOffset?:number
}
export function codeChanges(previous:CodeValue[], current:CodeValue[]){
  const label=(v:CodeValue)=>v.parentValue?v.name+' · 父级 '+v.parentValue:v.name
  const before=new Map(previous.map(v=>[v.value,label(v)]))
  const after=new Map(current.map(v=>[v.value,label(v)]))
  return [...new Set([...before.keys(),...after.keys()])]
    .filter(key=>before.get(key)!==after.get(key))
    .map(value=>({value,from:before.get(value),to:after.get(value),
      action:!before.has(value)?'新增':!after.has(value)?'移除':'改义'}))
}
const base='/scoped/registry'
export const pageSize=20
interface Query {period:string;asOf?:string;kind:ReferenceMode;departmentId?:string}
export const registryApi={
  list:async (filter:Query & {q:string;domain:string;archive:boolean},offset:number,signal:AbortSignal)=>
    (await http.get<RegistryPage>(base,{params:{...filter,offset,limit:pageSize},signal})).data,
  detail:async (id:string,{period,kind,asOf}:Query,mismatchOnly:boolean,offset:number,signal:AbortSignal)=>
    (await http.get<{data:RecordDetail}>(base+'/'+encodeURIComponent(id),
      {params:{period,kind,asOf,mismatchOnly,offset,limit:pageSize},signal})).data.data,
}
