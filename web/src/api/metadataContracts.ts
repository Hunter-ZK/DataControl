/** Values are metadata identifiers and reviewed declarations, never sampled rows. */
export interface AssetOption {
  datasetId:string; tableName:string; bizName:string; departmentId:string
  hasContract?:boolean; hasRelations?:boolean
}
export interface ContractField { id:string; name:string; label:string|null; type:string; standardNo?:string|null; primaryKey?:boolean|null }
export interface ContractAsset extends AssetOption { fields: ContractField[] }
export interface ContractVersion {
  id:string; version:number; authorId:number; reviewerId:number|null
  storedStatus?:'pending'|'approved'|'rejected'|'revoked'|'superseded'; withdrawnBy?:number|null
  status:'pending'|'approved'|'rejected'|'revoked'|'stale'|'superseded'
}
export const tableTypes = {unknown:'待确认', snapshot:'快照表', incremental:'增量表', history:'历史拉链表', dimension:'维表'}
export const cycles = {none:'未指定', day:'日', month:'月', quarter:'季'}
export const partitions = {unknown:'待确认', none:'确认无分区', ordered:'有序分区'}
export const cardinalities = {unknown:'基数待确认', one_to_one:'一对一', many_to_one:'多对一'}
export const stateNames = {pending:'待复核',approved:'已批准',rejected:'已驳回',revoked:'已撤回',stale:'需重新核对',superseded:'已换版'}
export interface GrainDraft {
  inventory?:import('./client').Inventory|null
  fieldInfo?:Record<string,import('./client').FieldInfo>
  fieldKinds?:Record<string,string>; dateFormats?:Record<string,string>; partitionDayOffset?:number
  datasetId:string; grain:string; keys:string[]; roles:Record<string,string>
  tableType:keyof typeof tableTypes; partitionState:keyof typeof partitions; partitionKeys:string[]
  requiredPartition:boolean; businessDate:string|null; snapshotCycle:keyof typeof cycles
  validFrom:string; validTo:string|null; unique:boolean; source:string
  windowStart:string|null; windowEnd:string|null; snapshotMeasures:string[]; distinctKeys:string[]
}
export interface GrainContract extends ContractVersion, GrainDraft { kind:'dataset' }
export interface Pair { left:string; right:string; role:string }
export interface JoinDraft {
  templateId?:string|null; clauseId?:string|null; datasetId:string; targetId:string; pairs:Pair[]; direction:'left_to_right'
  cardinality:keyof typeof cardinalities; preserve:'left'; aggregateSide:'left'
  nullPolicy:'no_match'; timeAlignment:'same_day'; source:string; validFrom:string; validTo:string|null
}
export interface JoinCandidate extends JoinDraft {
  target:ContractAsset; targetContract:GrainContract|null; baseVersion?:number
}
export interface JoinContract extends JoinCandidate, ContractVersion {kind:'join'|'template'}
export interface ContractDetails {asset:ContractAsset;contract:GrainContract|null;relations:JoinContract[]}
export const term = (row:Pick<GrainDraft,'validFrom'|'validTo'>) =>
  row.validFrom + ' 起' + (row.validTo ? '，至 ' + row.validTo + ' 前' : '，未设截止日')
export function fieldLabel(asset:ContractAsset|undefined,id:string|null) {
  const field=asset?.fields.find(row=>row.id===id)
  return field ? [field.label,field.name].filter(Boolean).join(' · ') : '未确认'
}
export function contractFields(asset:ContractAsset|undefined,ids:string[]) {
  return ids.map(id=>fieldLabel(asset,id)).join('、') || '未登记'
}
