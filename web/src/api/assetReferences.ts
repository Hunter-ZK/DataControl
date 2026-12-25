import { http } from './client'

export type ReferenceMode = 'standards' | 'codes' | 'definitions'
export type DictionaryMode = Exclude<ReferenceMode, 'definitions'>
export type ReferenceSort = 'default' | 'bindings' | 'coverage'
interface DirectoryOptions { sort?: ReferenceSort; reusedOnly?: boolean; differencesOnly?: boolean }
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
  reports?: number
  clauses?: number
}
export interface FieldBinding {
  datasetId: string
  tableName: string
  bizName: string
  layerCode: string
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
  validFrom: string
  validTo: string | null
  underReview: boolean
}

export interface ReferencePage<T> {
  data: T[]
  total: number
  nextOffset: number | null
}
export interface BindingPage extends ReferencePage<FieldBinding> {
  values: {value: string; name: string}[]
}
interface TimeFrame {period: string; asOf?: string}
interface Selected {key: string; departmentId: string}
const base = '/scoped/references/'

export const assetReferences = {
  index: async (mode: ReferenceMode, q: string, offset: number, dates: TimeFrame,
                departmentId: string | undefined, signal: AbortSignal, options: DirectoryOptions = {}) => {
    const filter = mode === 'definitions' ? dates : {departmentId}
    return (await http.get<ReferencePage<ReferenceSummary>>(base + mode, {
      params: {...filter, q, offset, sort:options.sort, reusedOnly:options.reusedOnly,
        differencesOnly:mode==='standards' ? options.differencesOnly : undefined}, signal,
    })).data
  },
  bindings: async (kind: DictionaryMode, item: Selected, q: string, offset: number, signal: AbortSignal) =>
    (await http.get<BindingPage>(base + 'bindings', {
      params: {kind, key:item.key, departmentId:item.departmentId, q, offset}, signal,
    })).data,
  clauses: async (item: Selected, dates: TimeFrame, offset: number, signal: AbortSignal) =>
    (await http.get<ReferencePage<PolicyItem>>(base + 'clauses', {
      params: {...dates, key:item.key, departmentId:item.departmentId, offset}, signal,
    })).data,
}
