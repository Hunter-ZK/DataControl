<template>
  <main class="dc-container dc-page">
    <header class="dc-page-head">
      <div>
        <span class="dc-eyebrow">DATA ASSET PORTAL</span>
        <h1 class="dc-title">{{ mustChange ? '修改初始密码' : current.title }}</h1>
        <p v-if="!mustChange" class="dc-subtitle">{{ current.hint }}</p>
      </div>
      <el-button @click="logout">退出登录</el-button>
    </header>
    <AccountPasswordForm v-if="mustChange" @changed="changed"/>
    <template v-else-if="ready">
      <nav class="portal-nav" aria-label="数据资产工作台">
        <button v-for="entry in navigation" :key="entry.id" :aria-current="active === entry.id ? 'page' : undefined"
          @click="go(entry.id)">
          <component :is="entry.icon" :size="17" aria-hidden="true"/>{{ entry.label }}
        </button>
      </nav>
      <el-alert v-if="error" :title="error" type="error" :closable="false"/>
      <template v-if="active === 'assets'">
        <div ref="resultsPanel" class="dc-card content" tabindex="-1" aria-label="授权检索结果">
          <details>
            <summary>我的有效权限</summary>
            <p>标记为“尚未开放”的能力暂不可使用。</p>
            <el-table :data="grants">
              <el-table-column prop="departmentId" label="部门 ID"/>
              <el-table-column prop="permission" label="权限"/>
              <el-table-column label="运行状态">
                <template #default="{row}">{{row.implemented?'已开放':'尚未开放'}}</template>
              </el-table-column>
            </el-table>
          </details>
          <el-input v-model="q" placeholder="检索表名、字段名或中文名称" :maxlength="128" clearable
            @keyup.enter="search" @clear="search">
            <template #append><el-button @click="search">检索</el-button></template>
          </el-input>
          <p v-if="!busy && total !== undefined" aria-live="polite">
            {{ applied ? '“' + applied + '”匹配' : '当前范围共有' }} {{ total }} 张授权表
            <span v-if="applied"> · 每张表最多预览 3 个匹配字段</span>
          </p>
          <el-table :data="rows" max-height="48vh" v-loading="busy" :empty-text="busy ? '正在检索' : error ? '结果不可用' : '当前范围内未找到匹配项'"
            @row-click="selectRow">
            <el-table-column label="业务名称">
              <template #default="{ row }">
                <el-button link type="primary" @click.stop="selectRow(row)">{{row.bizName || row.tableName}}</el-button>
              </template>
            </el-table-column>
            <el-table-column prop="tableName" label="表名"/>
            <el-table-column prop="layerCode" label="分层" width="85"/>
            <el-table-column v-if="applied" label="匹配依据" min-width="170">
              <template #default="{row}">
                <span v-if="row.matchReason === 'table' || row.matchReason === 'both'">表名或业务名称</span>
                <div v-for="field in row.matchedFields" :key="field.assetId">
                  <code>{{field.columnName}}</code><span v-if="field.cnName"> · {{field.cnName}}</span>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <span v-if="rows.length" class="range">第 {{ offset + 1 }}–{{ offset + rows.length }} 张</span>
          <el-button :disabled="busy || offset === 0" @click="load(Math.max(0,offset-50))">上一页</el-button>
          <el-button :disabled="busy || nextOffset === null" @click="nextOffset !== null && load(nextOffset)">下一页</el-button>
        </div>
        <p v-if="opening" role="status">正在读取资产详情</p>
        <section v-if="detail" class="dc-card content">
          <header class="detail-title">
            <h2 ref="detailTitle" tabindex="-1">{{detail.bizName}}</h2>
            <el-button @click="backToResults">返回检索结果</el-button>
          </header>
          <p>{{detail.tableName}}</p>
          <p>{{detail.description}}</p>
          <el-button type="primary" plain @click="go('reports', { datasetId: detail.assetId })">查看受影响的报送表项</el-button>
          <el-table :data="detail.columns">
            <el-table-column prop="columnName" label="字段"/>
            <el-table-column prop="cnName" label="中文名称"/>
            <el-table-column prop="dataType" label="类型"/>
            <el-table-column prop="description" label="描述"/>
          </el-table>
          <h3>直接关联表（仅授权范围）</h3>
          <p>最多展示 50 条直接血缘，排除跨越未授权资产的路径。</p>
          <p v-if="sectionState.lineage === 'loading'" role="status">正在读取关联表</p>
          <p v-else-if="sectionState.lineage === 'error'" role="alert">
            关联表加载失败 <el-button @click="loadSection('lineage')">重试关联表</el-button>
          </p>
          <el-table v-else :data="lineage" empty-text="暂无可见直接关联">
            <el-table-column prop="sourceName" label="来源表"/>
            <el-table-column prop="targetName" label="目标表"/>
            <el-table-column prop="evidence" label="证据状态"/>
          </el-table>
          <h3>已发布业务规则</h3>
          <p>最多展示 50 条当前发布规则，未发布版本不可见。</p>
          <p v-if="sectionState.rules === 'loading'" role="status">正在读取规则</p>
          <p v-else-if="sectionState.rules === 'error'" role="alert">
            业务规则加载失败 <el-button @click="loadSection('rules')">重试业务规则</el-button>
          </p>
          <el-empty v-else-if="!published.length" description="暂无已发布规则"/>
          <details v-else v-for="rule in published" :key="rule.code">
            <summary>{{rule.name}} · v{{rule.version}}</summary>
            <p class="rule-body">{{rule.content}}</p>
          </details>
        </section>
      </template>
      <template v-else-if="active === 'agent'">
        <AgentPanel v-if="AgentPanel" :item-id="request.itemId" :as-of="request.period" />
        <p v-else class="dc-card content" role="status">当前环境未部署 Data Agent。仍可在报送专题中核对口径与来源。</p>
      </template>
      <ReportWorkspace v-else :key="workspaceKey" :mode="active" :initial="request"
        @navigate="go" @asset="showAsset" @unavailable="resetContext" />
    </template>
    <p v-else role="status">正在确认当前账号的部门授权…</p>
  </main>
</template>
<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, reactive, ref, type Component } from 'vue'
import { useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { authApi, scopedAssetApi, type ScopedDataset, type ScopedDatasetDetail, type ScopedLineage,
  scopedKnowledgeApi, type ScopedPublishedRule } from '@/api/client'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'

import { BookOpen, Bot, Database, Files, House, ListChecks } from 'lucide-vue-next'
import type { WorkspaceRequest } from '@/api/scopedReports'

const ReportWorkspace = defineAsyncComponent(() => import('@/components/reports/ReportWorkspace.vue'))
const agentModule = Object.values(import.meta.glob<{default: Component}>('../components/ScopedAgentPanel.vue'))[0]
const AgentPanel = agentModule ? defineAsyncComponent(agentModule) : undefined
const navigation = [
  { id: 'home', label: '首页', icon: House, title: '报送工作台', hint: '跟进本期已发布的表项和我提交的纠错工单。' },
  { id: 'reports', label: '报送专题', icon: Files, title: '报送专题', hint: '选择统计期，定位报表行列，核对口径与制度依据。' },
  { id: 'assets', label: '资产目录', icon: Database, title: '部门授权数据资产', hint: '按表名、字段名或中文名称查找已授权的数据集。' },
  { id: 'definitions', label: '指标与制度', icon: BookOpen, title: '指标与制度', hint: '按指标名称或制度条款查找已发布的业务定义，支持跨期、跨表核对。' },
  { id: 'standards', label: '数据标准', icon: ListChecks, title: '数据标准', hint: '查看已发布报送表项采用的字段、单位、粒度和处理规则。' },
  { id: 'agent', label: 'Data Agent', icon: Bot, title: 'Data Agent', hint: '依据当前授权和已发布的元数据提供指引。' },
] as const
type Page = typeof navigation[number]['id']
const ready = ref(false)
const active = ref<Page>('assets')
const current = computed(() => navigation.find(entry => entry.id === active.value)!)
const request = ref<WorkspaceRequest>({})
const workspaceKey = ref(0)
const router = useRouter()
const resultsPanel = ref<HTMLElement>()
const detailTitle = ref<HTMLElement>()
function backToResults() {
  resultsPanel.value?.focus({ preventScroll: true })
  resultsPanel.value?.scrollIntoView({ block: 'start' })
}
const q = ref(''), applied = ref(''), offset = ref(0), nextOffset = ref<number | null>(null)
const total = ref<number>(), rows = ref<ScopedDataset[]>([]), detail = ref<ScopedDatasetDetail | null>(null)
const busy = ref(false), opening = ref(false), error = ref(''), mustChange = ref(false)
const grants = ref<{departmentId:string|null;permission:string;implemented:boolean}[]>([])
const lineage = ref<ScopedLineage[]>([]), published = ref<ScopedPublishedRule[]>([])
type Section = 'lineage' | 'rules'
const sectionState = reactive<Record<Section, 'loading' | 'error' | 'ready'>>({ lineage: 'loading', rules: 'loading' })
let requestId = 0, detailRequestId = 0

function clearDetail() {
  ++detailRequestId
  opening.value = false
  detail.value = null
  lineage.value = []
  published.value = []
}

function clearPage() {
  clearDetail()
  rows.value = []
  total.value = undefined
  nextOffset.value = null
}

function resetContext() {
  request.value = {}
  ++requestId
  clearPage()
  grants.value = []
  offset.value = 0
  busy.value = false
}

async function go(page: Page, context: WorkspaceRequest = {}) {
  resetContext()
  active.value = page
  request.value = context
  workspaceKey.value++
  error.value = ''
  if (page === 'assets') {
    const id = ++requestId
    busy.value = true
    try {
      const access = await scopedAssetApi.permissions()
      if (id !== requestId) return
      grants.value = access.grants
      await load(0)
    } catch (cause) {
      if (id === requestId) {
        busy.value = false
        if (!unavailable(cause)) error.value = '无法确认访问权限，请重新打开资产目录。'
      }
    }
  }
}

async function showAsset(assetId: string) {
  q.value = applied.value = ''
  const key = workspaceKey.value+1
  await go('assets')
  if (workspaceKey.value === key && active.value === 'assets' && !error.value) await selectRow({ assetId })
}

function unavailable(cause: unknown) {
  if (!isAxiosError(cause) || ![401, 403, 404, 410].includes(cause.response?.status ?? 0)) return false
  resetContext()
  error.value = '访问权限或资产状态已变化，请刷新页面确认当前授权。'
  return true
}

async function load(start: number) {
  const id = ++requestId
  clearPage()
  busy.value = true
  error.value = ''
  offset.value = start
  try {
    const result = await scopedAssetApi.list(applied.value, start)
    if (id !== requestId) return
    rows.value = result.rows
    total.value = result.total
    nextOffset.value = result.nextOffset
  } catch (cause) {
    if (id === requestId && !unavailable(cause)) error.value = '检索失败，请重新检索。'
  } finally {
    if (id === requestId) busy.value = false
  }
}

function search() {
  applied.value = q.value.trim()
  void load(0)
}

async function loadSection(section: Section) {
  const id = detailRequestId
  const assetId = detail.value?.assetId
  if (!assetId) return
  sectionState[section] = 'loading'
  try {
    if (section === 'lineage') {
      const edges = await scopedAssetApi.lineage(assetId)
      if (id !== detailRequestId) return
      lineage.value = edges
    } else {
      const rules = await scopedKnowledgeApi.published(assetId)
      if (id !== detailRequestId) return
      published.value = rules
    }
    sectionState[section] = 'ready'
  } catch (cause) {
    if (id === detailRequestId && !unavailable(cause)) sectionState[section] = 'error'
  }
}

async function selectRow(row: Pick<ScopedDataset, 'assetId'>) {
  clearDetail()
  const id = detailRequestId
  opening.value = true
  error.value = ''
  try {
    const asset = await scopedAssetApi.detail(row.assetId)
    if (id !== detailRequestId) return
    detail.value = asset
    void loadSection('lineage')
    void loadSection('rules')
    await nextTick()
    if (id === detailRequestId) {
      detailTitle.value?.focus({ preventScroll: true })
      detailTitle.value?.scrollIntoView({ block: 'start' })
    }
  } catch (cause) {
    if (id === detailRequestId && !unavailable(cause)) error.value = '详情读取失败，请重新选择该表。'
  } finally {
    if (id === detailRequestId) opening.value = false
  }
}

function changed() {
  ++requestId
  clearPage()
  grants.value = []
  localStorage.removeItem('datacontrol_token')
  localStorage.removeItem('datacontrol_user')
  void router.replace('/login')
}

async function logout() {
  try { await authApi.logout(); changed() }
  catch { error.value = '退出未确认，请检查连接' }
}

onMounted(async () => {
  try {
    const user = await authApi.me()
    mustChange.value = !!user.mustChangePassword
    ready.value = true
    if (!mustChange.value) {
      await go('assets')
    }
  } catch { void router.replace('/login') }
})
</script>
<style scoped>
.portal-nav { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 18px; border-bottom: 1px solid var(--dc-border-strong) }
.portal-nav button { display: flex; align-items: center; gap: 7px; border: 0; color: var(--dc-text-2); background: transparent;
  padding: 12px 18px; border-bottom: 3px solid transparent; cursor: pointer; font: inherit; font-weight: 600 }
.portal-nav button:hover, .portal-nav button[aria-current] { color: var(--dc-primary-strong); background: #ffffffa6; border-radius: 8px 8px 0 0 }
.portal-nav button[aria-current] { border-bottom-color: var(--dc-primary) }
@media (max-width: 720px) { .portal-nav button { padding: 8px 9px; font-size: 14px } }

.content { padding: 20px; margin: 16px 0; overflow-wrap: anywhere }
.content .el-table { margin: 15px 0 }
.content .el-input { margin-top: 14px }
.rule-body { white-space: pre-wrap }
.detail-title { display: flex; justify-content: space-between; align-items: center; gap: 16px }
.detail-title h2 { margin: 0; scroll-margin-top: 32px }
.range { margin-right: 18px; color: var(--dc-text-2) }
.content .el-button.is-link { white-space: normal; text-align: left; line-height: 1.6 }
</style>
