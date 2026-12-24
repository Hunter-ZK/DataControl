import { shallowRef } from 'vue'

export interface AssetOperation {
  id: string
  label: string
  group: '常用' | '导出' | '生成' | '分析' | '问 Agent'
}
export interface ActiveAssetOperations {
  owner: symbol
  scoped?: boolean
  path: string
  label: string
  actions: AssetOperation[]
  execute: (id: string) => void
}
export const activeAssetOperations = shallowRef<ActiveAssetOperations | null>(null)

// A nested drawer temporarily takes precedence over its parent asset.
const owners = new Map<symbol, ActiveAssetOperations>()
export function registerAssetOperations(item: ActiveAssetOperations) {
  owners.set(item.owner, item)
  activeAssetOperations.value = [...owners.values()][owners.size - 1] ?? null
}
export function unregisterAssetOperations(owner: symbol) {
  owners.delete(owner)
  activeAssetOperations.value = [...owners.values()][owners.size - 1] ?? null
}
