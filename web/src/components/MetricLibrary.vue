<template>
  <div class="dc-page library">
    <div class="dc-container">
      <header v-if="!metricId" class="dc-page-head">
        <div>
          <span class="dc-eyebrow">METRIC LIBRARY</span>
          <h1 class="dc-title">指标库</h1>
          <p class="dc-subtitle">按统计日查找指标，定位固定报表单元格，判断已有结果能否复用。</p>
        </div>
      </header>
      <button v-else class="dc-back" @click="back"><ArrowLeft :size="16"/>返回指标库</button>
      <form class="dc-card toolbar" role="search" @submit.prevent="submit">
        <div v-if="metricId" class="active-date">当前统计日 <b>{{ applied.period }}</b></div>
        <label v-else class="query">
          <Search :size="18"/>
          <input type="search" v-model="search" aria-label="搜索指标" maxlength="128" placeholder="搜索指标名称、编码、报表或结果字段"/>
        </label>
        <label class="date">统计日期<input type="date" required v-model="period"/></label>
        <button type="button" class="link" @click="lastMonth">上月末</button>
        <button type="submit" class="primary" :disabled="loading">
          {{ metricId ? '核对当期版本' : '查询指标' }}
        </button>
        <button v-if="!metricId" type="button" class="link" @click="reset">重置</button>
      </form>
      <p class="warning" v-if="dirty">条件尚未提交，以下内容仍按 {{ applied.period }} 已执行的条件展示。</p>
      <section v-if="error" class="dc-card notice" role="alert">
        <span>{{ error }}</span><button class="link" @click="load()">重新加载</button>
      </section>
      <p v-else-if="loading" role="status" class="dc-empty">正在核对指标口径及授权范围…</p>
      <template v-else-if="metric">
        <section class="dc-card profile" tabindex="-1" ref="profile">
          <AssetIcon type="METRIC"/>
          <div>
            <div class="identity">
              <h1 class="metric-name">{{ metric.name }}</h1>
              <span class="dc-chip">{{ metricKinds[metric.kind] }}</span>
              <code class="dc-tech">{{ metric.code }}</code>
            </div>
            <p>{{ metric.definition }}</p>
            <div class="meta">
              <span>{{ metric.topic }}</span>
              <span>口径 v{{ metric.version }}</span>
              <span>{{ behaviors[metric.timeBehavior] }} · {{ metric.unit }}</span>
              <span>{{ metric.geography }}</span>
            </div>
          </div>
        </section>
        <div v-if="metric.underReview" class="warning" role="alert">
          <b>该期暂停复用判断</b>
          <p v-for="(reason, i) in metric.blockedReasons" :key="i">{{ reason }}</p>
          <p v-if="!metric.blockedReasons?.length">请联系指标负责人核对当前版本和引用依据。</p>
        </div>
        <div class="layout">
          <section class="dc-card main">
            <div class="tabs" role="group" aria-label="指标详情视图">
              <button v-for="label in tabs" :key="label" :aria-pressed="tab===label" @click="tab=label">{{label}}</button>
            </div>
            <MetricResults v-if="tab==='固定报表结果'" :metric="metric" :period="applied.period" @locate="locate" @stale="stale"/>
            <template v-else-if="tab==='口径与制度'">
              <dl class="facts">
                <dt>适用期间</dt><dd>{{ validity }}</dd>
                <dt>时间属性</dt><dd>{{ behaviors[metric.timeBehavior] }}</dd>
                <dt>计量单位</dt><dd>{{ metric.unit }}</dd>
                <dt>归属口径</dt><dd>{{ metric.geography }}</dd>
                <dt>统计范围</dt><dd>{{ metric.filters || '未登记' }}</dd>
                <dt>聚合方式</dt><dd>{{ metric.aggregation || '未登记' }}</dd>
                <dt>空值处理</dt><dd>{{ metric.nullPolicy || '未登记' }}</dd>
              </dl>
              <div class="source">
                <h3><BookOpen :size="17"/>{{ metric.sourceTitle || '未登记制度依据' }}</h3>
                <p>{{ metric.sourceClause || '未登记具体条款' }}</p>
              </div>
            </template>
            <template v-else>
              <div class="source formula">
                <h3><FunctionSquare :size="17"/>计算说明</h3>
                <p>{{ metric.formula || '未登记计算表达式' }}</p>
              </div>
              <section class="related" v-for="group in links" :key="group.label">
                <h3>{{ group.label }} · {{ group.rows.length }}</h3>
                <button v-for="row in group.rows" :key="row.id" class="relation" @click="open(row.id)">
                  <AssetIcon type="METRIC" mode="inline" :size="17"/>
                  <b>{{ row.name }}</b><code class="dc-tech">{{ row.code }}</code><ArrowRight :size="15"/>
                </button>
                <p v-if="!group.rows.length">暂无可见关联。</p>
              </section>
            </template>
          </section>
          <aside>
            <section class="dc-card side">
              <h3><FileSpreadsheet :size="17"/>引用报表 · {{ metric.references.length }}</h3>
              <button class="reference" v-for="ref in metric.references" :key="ref.versionId" @click="report(ref)">
                <b>{{ ref.reportName }} <ArrowUpRight :size="14"/></b>
                <span>{{ ref.reportCode }} · {{ ref.itemCode }} · {{ ref.position }}</span>
                <small>表样 {{ ref.formVersion }}</small>
              </button>
              <p v-if="!metric.references.length">本期暂无可见的报表引用。</p>
            </section>
            <section class="dc-card side">
              <h3><CalendarDays :size="17"/>口径 v{{ metric.version }}</h3>
              <p>{{ validity }}</p>
              <p>{{ metric.aggregation || '未登记聚合方式' }}</p>
            </section>
          </aside>
        </div>
      </template>
      <div v-else-if="page" class="layout browse">
        <aside class="dc-card side topics">
          <h3><FolderTree :size="17"/>业务主题</h3>
          <div>
            <button v-for="topic in topics" :key="topic" :aria-pressed="(applied.topic||'')===topic"
              @click="filter({topic: topic || undefined})">{{ topic || '全部主题' }}</button>
          </div>
        </aside>
        <section class="dc-card main" ref="results" tabindex="-1">
          <header class="list-head">
            <h2>{{ applied.topic || '全部指标' }} <small>{{ page.total }} 项</small></h2>
            <span>统计日 {{ applied.period }}</span>
          </header>
          <div class="kinds" role="group" aria-label="指标类型">
            <button @click="filter({kind: undefined})" :aria-pressed="!applied.kind">全部类型</button>
            <button v-for="(label, key) in metricKinds" :key="key" @click="filter({kind:key})" :aria-pressed="applied.kind===key">{{ label }}</button>
          </div>
          <template v-if="page.data.length">
            <div class="rows">
              <div class="grid legend" aria-hidden="true"><span>指标名称 / 编码</span><span>类型与单位</span><span>结果粒度</span><span>固定报表位置</span></div>
              <button v-for="row in page.data" :key="row.id" class="grid metric-row" :aria-label="'查看指标 '+row.name+' '+row.code"
                :data-metric="row.id" @click="open(row.id)">
                <span class="title"><AssetIcon type="METRIC" :size="20"/><span><b>{{ row.name }}</b><code class="dc-tech">{{ row.code }}</code></span></span>
                <span><span>{{ metricKinds[row.kind] }}</span><small>{{ behaviors[row.timeBehavior] }} · {{ row.unit }}</small></span>
                <span v-if="row.results.length">
                  {{ [frequencies[row.results[0].frequency], ...row.results[0].dimensions].join(' × ') }}
                  <small>{{ row.geography }}</small>
                </span>
                <span v-else>暂无可见结果<small>{{ row.geography }}</small></span>
                <span>
                  <b v-if="row.results.length" class="position">{{ row.results[0].formCode }} · {{ row.results[0].position }}</b>
                  <span v-else>—</span>
                  <small v-if="row.underReview" class="review">暂停复用</small>
                  <small v-else-if="row.results.length>1">共 {{ row.results.length }} 个位置</small>
                  <small v-else>口径 v{{ row.version }}</small>
                </span>
                <ChevronRight class="arrow" :size="16"/>
              </button>
            </div>
            <footer>
              <span>第 {{ offset+1 }}–{{ offset+page.data.length }} 项</span>
              <button class="link" :disabled="!offset" @click="load(offset-limit,true)">上一页</button>
              <button class="link" :disabled="page.nextOffset==null" @click="page.nextOffset!=null && load(page.nextOffset,true)">下一页</button>
            </footer>
          </template>
          <div v-else class="dc-empty">
            <p>此统计日及授权范围内没有匹配的已发布指标。</p>
            <button class="link" v-if="applied.kind || applied.topic || applied.q" @click="clearFilters">清除筛选</button>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, CalendarDays, ChevronRight, FileSpreadsheet, FolderTree, FunctionSquare, Search } from 'lucide-vue-next'
import AssetIcon from './AssetIcon.vue'
import MetricResults from './MetricResults.vue'
import { behaviors, frequencies, metricApi, metricKinds, type Metric, type MetricKind, type MetricPage,
  type MetricQuery, type MetricRef, type MetricResult } from '@/api/metricLibrary'
import { isUnavailable } from '@/api/scopedReports'
import type { NavigationRequest, Section } from '@/api/portalNavigation'

const props = defineProps<{initial: NavigationRequest}>()
const emit = defineEmits<{
  navigate: [section: Section, context: NavigationRequest]
  remember: [context: NavigationRequest]
  unavailable: []
}>()
const limit = 20
function monthEnd() {
  const now = new Date()
  const day = new Date(now.getFullYear(), now.getMonth(), 0)
  return [day.getFullYear(), String(day.getMonth()+1).padStart(2,'0'), String(day.getDate()).padStart(2,'0')].join('-')
}
const initial = props.initial
const metricId = initial.metricId
const period = ref(initial.period || monthEnd())
const search = ref(initial.q || '')
const applied = ref<MetricQuery>({period:period.value, q:initial.q, topic:initial.topic,
  kind: Object.keys(metricKinds).find(key => key===initial.metricKind) as MetricKind | undefined})
const dirty = computed(() => period.value !== applied.value.period || search.value.trim() !== (applied.value.q || ''))
const offset = ref(Math.max(0, (initial.metricPage || 1)-1)*limit)
const page = ref<MetricPage>()
const metric = ref<Metric>()
const loading = ref(false), error = ref('')
const results = ref<HTMLElement>(), profile = ref<HTMLElement>()
const topics = computed(() => Array.from(new Set(['', ...(page.value?.topics || []), applied.value.topic || ''])))
const tabs = ['固定报表结果','口径与制度','计算依赖'] as const
const tab = ref<typeof tabs[number]>(tabs[0])
const links = computed(() => [
  {label:'使用的基础与上游指标',rows:metric.value?.inputs || []},
  {label:'由此计算的指标',rows:metric.value?.dependents || []},
])
const validity = computed(() => {
  const m = metric.value
  return m ? m.validFrom + ' 起' + (m.validTo ? '，至 ' + m.validTo + ' 前' : '，未设截止日') : ''
})
function context(): NavigationRequest {
  const {period, q, topic, kind} = applied.value
  return {period, q, topic, metricKind:kind, metricPage:1+offset.value/limit}
}
function open(id:string) {
  emit('remember', {...context(), metricId, listFocus: id})
  emit('navigate', 'metrics', {...context(), metricId:id})
}
function back() {
  emit('navigate','metrics',{...context(), listFocus: metricId})
}
function locate(row:MetricResult, field=false) {
  emit('navigate','assets',{assetId:row.datasetId, fieldId:field ? row.columnId : undefined, period:applied.value.period})
}
function report(row:MetricRef) {
  emit('navigate','reports',{itemId:row.itemId, period:applied.value.period, originItemId:row.itemId,
    originVersionId:row.versionId, originDatasetId:row.datasetId})
}
function submit() {
  if (!period.value) return
  applied.value = {...applied.value, period: period.value, q:search.value.trim() || undefined}
  void load(0)
}
function lastMonth() {
  period.value = monthEnd()
  submit()
}
function filter(change: Partial<MetricQuery>) {
  applied.value = {...applied.value, ...change}
  void load(0)
}
function clearFilters() {
  search.value = ''
  period.value = applied.value.period
  filter({q:undefined, kind:undefined, topic:undefined})
}
function reset() {
  period.value = monthEnd()
  search.value = ''
  filter({period:period.value, q:undefined, kind:undefined, topic:undefined})
}
function stale() {
  metric.value = undefined
  page.value = undefined
  error.value = '指标版本、结果位置或访问权限已变化，请重新查询。'
  emit('unavailable')
}

let active: AbortController | undefined
let restore = initial.listFocus
async function load(start=offset.value, focus=false) {
  active?.abort()
  active = new AbortController()
  const signal = active.signal
  loading.value = true
  error.value = ''
  page.value = metric.value = undefined
  offset.value = start
  try {
    if (metricId) {
      const current = await metricApi.detail(metricId, applied.value.period, signal)
      if (signal.aborted) return
      metric.value = current
    } else {
      const found = await metricApi.list(applied.value, start, limit, signal)
      if (signal.aborted) return
      if (!found.data.length && start > 0) return void load(0,focus)
      page.value = found
    }
    emit('remember', {...context(), metricId})
    loading.value = false
    await nextTick()
    if (signal.aborted) return
    const target = restore && results.value?.querySelector<HTMLElement>('[data-metric="'+ CSS.escape(restore) +'"]')
    restore = undefined
    if (target) {
      target.focus({preventScroll:true})
      target.scrollIntoView({block:'nearest'})
    } else if (focus) {
      results.value?.focus({preventScroll:true})
      results.value?.scrollIntoView({block:'start'})
    } else if (metricId) {
      window.scrollTo({top:0})
      document.querySelector('main')?.scrollTo({top:0})
      profile.value?.focus({preventScroll:true})
    }
  } catch (cause) {
    if (signal.aborted) return
    if (isUnavailable(cause)) stale()
    else error.value = '暂时无法读取指标库，请检查统计日期或稍后重试。'
  } finally {
    if (!signal.aborted) loading.value = false
  }
}
onMounted(() => void load())
onBeforeUnmount(() => active?.abort())
</script>

<style scoped>
.library{overflow-wrap:anywhere}
button{border:0;background:none;color:inherit;cursor:pointer;padding:0}
button:disabled{opacity:.5;cursor:not-allowed}
h1,h2,h3,p,dl,dd{margin:0}
.dc-back{padding:0;font-size:14px;color:var(--dc-text-2)}
h1{font-size:23px;line-height:1.4}
.dc-title{font-size:28px;margin-top:6px}
.dc-subtitle{margin-top:8px}
h2{font-size:18px}
h2 small{color:var(--dc-primary-strong);margin-left:6px;font-size:13px}
h3{font-size:15px}
.toolbar,.query,.date,.list-head,.identity,.title,.tabs,.kinds,.meta,h3,.relation,.reference b,footer,.notice{display:flex;align-items:center;gap:10px}
.toolbar,.identity,.kinds,.tabs,.meta,.relation,.list-head,footer{flex-wrap:wrap}
.toolbar{padding:16px 20px;gap:16px;margin-bottom:18px}
input,.query,.primary{font:inherit;font-size:14px;min-width:0;border-radius:8px;border:1px solid var(--dc-border-strong);height:39px;padding:6px 11px;color:var(--dc-text)}
.date,.active-date,.list-head>span,footer{font-size:13px;color:var(--dc-text-2)}
.date input{background:white}
.query{flex:1 1 255px;color:var(--dc-text-2)}
.query input{background:none;border:0;outline:0;padding:0;flex:1}
.query:focus-within{border-color:var(--dc-primary);box-shadow:0 0 0 3px #2563eb12}
.primary{background:var(--dc-primary);border-color:var(--dc-primary);color:white;font-weight:650;padding-inline:18px}
.primary:hover{background:var(--dc-primary-strong)}
.link{color:var(--dc-primary-strong);font-size:14px}
.link:hover:not(:disabled){text-decoration:underline}
.active-date{margin-right:auto}
.active-date b{color:var(--dc-text);font-size:15px;padding-left:5px}
.notice,.warning{margin:12px 0;padding:12px 16px;border-radius:9px;color:#8a5011;background:#fff8e8}
.notice{justify-content:space-between}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:16px;align-items:start}
.browse{grid-template-columns:205px minmax(0,1fr)}
aside{display:grid;gap:15px;min-width:0}
.side{padding:18px}
.side h3 svg,.source h3 svg{color:var(--dc-primary)}
.topics{gap:12px;padding:18px 10px}
.topics h3{padding-inline:8px}
.topics button,.kinds button{border-radius:8px;font-size:14px;color:var(--dc-text-2);padding:7px 12px}
.topics button{width:100%;text-align:left;margin-top:2px;padding:9px 12px}
.topics>div{max-height:62vh;overflow:auto;scrollbar-width:thin}
.topics button:hover,.kinds button:hover,.metric-row:hover,.relation:hover,.reference:hover{background:#f6f9ff}
.topics button[aria-pressed=true],.kinds button[aria-pressed=true]{color:var(--dc-primary-strong);background:var(--dc-primary-soft);font-weight:650}
.topics button[aria-pressed=true]{box-shadow:inset 3px 0 var(--dc-primary)}
.main{padding:18px 20px;min-width:0;scroll-margin-top:80px}
.list-head{justify-content:space-between}
.kinds{margin:12px 0 15px;gap:5px}
.rows{overflow:hidden;border:1px solid var(--dc-border);border-radius:10px}
.grid{display:grid;grid-template-columns:minmax(0,1.85fr) minmax(0,1fr) minmax(0,1.45fr) minmax(0,1fr) 16px;gap:12px;align-items:center;width:100%;text-align:left}
.legend{font-size:13px;line-height:1.55;font-weight:650;color:#4a6484;background:#eff5ff;padding:11px 15px}
.metric-row{font-size:14px;border-top:1px solid var(--dc-border);padding:14px 15px;scroll-margin-top:76px}
.metric-row:focus-visible{outline-offset:-2px}
.grid>span,.title span{min-width:0}
.title b{font-size:15px}
.title code,.grid small{display:block;margin-top:4px}
.grid small,.reference small,.reference span{font-size:12px;color:var(--dc-text-2)}
.grid .review{color:#9e5b0c}
.position,.arrow,.metric-row:hover .title b,.relation:hover b,.reference:hover b{color:var(--dc-primary-strong)}
footer{justify-content:flex-end;margin-top:14px;gap:15px}
footer span{margin-right:auto}
.profile>div{min-width:0}
.profile{display:flex;gap:14px;padding:20px 22px;margin-bottom:16px}
.profile p,.related p,.side p,.source p{color:var(--dc-text-2);line-height:1.75;margin-top:9px;font-size:14px;white-space:pre-wrap}
.profile .meta{font-size:13px;margin-top:12px;color:var(--dc-text-2);gap:6px 0}
.meta span:not(:last-child){border-right:1px solid var(--dc-border-strong);padding-right:14px;margin-right:14px}
.tabs{gap:5px 24px;margin:0 0 16px;border-bottom:1px solid var(--dc-border-strong)}
.tabs button{margin-bottom:-1px;border-bottom:2px solid transparent;padding:0 0 11px;font-size:14px}
.tabs button[aria-pressed=true]{color:var(--dc-primary-strong);font-weight:650;border-color:var(--dc-primary)}
.facts{display:grid;grid-template-columns:92px minmax(0,1fr);font-size:14px}
.facts dt,.facts dd{padding-block:11px;border-bottom:1px solid var(--dc-border)}
.facts dt{color:var(--dc-text-2)}
.source{margin-top:18px;background:var(--dc-primary-soft);border-radius:10px;padding:16px}
.formula{margin-top:0}
.related{margin-top:20px}
.relation,.reference{width:100%;text-align:left;border-top:1px solid var(--dc-border);margin-top:10px;padding:12px 0;font-size:14px}
.reference{display:grid;gap:3px}
.reference b{justify-content:space-between}
.relation svg,.reference svg{margin-left:auto;flex:none;color:var(--dc-primary)}
@media(max-width:1240px){
  .browse{grid-template-columns:167px minmax(0,1fr)}
  .metric-row,.legend{padding-inline:10px;gap:9px}
  .metric-row .title :deep(.asset-icon){display:none}
}
@media(max-width:1100px){
  .layout{grid-template-columns:minmax(0,1fr)}
  .topics>div{display:flex;gap:4px;max-height:none;overflow:auto}
  .topics button{width:auto;flex:none;white-space:nowrap;padding:6px 11px}
  .topics button[aria-pressed=true]{box-shadow:none}
  .topics{padding:13px}
  .toolbar{gap:12px}
}
@media(max-width:720px){
  .main,.profile,.toolbar{padding:14px}
  .query,.active-date{flex:1 1 100%}
  .profile{gap:10px}
  .profile :deep(.asset-icon){display:none}
  .legend{display:none}
  .metric-row{grid-template-columns:1fr 1fr;gap:8px 12px;font-size:13px}
  .metric-row:first-child{border-top:0}
  .metric-row .title{grid-column:1/-1}
  .metric-row>span:nth-child(2){grid-column:1/-1;display:flex;align-items:center;gap:7px}
  .metric-row>span:nth-child(2) small{margin:0}
  .metric-row .arrow{display:none}
  .kinds button{padding:6px 8px;font-size:13px}
  .tabs{gap:8px 15px}
  .tabs button{font-size:13px}
  .facts{grid-template-columns:73px minmax(0,1fr)}
}
</style>
