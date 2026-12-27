<template>
  <div class="dc-page atlas-home">
    <div class="dc-container">
      <section class="atlas-hero">
        <div class="hero-lead"><h1>查找数据资产，核对报送口径</h1></div>
        <WorkspaceArt/>
        <div class="hero-content">
          <form class="hero-search" role="search" @submit.prevent="submitSearch">
            <Search :size="20" aria-hidden="true"/>
            <input v-model="keyword" @input="suggest" @keydown.esc="clearResults" maxlength="128"
              placeholder="搜索数据集、字段、指标或报表名称"
              aria-label="数据资产检索与 DataAgent 统一入口"/>
            <kbd aria-hidden="true">{{shortcut}}</kbd>
            <button type="submit" class="search-primary">检索资产 <ArrowRight :size="16"/></button>
          </form>
          <div class="hero-links">
            <div v-if="hot.length" class="hot"><span>试试搜索</span>
              <button v-for="term in hot" :key="term" @click="quick(term)">{{term}}</button>
            </div>
            <button v-if="agent.available && keyword.trim()" class="ask" @click="navigate('agent',{q:keyword.trim(),period})"><Sparkles :size="15"/>向 DataAgent 提问</button>
          </div>
          <section v-if="submitted || results.length" :class="submitted ? 'home-search-results' : 'search-suggestions'"
            aria-label="资产检索结果" aria-live="polite">
            <div class="result-heading">
              <b>{{submitted ? '资产检索结果' : '相关资产'}}</b>
              <span v-if="!searching && !searchError">{{ datasetTotal }} 张表 · {{ reportMatches }} 个表项<template v-if="metricMatches!==undefined"> · {{metricMatches}} 个指标</template></span>
              <button class="link" aria-label="关闭检索结果" @click="clearResults"><X :size="16"/></button>
            </div>
            <p v-if="searching" class="dc-empty">正在检索数据资产…</p>
            <p v-else-if="searchError" class="dc-empty" role="alert">检索暂时不可用，请稍后重试。</p>
            <p v-else-if="!results.length" class="dc-empty">没有匹配的资产或当前生效的口径。请调整关键词或变更统计日期。</p>
            <button v-for="row in results" :key="row.type + row.id" :class="submitted ? 'result-card' : 'suggest-item'"
              class="row-action" @click="open(row)">
              <AssetIcon :type="row.type" :size="19"/>
              <span><b>{{row.name}}</b><code>{{row.meta}}</code><small v-if="submitted">{{row.detail}}</small></span>
              <ArrowUpRight :size="16"/>
            </button>
            <div v-if="submitted" class="see-more">
              <button class="link" @click="navigate('search',{ q: keyword.trim() })">完整资产检索 <ArrowUpRight :size="14"/></button>
              <button v-if="metricsEnabled" class="link" @click="navigate('metrics',{q:keyword.trim(),period})">完整指标检索 <ArrowUpRight :size="14"/></button>
              <button class="link" @click="navigate('reports',{ q: keyword.trim(), period })">按统计日期查口径 <ArrowUpRight :size="14"/></button>
            </div>
          </section>
        </div>
      </section>
      <section class="quick-capabilities" aria-label="核心功能">
        <button class="capability" @click="navigate('assets')">
          <span class="cap-icon cap-blue"><FolderTree :size="23"/></span>
          <span><b>资产目录</b><small>按业务主题找表和字段</small></span><ChevronRight :size="19"/>
        </button>
        <button class="capability" @click="navigate(metricsEnabled===false?'definitions':'metrics',{period})">
          <span class="cap-icon cap-purple"><ChartNoAxesCombined :size="23"/></span>
          <span><b>{{metricsEnabled===false?'统计制度':'指标库'}}</b><small>{{metricsEnabled===false?'查找制度依据与适用表项':'查口径，判断能否复用'}}</small></span><ChevronRight :size="19"/>
        </button>
        <button class="capability" @click="navigate('reports',{period})">
          <span class="cap-icon cap-report"><Table2 :size="23"/></span>
          <span><b>报送专题</b><small>定位报表与单元格</small></span><ChevronRight :size="18"/>
        </button>
        <button class="capability" @click="navigate('standards')">
          <span class="cap-icon cap-cyan"><BookOpenCheck :size="23"/></span>
          <span><b>标准规范</b><small>查定义、码值和制度</small></span><ChevronRight :size="19"/>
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
import WorkspaceArt from './WorkspaceArt.vue'
import AssetIcon from '@/components/AssetIcon.vue'

const props=defineProps<{metricsEnabled?:boolean;period?:string}>()
type Page = 'metrics' | 'assets' | 'search' | 'reports' | 'agent' | 'definitions' | 'standards' | 'overview'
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
const submitted = ref(false)
const searching = ref(false)
const searchError = ref(false)
const datasetTotal = ref(0)
const reportMatches = ref(0), metricMatches=ref<number>()
let debounce: number | undefined
let pending: AbortController | undefined
function clearResults() {
  window.clearTimeout(debounce)
  pending?.abort()
  searching.value = submitted.value = searchError.value = false
  results.value = []
}
function suggest() {
  clearResults()
  if (keyword.value.trim()) debounce = window.setTimeout(() => lookup(false), 250)
}
function submitSearch() {
  clearResults()
  if (!keyword.value.trim()) return navigate('search')
  void lookup(true)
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
async function lookup(full:boolean) {
  const q = keyword.value.trim()
  const limit = full ? 5 : 3
  const controller = new AbortController()
  pending = controller
  submitted.value = full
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
