import { House, Inbox, Star, ChartNoAxesCombined, ListOrdered, BarChart3, BookOpenCheck, Database, Files, Search, Sparkles, UserRound } from 'lucide-vue-next'
import type { MetricDays, MetricFrequency, MetricView, TimeBehavior } from './metricLibrary'
import type { WorkspaceRequest } from './scopedReports'
import type { OverviewSelection } from './assetOverview'

export const sections = {
  home: { label: '首页', icon: House },
  favorites: { label: '我的收藏', icon: Star },
  work: { label: '任务与成果', icon: Inbox },
  agent: { label: 'Data Agent', icon: Sparkles },
  reports: { label: '报送专题', icon: Files },
  search: { label: '全局检索', icon: Search },
  assets: { label: '数据集目录', icon: Database, type: 'TABLE' },
  metrics: { label: '指标库', icon: ChartNoAxesCombined, type: 'METRIC' },
  definitions: { label: '统计制度', icon: BookOpenCheck, type: 'STAT_SYSTEM' },
  codes: { label: '码表', icon: ListOrdered, type: 'CODE_TABLE' },
  standards: { label: '数据标准', icon: BookOpenCheck, type: 'STANDARD' },
  overview: { label: '数据概览', icon: BarChart3 },
  profile: { label: '个人中心', icon: UserRound },
} as const

export type Section = keyof typeof sections
export interface NavigationRequest extends WorkspaceRequest {
  metricId?: string
  metricPage?: number
  metricView?: MetricView
  metricDays?: MetricDays
  metricSort?: import('./metricLibrary').ActivitySort
  metricUsage?: import('./metricLibrary').Usage
  metricSystem?: string
  metricFrequency?: MetricFrequency
  metricTimeBehavior?: TimeBehavior
  metricHasResult?: 'yes'|'no'
  metricKind?: 'BASE'|'DERIVED'|'COMPOSITE'
  catalog?: string
  referenceKey?: string
  referenceDept?: string
  withinDept?: string
  reportView?: 'items'|'forms'
  tableResults?: boolean
  overviewRange?: OverviewSelection
  assetId?: string
  fieldId?: string
  detailTab?: string
  returnTo?: 'results'|'table'|'profile'|'favorites'|'reports'|'home'|'metrics'|'standards'|'codes'|'overview'
  listOffset?: number
  listLayer?: string
  listCompact?: boolean
  listFocus?: string
  openContract?: boolean
  workId?: string
  runId?: string
}

const group = (title: string, keys: Section[]) => ({
  title, items: keys.map(key => ({ ...sections[key], key })),
})
export const accountItems = ['favorites','profile'] as const
export const groups = [
  group('工作空间', ['home','agent','work']),
  group('数据资产', ['assets','metrics','codes','definitions','overview']),
]
