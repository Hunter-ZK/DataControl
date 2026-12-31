import {http} from '@/api/client'
import type {CodeValue, ReferenceMode} from '@/api/assetReferences'
import type {ReferenceSpec} from '@/api/referenceRegistry'
import {today} from '@/api/scopedReports'

export const statuses = {
  DRAFT:'草稿', PENDING_REVIEW:'待复核', APPROVED:'待发布', REJECTED:'已退回', PUBLISHED:'已发布',
}
export const steps = {submit:'送审', approve:'复核通过', reject:'退回', publish:'发布'}
export type Step = keyof typeof steps
export interface Version {
  id:string
  departmentId:string
  version:number
  revision:number
  status:keyof typeof statuses
  latest?:boolean
  spec:ReferenceSpec
  authorId:number
  reviewerId:number|null
  publisherId:number|null
  reviewNote:string
  events:{revision:number;action:Step|'edit'|'create';actor:number;note:string;at:string}[]
}

const base='/admin/organization/registry'
const path=(row:Version)=>base+'/'+encodeURIComponent(row.id)
export const limit=20
export interface Source {
  name:string;version:number;code?:string;reportCode?:string;itemCode?:string
  reportName?:string;position?:string;underReview?:boolean
}
export const api={
  sources:async (params:{departmentId:string;kind:'codes'|'definitions';period:string;q:string;offset:number},signal:AbortSignal)=>
    (await http.get<{data:Source[];total:number}>(base+'/sources',{params:{...params,limit:8},signal})).data,
  list:async (params:{departmentId:string;kind:ReferenceMode;q:string;status:string;offset:number},signal:AbortSignal)=>
    (await http.get<{data:Version[];total:number}>(base,{params:{...params,limit},signal})).data,
  previous:async (row:Version,signal:AbortSignal)=>
    (await http.get<{data:Version|null}>(path(row)+'/previous',{signal})).data.data,
  create:async (departmentId:string,spec:ReferenceSpec,baseVersionId?:string)=>
    (await http.post<{data:Version}>(base,{departmentId,spec,baseVersionId})).data.data,
  edit:async (row:Version,spec:ReferenceSpec)=>
    (await http.put<{data:Version}>(path(row),{revision:row.revision,spec})).data.data,
  act:async (row:Version,action:Step,note:string)=>
    (await http.post<{data:Version}>(path(row)+'/actions',{revision:row.revision,action,note})).data.data,
}
export function newSpec(kind:ReferenceMode, base?:ReferenceSpec, retirement=false):ReferenceSpec {
  if(base) return {...JSON.parse(JSON.stringify(base)), retirement, reason:'', validTo:null,
    validFrom:base.validFrom>today()?base.validFrom:today()}
  return {
    kind, code:'', name:'', domain:'', source:'', scope:'', definition:'', validFrom:today(), validTo:null,
    retirement:false, reason:'', dataType:'', unit:'', codeTable:'', values:[],
    clauses:kind==='definitions'?[{number:'',text:'',items:[]}]:[],
  }
}
export function parseCodes(text:string):CodeValue[] {
  const values:CodeValue[]=[]
  const keys=new Set<string>()
  for(const [i,line] of text.split(/\r?\n/).entries()){
    if(!line.trim()) continue
    const cells=line.split('\t').map(cell=>cell.trim())
    if(!values.length && ['码值','编码','代码'].includes(cells[0]) && ['含义','名称','码义'].includes(cells[1])) continue
    const [value,name,parentValue]=cells
    if((cells.length<2||cells.length>3)||!value||!name) throw new Error('第 '+(i+1)+' 行需提供以制表符分隔的码值和含义。')
    if(keys.has(value)) throw new Error('第 '+(i+1)+' 行码值重复。')
    if(value.length>64||name.length>160) throw new Error('第 '+(i+1)+' 行超长，码值上限 64 字，含义上限 160 字。')
    keys.add(value)
    values.push(parentValue ? {value,name,parentValue} : {value,name})
  }
  if(!values.length||values.length>20000) throw new Error('请提供 1 至 20,000 行码值及含义。')
  const parents=new Map(values.map(row=>[row.value,row.parentValue]))
  const checked=new Set<string>()
  for(const row of values){
    const path=new Set<string>()
    let key:string|null|undefined=row.value
    while(key&&!checked.has(key)){
      if(!keys.has(key)) throw new Error('请核对第三列父级码值及制表符，未找到 '+key)
      if(path.has(key)) throw new Error('码值 '+key+' 存在循环引用。')
      path.add(key)
      key=parents.get(key)
    }
    path.forEach(k=>checked.add(k))
  }
  return values
}
export function facts(s:ReferenceSpec):Record<string,string>{
  return {
    名称:s.name, 业务分类:s.domain, 发布依据:s.source, 适用范围:s.scope,
    生效日:s.validFrom, 失效日:s.validTo||'', 处理方式:s.retirement?'废止':'启用',
    [s.kind==='standards'?'业务定义':s.kind==='codes'?'编码规则':'填报要求']:s.definition,
    ...(s.kind==='standards'?{字段类型:s.dataType,计量单位:s.unit,引用码表:s.codeTable}:{}),
    ...Object.fromEntries(s.clauses.map(c=>['条款 · '+c.number,[c.text,...(c.items||[]).map(i=>'报表 '+i.reportCode+' / 表项 '+i.itemCode)].join('\n')])),
  }
}
