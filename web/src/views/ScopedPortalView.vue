<template>
  <main class="dc-container dc-page">
    <header class="dc-page-head">
      <div>
        <span class="dc-eyebrow">DATA ASSET PORTAL</span>
        <h1 class="dc-title">部门授权数据资产</h1>
        <p class="dc-subtitle">按表名、字段名或中文名称查找已授权的数据集。组织试点暂不开放全局搜索及 Agent。</p>
      </div>
      <el-button @click="logout">退出登录</el-button>
    </header>
    <AccountPasswordForm v-if="mustChange" @changed="changed"/>
    <template v-else>
      <el-alert v-if="error" :title="error" type="error" :closable="false"/>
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
  </main>
</template>
<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { authApi, scopedAssetApi, type ScopedDataset, type ScopedDatasetDetail, type ScopedLineage,
  scopedKnowledgeApi, type ScopedPublishedRule } from '@/api/client'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'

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

function unavailable(cause: unknown) {
  if (!isAxiosError(cause) || ![401, 403, 404, 410].includes(cause.response?.status ?? 0)) return false
  clearPage()
  grants.value = []
  offset.value = 0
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

async function selectRow(row: ScopedDataset) {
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
    if (!mustChange.value) {
      grants.value = (await scopedAssetApi.permissions()).grants
      await load(0)
    }
  } catch { void router.replace('/login') }
})
</script>
<style scoped>
.content { padding: 20px; margin: 16px 0; overflow-wrap: anywhere }
.content .el-table { margin: 15px 0 }
.content .el-input { margin-top: 14px }
.rule-body { white-space: pre-wrap }
.detail-title { display: flex; justify-content: space-between; align-items: center; gap: 16px }
.detail-title h2 { margin: 0; scroll-margin-top: 32px }
.range { margin-right: 18px; color: var(--dc-text-2) }
.content .el-button.is-link { white-space: normal; text-align: left; line-height: 1.6 }
</style>
