<template>
  <div class="dc-page atlas-home">
    <div class="dc-container">
      <section class="atlas-hero">
        <div class="hero-lead"><span class="dc-eyebrow">✦ DATA INTELLIGENCE WORKSPACE</span><h1>数据资产工作台</h1></div>
        <div class="hero-art" aria-hidden="true">
          <div class="orbital-ring orbital-ring-a"></div><div class="orbital-ring orbital-ring-b"></div>
          <div class="data-node data-node-main"><Database :size="30"/><b>DATA</b></div>
          <div class="data-node data-node-up"><ChartNoAxesCombined :size="20"/><span>METRIC</span></div>
          <div class="data-node data-node-down"><Sparkles :size="21"/><span>AI AGENT</span></div>
          <span class="signal signal-a"></span><span class="signal signal-b"></span>
        </div>
        <div class="hero-content">
          <form class="hero-search" role="search" @submit.prevent="submitSearch">
            <Search :size="20" aria-hidden="true"/>
            <input v-model="keyword" @input="suggest" @keydown.esc="clearResults" maxlength="128"
              placeholder="搜索数据集、字段、指标、码值或统计制度"
              aria-label="数据资产检索与 DataAgent 统一入口"/>
            <kbd aria-hidden="true">{{shortcut}}</kbd>
            <button type="submit" class="search-primary">检索资产 <ArrowRight :size="16"/></button>
          </form>
          <div class="search-mode">
            <button class="mode-active" @click="submitSearch"><Search :size="14"/>查找资产</button>
            <button v-if="agent.available" @click="navigate('agent',{q:keyword.trim(),period})"><Sparkles :size="14"/>向 Data Agent 提问</button>
          </div>
          <div class="hero-links">
            <div v-if="hot.length" class="hot"><span>常用检索</span>
              <button v-for="term in hot" :key="term" @click="quick(term)">{{term}}</button>
            </div>

          </div>
          <section v-if="pendingPreview" class="search-suggestions"
            aria-label="资产检索结果" aria-live="polite">
            <div class="result-heading">
              <b>快速匹配</b>
              <span v-if="!searching && !searchError">{{ datasetTotal }} 张表 · {{ reportMatches }} 个表项<template v-if="metricMatches!==undefined"> · {{metricMatches}} 个指标</template></span>
              <button class="link" aria-label="关闭检索结果" @click="clearResults"><X :size="16"/></button>
            </div>
            <p v-if="searching" class="dc-empty">正在检索数据资产…</p>
            <p v-else-if="searchError" class="dc-empty" role="alert">快速匹配暂不可用，按回车可分类型检索。</p>
            <p v-else-if="!results.length" class="dc-empty">快捷预览暂无匹配。按回车继续搜索码表和统计制度。</p>
            <button v-for="row in results" :key="row.type + row.id"
              class="row-action suggest-item" @click="open(row)">
              <AssetIcon :type="row.type" :size="19"/>
              <span><b>{{row.name}}</b><code>{{row.meta}}</code><small v-if="row.detail">{{row.detail}}</small></span>
              <ArrowUpRight :size="16"/>
            </button>
            <div class="see-more"><button class="link" @click="submitSearch">查看所有类型的检索结果 <ArrowUpRight :size="14"/></button></div>
          </section>
        </div>
      </section>
      <section class="quick-capabilities" aria-label="核心功能">
        <button class="capability" @click="navigate('assets')">
          <span class="cap-icon cap-blue"><FolderTree :size="23"/></span>
          <span><b>数据集目录</b><small>按业务主题找表和字段</small></span><ChevronRight :size="19"/>
        </button>
        <button class="capability" @click="navigate(metricsEnabled===false?'definitions':'metrics',{period})">
          <span class="cap-icon cap-purple"><ChartNoAxesCombined :size="23"/></span>
          <span><b>{{metricsEnabled===false?'统计制度':'指标库'}}</b><small>{{metricsEnabled===false?'查找制度依据与适用表项':'查口径，判断能否复用'}}</small></span><ChevronRight :size="19"/>
        </button>
        <button class="capability" @click="navigate('codes')">
          <span class="cap-icon cap-cyan"><BookOpenCheck :size="23"/></span>
          <span><b>码表</b><small>查编码、含义与引用字段</small></span><ChevronRight :size="19"/>
        </button>
        <button class="capability cap-agent" @click="navigate(agent.available?'agent':'overview',{period})">
          <span class="cap-icon cap-violet"><Sparkles :size="23"/></span>
          <span><b>{{agent.available?'Data Agent':'数据概览'}}</b><small>{{agent.available?'提问与分析':'浏览资产分布'}}</small></span><ChevronRight :size="18"/>
        </button>
      </section>
      <div class="workspace-grid">
        <section class="dc-card recent-panel">
          <div class="panel-head">
            <div><h3>{{discovery?.recent.length || chats.length ? '继续上次工作' : '本期报送来源'}}</h3></div>
            <button class="link" @click="navigate('reports',{period})">全部表项 <ChevronRight :size="14"/></button>
          </div>
          <div v-if="sources.length || discovery?.recent.length || chats.length" class="asset-list">
            <button v-for="item in recentMetrics" :key="item.id" class="recent-item row-action"
              @click="navigate('metrics',{period,metricId:item.id})">
              <AssetIcon type="METRIC" :size="20"/>
              <span><b>{{item.name}}</b><code>最近访问　/　{{item.code}} · {{item.topic}}</code></span>
              <span class="row-meta">指标库</span><ChevronRight :size="16"/>
            </button>
            <button v-if="chats[0] && agent.available" class="recent-item row-action" @click="navigate('agent',{runId:chats[0].id,period:chats[0].period})">
              <span class="activity-icon"><Sparkles :size="19"/></span>
              <span><b>{{chats[0].label}}</b><code>最近会话　/　{{chats[0].period}}</code></span>
              <span class="row-meta">Data Agent</span><ChevronRight :size="16"/>
            </button>
            <button v-if="firstReport" class="recent-item row-action" @click="navigate('reports',{period,itemId:firstReport.itemId})">
              <span class="activity-icon report-icon"><Table2 :size="19"/></span>
              <span><b>{{firstReport.reportName}}</b><code>{{firstReport.reportCode}} · {{firstReport.position}}　/　{{firstReport.name}}</code></span>
              <span class="row-meta">本期表项</span><ChevronRight :size="16"/>
            </button>
            <button v-for="row in sourceRows" :key="row.datasetId" class="recent-item row-action"
              @click="navigate('assets',{assetId:row.datasetId})">
              <AssetIcon type="TABLE" :size="19"/>
              <span><b>{{row.name}}</b><code>报送来源　/　{{row.tableName}} · {{row.columnName}}</code></span>
              <span class="row-meta">{{row.reportCode}} · {{row.position}}</span><ChevronRight :size="16"/>
            </button>
          </div>
          <p v-else class="dc-empty">{{reportError ? '暂时无法读取报送来源。' : reports ? '当前统计日无适用表项。' : '正在读取报送来源…'}}</p>
        </section>
        <div class="workspace-side">
          <PortalAttention class="dc-card" @navigate="(page,context)=>emit('navigate',page,context)"/>
          <section class="dc-card overview-panel">
            <div class="panel-head"><div><h3>数据资产概览</h3></div>
              <button class="link" aria-label="当前可见范围详情" @click="navigate('overview')">当前可见范围 <ChevronRight :size="14"/></button>
            </div>
            <div class="mini-stats">
              <div><strong>{{format(overview?.datasets)}}</strong><span>数据集</span></div>
              <div><strong>{{format(overview?.fields)}}</strong><span>字段</span></div>
              <div><strong>{{format(overview?.data?.length)}}</strong><span>目录</span></div>
              <div><strong>{{format(reports?.total)}}</strong><span>生效表项</span></div>
            </div>
          </section>
        </div>
      </div>
      <section v-if="metricsEnabled && discovery?.systems?.length" class="dc-card metric-start" aria-label="常用指标">
        <div class="business-links">
          <h3><ChartNoAxesCombined :size="17"/>指标体系</h3>
          <div>
            <button v-for="group in discovery.systems" :key="group.code"
              @click="navigate('metrics',{period, metricSystem:group.code})">{{group.name}} <small>{{group.count}}</small></button>
          </div>
          <button class="link" @click="navigate('metrics',{period})">全部 {{discovery.total}} 项 <ArrowUpRight :size="14"/></button>
        </div>
        <div v-if="discovery.rankings?.length" class="business-links">
          <h3>近 7 日热门</h3>
          <div>
            <button v-for="item in discovery.rankings.slice(0,4)" :key="item.id"
              :title="item.code" @click="navigate('metrics',{period,metricId:item.id})">{{item.name}}</button>
          </div>
          <button class="link" @click="navigate('metrics',{period,metricView:'rankings'})">访问排名 <ArrowUpRight :size="14"/></button>
        </div>
      </section>
      <section v-if="agent.available" class="dc-card chat-panel">
        <div class="panel-head">
          <div><h3>最近问数会话</h3><p>继续过去 24 小时的口径核对</p></div>
          <button class="link" @click="navigate('agent')">全部会话</button>
        </div>
        <div v-if="chats.length" class="chat-list">
          <button v-for="chat in chats" :key="chat.id" class="recent-chat row-action" @click="navigate('agent',{ runId: chat.id, period:chat.period })">
            <Sparkles :size="15"/><span>{{chat.label}} · {{chat.period}}</span><ArrowUpRight :size="14"/>
          </button>
        </div>
        <button v-else class="start-agent row-action" @click="navigate('agent')"><Sparkles :size="17"/>开始智能问数<ArrowRight :size="15"/></button>
      </section>
      <section v-else-if="reports?.data.length" class="dc-card chat-panel">
        <div class="panel-head">
          <div><h3>本期报送口径</h3><p>查看适用版本与制度依据</p></div>
          <button class="link" @click="navigate('reports',{period})">全部口径</button>
        </div>
        <div class="chat-list">
          <button v-for="row in reports.data.slice(0,3)" :key="row.itemId" class="recent-chat row-action"
            @click="navigate('reports',{period,itemId:row.itemId})">
            <BookOpenCheck :size="15"/><span>{{row.reportCode}} · {{row.name}}</span><ArrowUpRight :size="14"/>
          </button>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useCapabilities } from '@/api/portalCapabilities'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowRight, ArrowUpRight, BookOpenCheck, ChartNoAxesCombined, FolderTree, Table2, ChevronRight, Search, Sparkles, X } from 'lucide-vue-next'
import { http, scopedAssetApi, type ScopedCatalogIndex, type ScopedDataset } from '@/api/client'
import { reportApi, today, type Report, type ReportPage } from '@/api/scopedReports'
import { metricApi, type MetricDiscovery } from '@/api/metricLibrary'
import type { NavigationRequest as Request, Section } from '@/api/portalNavigation'
import PortalAttention from './PortalAttention.vue'
import {Database} from 'lucide-vue-next'
import AssetIcon from '@/components/AssetIcon.vue'

const props=defineProps<{metricsEnabled?:boolean;period?:string}>()
type Page = 'metrics' | 'assets' | 'search' | 'reports' | 'agent' | 'definitions' | 'codes' | 'overview'
const discovery=ref<MetricDiscovery>()
const home=new AbortController()
type Chat = { id:string; label:string; period:string }
type Result = { id:string; name:string; meta:string; detail:string; type:'TABLE'|'METRIC'|'REPORT' }
const emit = defineEmits<{ navigate: [page: Section, request?: Request] }>()
function navigate(page:Page, request?:Request) { emit('navigate', page, request) }

const shortcut=/Mac|iPhone|iPad/.test(navigator.platform)?'⌘ K':'Ctrl K'
const keyword = ref('')
const overview = ref<ScopedCatalogIndex>()
const {access:agent}=useCapabilities()
const chats = ref<Chat[]>([])
const period = props.period || today()
const reports = ref<ReportPage<Report>>()
const reportError = ref(false)
const sources = computed(() => {
  const unique = new Map<string,Report>()
  for (const row of reports.value?.data || []) {
    if (!unique.has(row.datasetId)) unique.set(row.datasetId,row)
    if (unique.size === 4) break
  }
  return [...unique.values()]
})
const firstReport=computed(()=>reports.value?.data[0])
const recentMetrics=computed(()=>discovery.value?.recent.slice(0,chats.value.length?1:2) || [])
const sourceRows=computed(()=>sources.value.slice(0,3-recentMetrics.value.length-(chats.value.length?1:0)))
const hot = computed(() => {
  const names = (reports.value?.data || []).map(row => row.name)
  const folders = (overview.value?.data || []).map(row => row.name)
  return [...new Set([...names.slice(0,2), ...folders, ...names])].filter(term => term && term.length <= 10).slice(0,4)
})
function format(value?:number) { return typeof value === 'number' ? value.toLocaleString() : '—' }

const results = ref<Result[]>([])
const pendingPreview = ref(false)
const searching = ref(false)
const searchError = ref(false)
const datasetTotal = ref(0)
const reportMatches = ref(0), metricMatches=ref<number>()
let debounce: number | undefined
let pending: AbortController | undefined
function clearResults() {
  window.clearTimeout(debounce)
  pending?.abort()
  pendingPreview.value = false
  searching.value = searchError.value = false
  results.value = []
}
function suggest() {
  clearResults()
  if (keyword.value.trim()) debounce = window.setTimeout(() => lookup(), 250)
}
function submitSearch() {
  clearResults()
  navigate('search',{q:keyword.value.trim(),period})
}
function quick(term: string) {
  keyword.value = term
  submitSearch()
}
function open(row: Result) {
  if (row.type === 'TABLE') navigate('assets', {assetId: row.id})
  else if(row.type==='METRIC') navigate('metrics',{period,metricId:row.id})
  else navigate('reports',{period, itemId: row.id})
}
async function lookup() {
  const q = keyword.value.trim()
  const limit = 3
  const controller = new AbortController()
  pending = controller
  pendingPreview.value = true
  searching.value = true
  try {
    const [datasets, items, indicators] = await Promise.all([
      http.get<{data: ScopedDataset[]; total: number}>('/scoped/datasets', {params:{q,limit}, signal:controller.signal}),
      http.get<ReportPage<Report>>('/scoped/reports/items', {params:{q,limit,period}, signal:controller.signal}),
      props.metricsEnabled?http.get<import('@/api/metricLibrary').MetricPage>('/scoped/metrics',
        {params:{q,limit,period},signal:controller.signal}).catch(()=>null):null,
    ])
    if (controller.signal.aborted) return
    datasetTotal.value = datasets.data.total
    reportMatches.value = items.data.total
    const tables = datasets.data.data.map((row):Result => ({
      id: row.assetId, name: row.bizName || row.tableName, type:'TABLE', meta: row.tableName,
      detail: row.matchedFields?.map(f => f.cnName || f.columnName).join('、') || row.layerCode,
    }))
    const reportItems = items.data.data.map((row):Result => ({
      id: row.itemId, name: row.name, type:'REPORT', meta: row.reportCode + ' · ' + row.itemCode + ' · ' + row.reportName,
      detail: row.geography + ' · ' + row.unit + ' · ' + row.grain,
    }))
    metricMatches.value=indicators?.data.total
    const metrics=indicators?.data.data.map((row):Result=>({
      id:row.id, name:row.name, type:'METRIC', meta:'指标 · '+row.code,
      detail:[row.systemName,row.topic,row.geography,row.unit,row.matchReasons?.join('、')].filter(Boolean).join(' · '),
    })) || []
    results.value = [...metrics, ...tables, ...reportItems]
  } catch {
    if (!controller.signal.aborted) searchError.value = true
  } finally {
    if (!controller.signal.aborted) searching.value = false
  }
}
let chatEpoch=0
async function loadAgent() {
  const current=++chatEpoch
  try {
    if(!agent.value.available){chats.value=[];return}
    const rows=(await http.get<{data:Chat[]}>('/scoped/guidance')).data.data
    if(current===chatEpoch && agent.value.available) chats.value=rows.slice(0,3)
  } catch { if(current===chatEpoch)chats.value=[] }
}
watch(agent,loadAgent)
onMounted(() => {
  if(props.metricsEnabled)void metricApi.discovery(period,7,undefined,home.signal)
    .then(data=>{if(!home.signal.aborted && data?.systems?.length)discovery.value=data})
    .catch(()=>{discovery.value=undefined})
  void scopedAssetApi.catalogs().then(r=>{overview.value = r}).catch(()=>{overview.value=undefined})
  void reportApi.items({period},0,8).then(page=>{reports.value = page}).catch(()=>{reportError.value=true})
  void loadAgent()
})
onBeforeUnmount(()=>{++chatEpoch;home.abort();clearResults()})
</script>

<style scoped src="../styles/atlas-home.css"></style>
<style scoped>
.atlas-home{padding:22px 0 0;min-height:auto}
.atlas-hero{padding:26px 32px 23px;border-radius:16px;background:linear-gradient(113deg,#103b80,#1553b6 57%,#3883ed);box-shadow:none}
.hero-lead h1{font-size:27px;line-height:1.35;font-weight:650;margin:0}
.hero-content{margin-top:18px;max-width:1050px}
.hero-search{min-height:54px;border:0;padding:7px 8px 7px 16px;border-radius:10px;box-shadow:0 4px 18px #05245424}
.search-primary{height:40px;background:var(--dc-primary)}
.hero-links,.ask{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.ask{margin:13px 0 0 auto;background:none;border:none;color:white;cursor:pointer;font-size:14px}
.hot{margin-top:13px;gap:12px}.hot button{border:0;background:none;color:white;font-size:14px;padding:4px 6px}
.hot span{color:#dcecff;font-size:14px}
.capability{min-height:92px;padding:14px;gap:12px;border:1px solid var(--dc-border);background:#fff;border-radius:12px;box-shadow:var(--dc-shadow-sm)}
.cap-icon{width:44px;min-width:44px;height:44px;border-radius:11px;border:0;box-shadow:none}
.cap-report{background:#e7faf4;color:#008569}.cap-cyan{background:#fff6e6;color:#a65e10}
.capability b{font-size:16px}.capability small{font-size:13px;color:#506984}
.workspace-grid{margin-top:18px;gap:18px}
.recent-item{min-height:66px}
@media(max-width:720px){.atlas-hero{padding:20px 15px}.hero-lead h1{font-size:22px}.hot{gap:5px}.hot button{font-size:13px}.capability{padding:10px;gap:6px;min-height:72px}.cap-icon{min-width:32px;width:32px;height:34px}.capability b{font-size:14px}.capability small,.capability>svg{display:none}}

.atlas-hero:after{right:0}
.hero-lead h1 em{display:inline-block}
.hero-search input{overflow:hidden;text-overflow:ellipsis}
.search-mode{flex-wrap:wrap}
.row-action,.link{appearance:none;border:0;background:none;text-align:left;cursor:pointer;padding:0;color:inherit}
.row-action{width:100%}
.capability{cursor:pointer;text-align:left}
.link{display:inline-flex;align-items:center;gap:4px;color:var(--dc-primary);font-weight:620;font-size:13px;white-space:nowrap}
.link:hover{text-decoration:underline}
.result-heading .link{margin-left:auto}
.see-more{display:flex;gap:15px;flex-wrap:wrap;justify-content:flex-end;margin-top:8px}
.row-action.recent-item,.row-action.recent-chat,.row-action.suggest-item,.row-action.result-card{border-top:1px solid #eef3fa}
.recent-item.row-action{padding:11px 0}
.recent-chat.row-action{color:#58708c;padding:10px 3px}
.start-agent.row-action{color:var(--dc-primary);padding:10px 0}
.suggest-item.row-action,.result-card.row-action{padding:8px 5px}
.row-action:hover{color:var(--dc-primary);background:#f6faff}
.row-action b,.row-action small,.dc-chip{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dc-chip{max-width:39%;display:inline-block}
.mini-stats strong{font-size:clamp(17px,1.65vw,27px);overflow-wrap:anywhere}
@media(min-width:901px){.hero-content{width:69%}.hero-lead{max-width:calc(100% - 225px)}}
@media(min-width:1181px) and (max-width:1340px){.quick-capabilities{grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.capability{gap:10px;padding:14px 12px}.cap-icon{width:43px;height:43px;min-width:43px}.capability>svg{display:none}}
@media(min-width:901px) and (max-width:1180px){
  .hero-art{transform:scale(.78);transform-origin:right center;right:18px}
  .hero-content{width:calc(100% - 186px)}
  .hero-lead{max-width:calc(100% - 170px)}
}
@media(max-width:900px){.atlas-hero:after{display:none}}
@media(max-width:480px){.hero-lead h1{font-size:24px}.hero-search input{font-size:15px}.hero-lead .dc-eyebrow{font-size:11px;letter-spacing:.08em}.search-mode button{padding:6px 7px}}
</style>

<style scoped>
.metric-start{margin-top:16px;padding:10px 20px}
.business-links{display:flex;align-items:center;gap:14px;padding:6px 0}
.business-links+.business-links{border-top:1px solid var(--dc-border);padding-top:10px}
.business-links h3{font-size:14px;display:flex;align-items:center;gap:7px;margin:0;min-width:88px}
.business-links h3 svg{color:var(--dc-primary)}
.business-links>div{display:flex;flex:1;align-items:center;gap:6px;flex-wrap:wrap}
.business-links>div button{background:#f3f7fe;color:#426188;cursor:pointer;padding:6px 10px;border:none;border-radius:6px;font-size:13px;overflow-wrap:anywhere}
.business-links>div button:hover{background:#e5efff;color:var(--dc-primary)}
.business-links small{margin-left:4px;font-size:12px;font-variant-numeric:tabular-nums;color:#587799}
@media(max-width:780px){.business-links{flex-wrap:wrap;gap:8px}.business-links>div{order:3;flex-basis:100%}.business-links .link{margin-left:auto}}

.hero-search kbd{background:#fff;border:1px solid var(--dc-border);padding:1px 7px;border-radius:5px;font-size:12px;color:#637b99;margin-right:8px}
.workspace-grid{grid-template-columns:minmax(0,1.42fr) minmax(340px,1fr);align-items:stretch}
.workspace-side{grid-template-rows:1fr auto}
.recent-panel,.overview-panel,.chat-panel{padding:18px 22px}
.recent-panel{display:flex;flex-direction:column}
.panel-head{align-items:center;margin-bottom:12px}
.panel-head h3{margin:0;font-size:17px}
.asset-list{flex:1;display:grid;grid-auto-rows:minmax(66px,1fr)}
.recent-item.row-action{padding:10px 2px}
.recent-item>svg,.row-meta{color:#566e8b;font-size:13px}
.recent-item code{font-size:13px;font-family:inherit;line-height:1.45;color:#576f8e}
.activity-icon,.recent-item :deep(.asset-icon){width:37px;height:37px;min-width:37px;display:grid;place-items:center;border:0;border-radius:10px;box-shadow:none}
.activity-icon{color:#731ddd;background:#f2eaff}
.report-icon{color:#027961;background:#e0f9ef}
.mini-stats div{padding:2px 0}
.mini-stats strong{color:#183b67;font-size:clamp(20px,1.65vw,27px)}
.business-links h3{border-right:1px solid var(--dc-border);padding-right:18px;font-size:15px}
.business-links>div button{font-size:14px;background:none;color:#395575}
.chat-panel{margin-top:16px}
.chat-panel .panel-head{margin:0}
.chat-panel .panel-head>div{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.chat-list{grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr));gap:4px 22px}
.chat-list .recent-chat{margin-top:10px;padding:10px 0 2px;min-width:0}
.chat-list .recent-chat svg:first-child{color:var(--dc-primary)}
@media(min-width:1600px){.atlas-hero{padding:32px 38px 28px}.hero-lead h1{font-size:30px}.workspace-art{width:32%;height:100%}.capability{padding-inline:20px}.asset-list{grid-auto-rows:minmax(74px,1fr)}}
@media(max-width:1180px){.workspace-grid{grid-template-columns:minmax(0,1.2fr) minmax(315px,1fr)}.row-meta{display:none}.quick-capabilities{grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}.capability>svg{display:none}.capability{padding:12px;gap:8px}.capability small{font-size:12px}.cap-icon{min-width:36px;width:36px;height:38px}}
@media(max-width:950px){.workspace-grid{grid-template-columns:minmax(0,1fr)}.quick-capabilities{grid-template-columns:repeat(2,minmax(0,1fr))}.capability{min-height:78px}}
@media(max-width:720px){.hero-search kbd,.row-meta{display:none}.mini-stats{grid-template-columns:repeat(4,minmax(0,1fr))}.mini-stats strong{font-size:18px}.mini-stats span{font-size:12px}.capability{align-items:center;flex-direction:row;min-height:66px;padding:10px}.recent-panel,.overview-panel,.chat-panel{padding:15px}.hero-lead h1{font-size:21px}.hero-search{gap:8px}.hot{margin-top:8px}.hero-links{gap:0}.atlas-hero:after{display:none}.workspace-grid,.quick-capabilities,.metric-start,.chat-panel{margin-top:12px}.workspace-grid,.workspace-side{gap:12px}.business-links h3{border:0}}
</style>

<style scoped>
.atlas-home .atlas-hero{position:relative;overflow:visible;isolation:isolate;padding:39px 45px 28px;border-radius:22px;background:linear-gradient(119deg,#14376d 0%,#1e50a7 54%,#3278e2 100%);border:1px solid #2464bc;box-shadow:0 22px 50px rgba(27,78,156,.2)}
.atlas-home .atlas-hero:before{content:'';position:absolute;inset:0;z-index:-1;opacity:.32;border-radius:22px;background-image:linear-gradient(rgba(255,255,255,.09) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.09) 1px,transparent 1px);background-size:29px 29px;mask-image:linear-gradient(to left,#000,transparent 72%)}
.atlas-home .atlas-hero:after{content:'';position:absolute;right:-35px;top:-100px;width:480px;height:380px;z-index:-1;background:radial-gradient(circle,rgba(126,195,255,.3),transparent 68%);pointer-events:none}
.atlas-home .hero-lead{position:relative;z-index:2;max-width:860px}
.atlas-home .hero-lead .dc-eyebrow{color:#b5d9ff;font-size:13px;letter-spacing:.14em}
.atlas-home .hero-lead h1{font-size:39px;line-height:1.32;color:#fff;margin:11px 0 11px;letter-spacing:-.035em;text-shadow:0 2px 12px rgba(0,0,0,.06)}
.atlas-home .hero-lead h1 em{font-style:normal;color:#bce7ff}
.atlas-home .hero-lead p{font-size:15px;color:#d4e7ff;line-height:1.85;max-width:660px}
.atlas-home .hero-content{max-width:880px;position:relative;z-index:2;margin-top:28px}
.atlas-home .hero-search{min-height:65px;padding:8px 9px 8px 17px;background:#fff;border-radius:13px;border:2px solid rgba(255,255,255,.85);box-shadow:0 14px 30px rgba(7,34,86,.21)}
.atlas-home .hero-search input{font-size:16px;color:#1c3559}
.atlas-home .search-primary{height:45px;font-size:14px;padding:0 21px;border-radius:9px;background:linear-gradient(110deg,#2866eb,#4e8ef6)}
.atlas-home .search-mode{margin:13px 0 0}
.atlas-home .search-mode button{color:#e1edff;font-size:13px;padding:7px 12px}
.atlas-home .search-mode .mode-active{background:rgba(255,255,255,.22);color:#fff}
.atlas-home .search-mode button:hover{background:rgba(255,255,255,.14);color:white}
.atlas-home .search-mode>span{color:#c4ddfa}
.atlas-home .atlas-hero .hot{margin-top:17px}
.atlas-home .atlas-hero .hot span{color:#c2d8f5;font-size:13px}
.atlas-home .atlas-hero .hot button{background:rgba(255,255,255,.13);color:#e8f3ff;border:1px solid rgba(255,255,255,.23);font-size:13px;padding:6px 12px}
.atlas-home .atlas-hero .hot button:hover{background:rgba(255,255,255,.24);color:#fff}
.atlas-home .hero-art{position:absolute;right:30px;top:12px;width:255px;height:255px;pointer-events:none;opacity:.9}
.atlas-home .orbital-ring{position:absolute;border:1px dashed rgba(197,227,255,.37);border-radius:50%;inset:18px}
.atlas-home .orbital-ring-b{inset:52px;border-style:solid;border-color:rgba(174,218,255,.23)}
.atlas-home .data-node{position:absolute;display:flex;gap:4px;align-items:center;justify-content:center;flex-direction:column;color:#fff;border:1px solid rgba(230,247,255,.32);background:rgba(255,255,255,.12);backdrop-filter:blur(12px);box-shadow:0 10px 22px rgba(1,27,90,.22)}
.atlas-home .data-node-main{top:87px;left:88px;width:82px;height:82px;border-radius:23px;background:rgba(112,197,255,.22)}
.atlas-home .data-node-main b{font-size:12px;letter-spacing:.1em}
.atlas-home .data-node-up,.atlas-home .data-node-down{width:76px;height:68px;border-radius:16px}
.atlas-home .data-node-up{top:24px;right:11px}.data-node-down{bottom:22px;left:0}
.atlas-home .data-node span{font-size:10px;letter-spacing:.08em;font-weight:760}
.atlas-home .signal{position:absolute;width:8px;height:8px;border-radius:50%;background:#7bdcff;box-shadow:0 0 0 8px rgba(123,220,255,.11)}
.atlas-home .signal-a{top:50px;left:40px}.signal-b{bottom:35px;right:38px}
.atlas-home .quick-capabilities{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:15px;margin-top:19px}
.atlas-home .capability{display:flex;align-items:center;gap:13px;min-width:0;min-height:117px;padding:18px 15px;background:linear-gradient(150deg,#fff,#f8fbff);border:1px solid #cfe0f6;border-radius:16px;box-shadow:0 8px 21px rgba(38,82,154,.09);transition:transform .18s,border-color .18s,box-shadow .18s}
.atlas-home .capability:hover{transform:translateY(-3px);border-color:#95b9f6;box-shadow:0 14px 33px rgba(32,84,166,.16)}
.atlas-home .capability>span:nth-child(2){display:grid;gap:5px;flex:1;min-width:0}
.atlas-home .capability b{font-size:17px;color:#1b365d;font-weight:770}
.atlas-home .capability small{font-size:13px;color:#627895;line-height:1.55}
.atlas-home .capability>svg{color:#9badc4;flex:none}
.atlas-home .cap-icon{width:53px;height:53px;min-width:53px;display:grid;place-items:center;border-radius:15px;border:1px solid rgba(35,98,185,.10);box-shadow:inset 0 1px white,0 8px 19px rgba(48,100,179,.1)}
.atlas-home .cap-blue{background:linear-gradient(145deg,#deebff,#edf5ff);color:#2866ed}
.atlas-home .cap-purple{background:linear-gradient(145deg,#eee7ff,#f6f0ff);color:#7955da}
.atlas-home .cap-cyan{background:linear-gradient(145deg,#d9f6ff,#eafcff);color:#1689b5}
.atlas-home .cap-violet{background:linear-gradient(145deg,#e5e9ff,#f2edff);color:#7255db}
.atlas-home .cap-agent{background:linear-gradient(125deg,#eef2ff,#fff)}
.atlas-home .atlas-hero{padding:30px 40px 27px;overflow:hidden}
.atlas-home .atlas-hero:after{right:0;top:-60px}
.atlas-home .hero-content{width:calc(100% - 250px);margin-top:20px}
.atlas-home .hero-lead h1{font-size:31px;margin:8px 0 0;color:white}
.atlas-home .hero-lead .dc-eyebrow{font-size:12px}
.atlas-home .hero-art{top:50%;right:4%;transform:translateY(-50%)}
.atlas-home .hero-art .data-node-main svg{width:30px;height:30px}
.atlas-home .hero-art .data-node-up svg,.atlas-home .hero-art .data-node-down svg{width:21px;height:21px}
.atlas-home .atlas-hero .hero-search{max-width:none;width:100%;margin:0;min-height:62px;height:auto;gap:12px}
.atlas-home .hero-search input[type=search]{font-size:15px;height:40px}
.atlas-home .hero-search button.search-primary{background:linear-gradient(110deg,#2866eb,#4e8ef6);color:white;white-space:nowrap;padding:0 18px}
.atlas-home .hero-search button.search-primary:hover{background:#1f59d8}
.atlas-home .atlas-hero .search-mode{margin-top:11px}
.atlas-home .atlas-hero .hot{margin-top:12px}
.atlas-home .quick-capabilities{margin:20px 0 0;position:relative}
.atlas-home .cap-icon svg{height:26px;width:26px}
.atlas-home .capability{min-height:106px;cursor:pointer}.atlas-home .capability:hover b{color:#1c5ccc}
@media(max-width:1200px){.atlas-home .quick-capabilities{grid-template-columns:repeat(2,minmax(0,1fr))}.atlas-home .hero-art{display:none}.atlas-home .hero-content{width:100%}}
@media(max-width:720px){.atlas-home .atlas-hero{padding:18px 14px}.atlas-home .hero-lead h1{font-size:23px}.atlas-home .capability{padding:10px;gap:6px;min-height:74px}.atlas-home .cap-icon{min-width:34px;width:34px;height:34px}.atlas-home .capability b{font-size:14px}.atlas-home .capability small,.atlas-home .capability>svg{display:none}.atlas-home .hero-search button.search-primary{padding:0 8px}}
</style>
