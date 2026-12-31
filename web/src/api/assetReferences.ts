import { http } from './client'

export type ReferenceMode = 'standards' | 'codes' | 'definitions'
export type DictionaryMode = Exclude<ReferenceMode, 'definitions'>
export type ReferenceSort = 'default' | 'bindings' | 'coverage'
export type Feature = 'coded' | 'measured' | 'temporal'
export type PolicyView = 'clause' | 'topic'
export type Attribute = 'label' | 'type' | 'unit' | 'codeTable' | 'standard'
export type Focus = {attribute:Attribute; variant:string}
export type ReferenceProfile = Partial<Record<Attribute | 'definition',{count:number; items:{value:string;fields:number}[]}>>
export type CodeValue = {value:string; name:string; parentValue?:string|null}
interface DirectoryOptions {
  sort?: ReferenceSort
  reusedOnly?: boolean
  differencesOnly?: boolean
  domain?: string
  feature?: Feature
  facets?:boolean
}
export interface ReferenceSummary {
  key: string
  departmentId: string
  department: string
  bindings: number
  // Binding labels describe fields. They are not official dictionary names.
  name?: string | null
  names?: number
  tables?: number
  types?: number
  units?: number
  codeTables?: number
  domainName?: string | null
  domains?: number
  valueCount?: number | null
  valueMatches?: number
  topicName?: string | null
  topics?: number
  reports?: number
  clauses?: number
}
export interface FieldBinding {
  datasetId: string
  tableName: string
  bizName: string
  layerCode: string
  domainName?:string
  columnId: string
  columnName: string
  cnName?: string | null
  dataType: string
  unit?: string | null
  description?: string | null
  standardNo?: string | null
  codeTableNo?: string | null
}

export interface PolicyItem {
  itemId: string
  itemCode: string
  versionId: string
  datasetId: string
  version: number
  name: string
  reportCode: string
  reportName: string
  position: string
  formVersion: string
  clause: string
  topic?:string
  geography?:string
  unit?:string
  grain?:string
  validFrom: string
  validTo: string | null
  underReview: boolean
}

export interface ReferencePage<T> {
  data: T[]
  total: number
  nextOffset: number | null
}
export interface Directory extends ReferencePage<ReferenceSummary> {
  domains?:{code:string; name:string}[]
}
export interface BindingPage extends ReferencePage<FieldBinding> {
  values: CodeValue[]
  officialValues?:boolean
  profile?: ReferenceProfile
}
interface TimeFrame {period: string; asOf?: string}
interface Selected {key: string; departmentId: string}
const base = '/scoped/references/'

export const assetReferences = {
  index: async (mode: ReferenceMode, q: string, offset: number, dates: TimeFrame,
                departmentId: string | undefined, signal: AbortSignal, options: DirectoryOptions = {}) => {
    const filter = mode === 'definitions' ? {...dates,departmentId} :
      {departmentId,facets:options.facets, domain:options.domain, feature:mode==='standards'?options.feature:undefined}
    return (await http.get<Directory>(base + mode, {
      params: {...filter, q, offset, sort:options.sort, reusedOnly:options.reusedOnly,
        differencesOnly:mode==='standards' ? options.differencesOnly : undefined}, signal,
    })).data
  },
  bindings: async (kind: DictionaryMode, item: Selected, q: string, offset: number, signal: AbortSignal,
                   focus?:Focus) =>
    (await http.get<BindingPage>(base + 'bindings', {
      params: {kind, key:item.key, departmentId:item.departmentId, q, offset, profile:true, ...focus}, signal,
    })).data,
  clauses: async (item: Selected, dates: TimeFrame, offset: number, signal: AbortSignal,
                  groupBy: PolicyView = 'clause') =>
    (await http.get<ReferencePage<PolicyItem>>(base + 'clauses', {
      params: {...dates, key:item.key, departmentId:item.departmentId, offset, groupBy}, signal,
    })).data,
}
