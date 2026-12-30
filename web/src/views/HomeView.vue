<template>
  <div class="dc-page atlas-home">
    <div class="dc-container">
      <section class="atlas-hero">
        <div class="hero-lead">
          <span class="dc-eyebrow">✦ DATA INTELLIGENCE WORKSPACE</span>
          <h1>数据触手可及，<em>分析从此开始。</em></h1>
          <p>统一连接数仓资产、业务指标与统计制度。快速找数，理解口径，让 DataAgent 帮你生成可信 SQL。</p>
        </div>
        <div class="hero-art" aria-hidden="true">
          <div class="orbital-ring orbital-ring-a"></div><div class="orbital-ring orbital-ring-b"></div>
          <div class="data-node data-node-main"><Database :size="30"/><b>DATA</b></div>
          <div class="data-node data-node-up"><ChartNoAxesCombined :size="20"/><span>METRIC</span></div>
          <div class="data-node data-node-down"><Sparkles :size="21"/><span>AI AGENT</span></div>
          <span class="signal signal-a"></span><span class="signal signal-b"></span>
        </div>
        <div class="hero-content">
          <div class="hero-search">
            <Search :size="20"/>
            <input v-model="keyword" @input="updateSuggestions" @keydown.enter.prevent="submitSearch"
              placeholder="搜索数据集、字段、指标，或描述你的问题…"
              aria-label="数据资产检索与 DataAgent 统一入口"/>
            <button class="search-primary" @click="submitSearch">检索资产 <ArrowRight :size="16"/></button>
          </div>
          <div class="search-mode">
            <button class="mode-active" @click="submitSearch"><Search :size="14"/>查找资产</button>
            <button @click="askAgent"><Sparkles :size="14"/>向 DataAgent 提问</button>
            <span>Enter 搜索</span>
          </div>
          <div v-if="suggestions.length && !assetResults.length" class="search-suggestions" aria-label="资产联想">
            <div class="suggest-title">相关资产 · 点击直接查看</div>
            <RouterLink v-for="item in suggestions" :key="item.assetType+item.assetId"
              :to="assetRoute(item)" class="suggest-item">
              <AssetIcon :type="item.assetType" :size="18"/><span><b>{{item.title}}</b><code>{{item.technicalName}}</code></span><ArrowUpRight :size="15"/>
            </RouterLink>
          </div>
          <section v-if="resultsVisible" class="home-search-results" aria-live="polite">
            <div class="result-heading"><b>资产检索结果</b><span>{{ resultKeyword }} · {{resultTotal}} 项</span>
              <RouterLink :to="{name:'search',query:{q:resultKeyword}}">完整检索 <ArrowUpRight :size="14"/></RouterLink>
            </div>
            <p v-if="loadingSearch" class="dc-empty">正在检索数据资产…</p>
            <div v-else-if="!assetResults.length" class="dc-empty">未找到匹配的资产，请调整关键词或向 DataAgent 提问。</div>
            <RouterLink v-for="item in assetResults" :key="item.assetType+item.assetId"
              :to="assetRoute(item)" class="result-card">
              <AssetIcon :type="item.assetType" :size="19"/>
              <span><b>{{item.title}}</b><code>{{item.technicalName}}</code><small>{{item.snippet}}</small></span>
              <ArrowUpRight :size="16"/>
            </RouterLink>
          </section>
          <div class="hot"><span>试试搜索</span><button v-for="x in hot" :key="x" @click="quick(x)">{{x}}</button></div>
        </div>
      </section>
      <section class="quick-capabilities" aria-label="核心功能">
        <RouterLink to="/catalog" class="capability">
          <span class="cap-icon cap-blue"><Database :size="27"/></span>
          <span><b>数据集目录</b><small>按业务层级逐层浏览数据资产</small></span><ArrowUpRight :size="19"/>
        </RouterLink>
        <RouterLink to="/metrics" class="capability">
          <span class="cap-icon cap-purple"><ChartNoAxesCombined :size="27"/></span>
          <span><b>业务指标</b><small>指标字典、来源与统计口径</small></span><ArrowUpRight :size="19"/>
        </RouterLink>
        <RouterLink to="/code-tables" class="capability">
          <span class="cap-icon cap-cyan"><BookOpenCheck :size="27"/></span>
          <span><b>码表与词根</b><small>码值含义与字段词根</small></span><ArrowUpRight :size="19"/>
        </RouterLink>
        <RouterLink to="/agent" class="capability cap-agent">
          <span class="cap-icon cap-violet"><Sparkles :size="27"/></span>
          <span><b>DataAgent</b><small>问数、生成 SQL 和开发草案</small></span><ArrowUpRight :size="19"/>
        </RouterLink>
      </section>
      <div class="workspace-heading">
        <div><span class="dc-eyebrow">YOUR WORKSPACE</span><h2>继续你的工作</h2></div>
        <RouterLink to="/catalog">浏览数据集目录 <ArrowUpRight :size="14"/></RouterLink>
      </div>
      <div class="workspace-grid">
        <section class="dc-card recent-panel">
          <div class="panel-head"><div><h3>最近访问的资产</h3><p>从上次的数据集继续查看字段和口径</p></div><RouterLink to="/search">查看全部 <ArrowUpRight :size="14"/></RouterLink></div>
          <div v-if="recent.length" class="asset-list">
            <RouterLink v-for="item in recent" :key="item.assetId" :to="`/datasets/${item.assetId}`" class="recent-item">
              <AssetIcon type="TABLE" :size="19"/>
              <span><b>{{item.bizName}}</b><code>{{item.tableName}}</code></span>
              <span class="dc-chip">{{item.layerCode||'数据集'}}</span><ArrowRight :size="16"/>
            </RouterLink>
          </div>
          <div v-else class="dc-empty">暂无浏览记录。使用上方搜索发现你的第一个资产。</div>
        </section>
        <div class="workspace-side">
          <section class="dc-card chat-panel">
            <div class="panel-head"><div><h3>最近问数会话</h3><p>继续上次的数据分析</p></div><RouterLink to="/agent">全部会话</RouterLink></div>
            <div v-if="recentChats.length" class="chat-list">
              <RouterLink v-for="chat in recentChats" :key="chat.id" :to="{name:'agent',query:{conversationId:chat.id}}" class="recent-chat"><Sparkles :size="15"/><span>{{chat.title}}</span><ArrowUpRight :size="14"/></RouterLink>
            </div>
            <RouterLink v-else class="start-agent" to="/agent"><Sparkles :size="17"/>开启第一次智能问数<ArrowRight :size="15"/></RouterLink>
          </section>
          <section class="dc-card overview-panel">
            <div class="panel-head"><div><h3>数据资产概览</h3><p>当前已收录的资产类型</p></div><RouterLink to="/overview">详情</RouterLink></div>
            <div class="mini-stats">
              <div><strong>{{format(overview.tableCount)}}</strong><span>数据集</span></div>
              <div><strong>{{format(overview.columnCount)}}</strong><span>字段</span></div>
              <div><strong>{{format(overview.metricCount)}}</strong><span>指标</span></div>
              <div><strong>{{format(overview.codeTableCount)}}</strong><span>码表</span></div>
            </div>
          </section>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { ArrowRight, ArrowUpRight, BookOpenCheck, ChartNoAxesCombined, Database, Search, Sparkles } from 'lucide-vue-next'
import { activityApi, assetApi, agentApi, type SearchItem, type SearchSuggestion, type ServerAgentConversation } from '@/api/client'
import AssetIcon from '@/components/AssetIcon.vue'

const router = useRouter(); const keyword = ref(''); const hot = ['贷款余额','企业风险','region_code','监管报送']
const overview = reactive({ tableCount: 0, columnCount: 0, metricCount: 0, codeTableCount: 0 })
const recent = ref<any[]>([])
const recentChats = ref<ServerAgentConversation[]>([])
const suggestions = ref<SearchSuggestion[]>([])
const assetResults = ref<SearchItem[]>([])
const resultsVisible = ref(false)
const loadingSearch = ref(false)
const resultTotal = ref(0)
const resultKeyword = ref('')
let suggestionEpoch = 0
function assetRoute(item: {assetType: string;assetId: string;technicalName: string}) {
  const code = item.technicalName || item.assetId
  switch (item.assetType) {
    case 'TABLE': return {name: 'dataset', params: {id:item.assetId}}
    case 'COLUMN': return {name: 'field', params: {id:item.assetId}}
    case 'METRIC': return {name:'metric',params:{code}}
    case 'CODE_TABLE': return {name:'codeTable',params:{no:code}}
    case 'WORD_ROOT': return {name:'wordRoot',params:{root:code}}
    case 'STAT_SYSTEM': return {name:'statSystem',params:{code}}
    default: return {name:'search',query:{q:code}}
  }
}
async function updateSuggestions() {
  const key = keyword.value.trim()
  const request = ++suggestionEpoch
  assetResults.value=[]
  resultsVisible.value=false
  if (!key) {suggestions.value=[];return}
  try {
    const next = await assetApi.suggest(key, 6)
    if (request===suggestionEpoch) suggestions.value=next.filter(x=>x.assetType!=='STANDARD')
  } catch {if (request===suggestionEpoch) suggestions.value=[]}
}
async function submitSearch() {
  const query=keyword.value.trim()
  if (!query) return
  ++suggestionEpoch
  suggestions.value=[]
  resultsVisible.value=true
  loadingSearch.value=true
  resultKeyword.value=query
  try {
    const result = await assetApi.search(query,{limit:8})
    if (query===resultKeyword.value) {
      assetResults.value=result.items.filter(x=>x.assetType!=='STANDARD')
      resultTotal.value=result.total
    }
  } catch { assetResults.value=[]; resultTotal.value=0 }
  finally { loadingSearch.value=false }
}
function askAgent() {
  const q=keyword.value.trim()
  if (q) router.push({name:'agent',query:{q}})
  else router.push({name:'agent'})
}
function quick(value:string){ keyword.value=value; submitSearch() }
function format(v:number){ return Number(v||0).toLocaleString() }
onMounted(async()=>{
  try { Object.assign(overview, await assetApi.overview()) } catch {}
  if (localStorage.getItem('datacontrol_token')) {
    try { recentChats.value=(await agentApi.conversations()).slice(0, 4) } catch { /* optional */ }
  }
  try { recent.value = await activityApi.recent() as any[] } catch {
    try { recent.value = (await assetApi.tables({limit:4}) as any[]).slice(0,4) } catch {}
  }
})
</script>

<style scoped src="../styles/atlas-home.css"></style>
