import { BarChart3, BookOpenCheck, CircleGauge, Database, Files, Search, Sparkles, UserRound } from 'lucide-vue-next'
import type { WorkspaceRequest } from './scopedReports'

export const sections = {
  home: { label: '首页', icon: CircleGauge },
  agent: { label: 'Data Agent', icon: Sparkles },
  reports: { label: '报送专题', icon: Files },
  search: { label: '资产检索', icon: Search },
  assets: { label: '资产目录', icon: Database, type: 'TABLE' },
  definitions: { label: '指标与制度', icon: BookOpenCheck, type: 'METRIC' },
  standards: { label: '数据标准', icon: BookOpenCheck, type: 'STANDARD' },
  overview: { label: '数据概览', icon: BarChart3 },
  profile: { label: '个人中心', icon: UserRound },
} as const

export type Section = keyof typeof sections
export interface NavigationRequest extends WorkspaceRequest {
  catalog?: string
  assetId?: string
  fieldId?: string
  detailTab?: string
  returnTo?: 'results'|'table'|'profile'|'reports'|'home'
  listOffset?: number
  listLayer?: string
  listCompact?: boolean
  listFocus?: string
  runId?: string
}

const group = (title: string, keys: Section[]) => ({
  title, items: keys.map(key => ({ ...sections[key], key })),
})
export const groups = [
  group('工作空间', ['home','agent','reports']),
  group('数据发现', ['search','assets']),
  group('数据理解', ['definitions','standards']),
  group('其他', ['overview','profile']),
]
