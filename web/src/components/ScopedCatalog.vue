<template>
  <DatasetDetailView v-if="full && detail" :key="detail.assetId" :scoped="detail" :initial-field="initialField"
    :validate="validate" :read-only="!!context?.asOf" @back="emit('leaveDetail')" :initial-tab="context?.detailTab" :back-label="backLabel"
    @navigate="(page,context)=>emit('navigate',page,context)" @expand-lineage="expandLineage" @state="detailState" @find="term=>emit('navigate','search',{q:term})"
    :period="context?.period" @run="(runId,period)=>emit('navigate','agent',{runId,period})">
    <template #context>
      <div v-if="context?.period" class="source-context">
        <span>报送统计日 <b>{{context.period}}</b><template v-if="context.asOf"> · 按 {{new Date(context.asOf).toLocaleString('zh-CN')}} 已知资料回看 · 只读</template></span>
        <el-button v-if="context.originItemId" link type="primary" @click="backToReport">返回原表项</el-button>
      </div>
    </template>
    <template #actions>
      <section class="dc-card impact-box">
        <span class="dc-eyebrow">REPORTS</span><h3>报送引用</h3>
        <p>仅核对已授权、同一来源表的生效表项。</p>
        <el-button type="primary" plain @click="impact">查看受影响的报送表项</el-button>
        <el-button v-if="access.work && !context?.asOf && !context?.originItemId" text @click="emit('navigate','agent',{datasetId:detail.assetId,period:context?.period})">起草字段定位草案</el-button>
        <p v-else-if="access.work && context?.originItemId && !context.asOf">需按报送口径起草时，请返回原表项核对版本。</p>
        <LinkedMetrics v-if="metricsEnabled && detail.layerCode==='ADS' && !context?.asOf"
          :dataset-id="detail.assetId" :period="context?.period" @open="target=>emit('navigate','metrics',target)"/>
      </section>
    </template>
    <template #relations="{openField,focusField,setFocus}">
      <ScopedRelations v-if="sectionState.lineage!=='idle'" ref="relationsPanel" :row="detail" :edges="lineage" :pages="lineagePages" :status="sectionState.lineage" @retry="loadSection('lineage')"
        :more="more.lineage!==null" :focus-field="focusField" @update:focus-field="setFocus"
        @more="loadSection('lineage',true)" @open="(id,field)=>id===activeId && field ? openField(field) : openAsset(id,true,true,field)">
        <template #contracts>
          <CorrectionForm v-if="!context?.asOf" :name="detail.tableName" :target="{kind:'lineage',targetId:detail.assetId}"/>
          <AssetContracts v-if="!context?.asOf" :asset-id="detail.assetId" :period="context?.period"
            @plan="day=>emit('navigate','agent',{openContract:true,datasetId:detail?.assetId,period:day})"/>
        </template>
      </ScopedRelations>
    </template>
    <template #rules>
      <section class="published">
        <h3>已发布业务规则</h3>
        <p v-if="context?.asOf">当前为历史查证模式，请从原表项查看当时的条款。</p>
        <p v-else-if="sectionState.rules==='error' && !published.length">业务规则加载失败 <el-button link type="primary" @click="loadSection('rules')">重试业务规则</el-button></p>
        <p v-else-if="sectionState.rules==='loading'">正在读取规则…</p>
        <p v-else-if="!published.length">暂无已发布规则</p>
        <details v-for="rule in published" v-else :key="rule.code" :open="published.length===1">
          <summary>{{rule.name}} · v{{rule.version}}</summary><p>{{rule.content}}</p>
        </details>
        <el-button v-if="more.rules!==null" link type="primary" :loading="sectionState.rules==='loading-more'"
          @click="loadSection('rules',true)">{{sectionState.rules==='error'?'加载失败，重试后续规则':'加载更多规则'}}</el-button>
      </section>
    </template>
  </DatasetDetailView>
  <div v-else-if="full && opening" class="dc-empty" role="status">正在读取资产详情…</div>
  <div v-else class="dc-page catalog-atlas" :class="{'atlas-search':searchView,'inspecting': searchView && !!activeId}">
    <div class="dc-container">
      <header class="dc-page-head catalog-head">
        <div class="catalog-heading">
          <h1 v-if="searchView" class="dc-title">表与字段检索</h1>
          <h1 v-else class="dc-title" aria-label="部门授权数据资产">资产目录</h1>
          <span v-if="!busy && total!==undefined" class="result-note" aria-live="polite">
            {{applied ? '“'+applied+'”匹配' : '当前范围共有'}} {{total}} 张授权表
          </span>
        </div>
        <form v-if="!searchView" class="dataset-tools" role="search" @submit.prevent="search">
          <el-input v-model="q" clearable :maxlength="128" :prefix-icon="Search" aria-label="检索目录内资产"
            placeholder="检索表名、字段名或中文名称" @clear="search"/>
          <button class="query-btn" type="submit">检索</button>
          <button class="reset-btn" type="button" @click="clearFilters">重置</button>
        </form>
        <button class="explore-link" @click="switchView">
          <Search :size="16"/>
          {{searchView ? '返回全局检索' : '跨类型检索'}} <ArrowUpRight :size="15"/>
        </button>
      </header>
      <section v-if="searchView" class="search-hero">
        <form class="search-box-wrap" role="search" @submit.prevent="search">
          <div class="search-box">
            <Search :size="23"/>
            <input v-model="q" type="search" aria-label="资产搜索" :maxlength="128"
              placeholder="检索表名、字段名或中文名称" @search="!q && applied && search()">
            <button type="submit">搜索资产 <ArrowRight :size="18"/></button>
          </div>
        </form>
        <div class="search-actions">
          <div class="query-meta"><span v-if="applied">{{searchTerms.length>1 ? '同一张表需匹配全部关键词' : '关键词'}}</span>
            <b v-if="applied">{{applied}}</b><span v-else>可组合检索中英文表名与字段名，用空格分隔，最多 8 个词，例如“绿色贷款 余额”</span>
          </div>
          <button @click="emit('navigate','reports',{q:q.trim()})"><Files :size="16"/>查报送口径<ArrowRight :size="16"/></button>
        </div>
      </section>
      <div v-if="error" class="warning dc-card" role="alert">
        {{error}} <button type="button" @click="restart">重新加载</button>
      </div>
      <div class="catalog-workspace">
        <aside class="tree-pane dc-card" :class="{'is-open':mobileOpen}">
          <div class="pane-title">
            <div><FolderTree :size="21"/><b>业务目录</b></div>
            <span v-if="catalogs.length">{{catalogs.length}} 个</span>
            <button class="mobile-toggle" :aria-expanded="mobileOpen" @click="mobileOpen=!mobileOpen">
              {{mobileOpen ? '收起' : selectedName || '全部目录'}} <ChevronDown :size="15"/>
            </button>
          </div>
          <div class="tree-body">
            <el-input v-model="treeKeyword" clearable placeholder="查找业务目录" class="tree-filter" :prefix-icon="Search"/>
            <button class="tree-all" :class="{active:!catalog}" :aria-pressed="!catalog" @click="chooseCatalog('')">
              <Layers3 :size="18"/><span>全部资产目录</span><ChevronRight :size="16"/>
            </button>
            <div class="tree-scroll">
              <button v-for="node in filteredCatalogs" :key="node.code" class="tree-node"
                :class="{active: node.code===catalog}" :aria-pressed="node.code===catalog" @click="chooseCatalog(node.code)">
                <FolderClosed :size="17"/><span :title="node.name">{{node.name}}</span><small>{{node.total}}</small>
              </button>
              <p v-if="catalogError" class="tree-empty">业务目录加载失败 <button @click="loadCatalogs">重试</button></p>
              <p v-else-if="!filteredCatalogs.length" class="tree-empty">{{loadingCatalogs ? '正在读取目录…' : treeKeyword ? '未匹配到目录' : '暂无可见目录'}}</p>
            </div>
          </div>
        </aside>
        <div class="catalog-main">
          <div v-if="catalog || layer || (applied && searchView)" class="catalog-breadcrumb">
            <button @click="chooseCatalog('')">全部目录</button>
            <template v-if="selectedName"><ChevronRight :size="15"/><span>{{selectedName}}</span></template>
            <template v-if="layer"><ChevronRight :size="15"/><span>{{layer}}</span></template>
            <span v-if="current?.description">{{current.description}}</span>
            <button class="reset" @click="clearFilters"><RotateCcw :size="13"/>重置筛选</button>
          </div>
          <section ref="resultsPanel" class="dc-card datasets-section" tabindex="-1" aria-label="授权检索结果">
            <div class="datasets-header">
              <div v-if="layers.length" class="layer-tabs" role="group" aria-label="数仓分层">
                <button :class="{active:!layer}" :aria-pressed="!layer" @click="chooseLayer('')">全部层级</button>
                <button v-for="option in layers" :key="option.code" :class="{active:option.code===layer}"
                  :aria-pressed="option.code===layer" @click="chooseLayer(option.code)">{{option.code}}</button>
              </div>
              <h3 v-else>{{searchView?'搜索结果':'数据集'}}</h3>
              <div v-if="searchView" class="density-switch" role="group" aria-label="结果展示密度">
                <button :class="{active:!compact}" :aria-pressed="!compact" @click="compact=false">详细</button>
                <button :class="{active:compact}" :aria-pressed="compact" @click="compact=true">精简</button>
              </div>
              <small v-else>{{applied ? '每张表最多预览 3 个匹配字段' : '点击数据集名称查看完整详情'}}</small>
            </div>
            <div v-if="busy" class="dc-empty" role="status">正在读取数据集…</div>
            <div v-else-if="!rows.length" class="dc-empty"><Database :size="29"/>
              <p>{{error ? '结果不可用' : '当前范围内未找到匹配项'}}</p>
              <button v-if="catalog || layer || applied" @click="clearFilters">清除筛选</button>
            </div>
            <div v-else class="dataset-table" :class="{cards:searchView && !compact}">
              <div v-if="!searchView" class="catalog-columns" aria-hidden="true">
                <span>数据集</span><span>{{applied ? '匹配字段' : '业务目录'}}</span><span>操作</span>
              </div>
              <div v-for="row in rows" :key="row.assetId" class="dataset-entry">
              <button class="dataset-row" :data-asset="row.assetId" :class="{selected:row.assetId===activeId}"
                :aria-label="row.bizName || row.tableName" :aria-pressed="row.assetId===activeId" @click="openAsset(row.assetId)">
                <AssetIcon type="TABLE" :size="22"/>
                <span class="dataset-info">
                  <b>{{row.bizName || row.tableName}}</b>
                  <code v-if="row.bizName">{{row.tableName}}</code>
                  <small v-if="catalogLabel(row) && (searchView || applied)">{{catalogLabel(row)}}</small>
                  <span v-if="searchView && !compact && row.description" class="definition">{{row.description}}</span>
                  <small v-if="applied && row.matchReason">{{matchLabels[row.matchReason]}}</small>
                </span>
                <span v-if="row.layerCode" class="layer-badge" :data-layer="row.layerCode">{{row.layerCode}}</span>
                <ChevronRight :size="19" class="row-arrow"/>
              </button>
              <div v-if="applied && row.matchedFields?.length" class="matches">
                <button v-for="field in row.matchedFields" :key="field.assetId"
                  :aria-label="'查看字段 '+field.columnName" @click="openAsset(row.assetId,true,true,field.assetId)">
                  <Columns3 :size="13"/><code>{{field.columnName}}</code><span v-if="field.cnName">{{field.cnName}}</span>
                </button>
              </div>
              <span v-else-if="!searchView" class="directory-label">{{applied ? '—' : catalogLabel(row) || '未分类'}}</span>
              <button class="quick-look" :aria-expanded="row.assetId===activeId" :aria-label="'速览 '+(row.bizName || row.tableName)" @click="openAsset(row.assetId,true,false)"><component :is="row.assetId===activeId?RefreshCw:Eye" :size="15"/>{{row.assetId===activeId?'刷新速览':'速览'}}</button>
              <section v-if="!searchView && row.assetId===activeId" class="peek" aria-label="资产速览" @keydown.esc="backToResults">
                <p v-if="opening" role="status">正在核对资产权限…</p>
                <template v-else-if="detail">
                  <p>{{detail.bizDefinition || detail.description || '尚未登记业务定义'}}</p>
                  <div class="peek-tools">
                    <span>{{detail.columns.length}} 个字段</span>
                    <span v-if="detail.grain">{{detail.grain}}</span>
                    <button class="open-full" @click="openAsset(row.assetId,true,true,undefined,'relations')"><Network :size="15"/>查看血缘</button>
                    <button class="open-full primary" @click="openAsset(row.assetId)"><ArrowUpRight :size="15"/>打开完整详情</button>
                    <button class="open-full close-peek" @click="backToResults">收起</button>
                  </div>
                  <div v-if="published.length" class="peek-rules">
                    <details v-for="rule in published" :key="rule.code"><summary>{{rule.name}} · v{{rule.version}}</summary><p>{{rule.content}}</p></details>
                  </div>
                  <div v-if="sectionState.rules==='error'">规则加载失败 <button class="open-full" @click="loadSection('rules')">重试业务规则</button></div>
                  <div v-if="sectionState.lineage==='error'">关联表加载失败 <button class="open-full" @click="loadSection('lineage')">重试关联表</button></div>
                  <div v-else-if="sectionState.lineage==='ready'">
                    {{lineage.length?'已载入 '+lineage.length+' 条直接关联':'暂无可见直接关联'}}
                    <span v-if="more.lineage!==null || more.rules!==null"> · 打开完整详情查看更多</span>
                  </div>
                </template>
              </section>
              </div>
            </div>
            <footer v-if="rows.length" class="pager">
              <span>第 {{offset+1}}–{{offset+rows.length}} 张</span>
              <div v-if="nextOffset!==null || offset>0">
                <button :disabled="offset===0" @click="load(Math.max(0,offset-pageSize),true)">上一页</button>
                <button v-for="page in visiblePages" :key="page" :class="{active:page===currentPage}"
                  :aria-current="page===currentPage ? 'page' : undefined" @click="load((page-1)*pageSize,true)">{{page}}</button>
                <button :disabled="nextOffset===null" @click="nextOffset!==null && load(nextOffset,true)">下一页</button>
              </div>
            </footer>
          </section>
        </div>
      </div>
    </div>
    <aside v-if="searchView && activeId" class="inspector" ref="inspector" aria-label="数据集详情" @keydown.esc="backToResults">
      <div class="inspector-head">
        <button class="return" @click="backToResults"><ArrowLeft :size="16"/>返回检索结果</button>
        <button class="open-full" @click="openAsset(activeId)"><ArrowUpRight :size="15"/>打开完整详情</button>
        <button aria-label="关闭详情" @click="backToResults"><X :size="19"/></button>
      </div>
      <div v-if="opening" role="status" class="dc-empty">正在读取资产详情…</div>
      <div v-else-if="detail" class="asset-detail" :key="detail.assetId">
        <section class="detail-summary dc-card">
          <div class="title-block">
            <AssetIcon type="TABLE" :size="25"/>
            <div><h2 ref="detailTitle" tabindex="-1" :aria-label="detail.bizName || detail.tableName">
              {{detail.bizName || detail.tableName}} <span v-if="detail.layerCode" class="layer-badge" :data-layer="detail.layerCode">{{detail.layerCode}}</span>
            </h2><code class="dc-tech">{{detail.tableName}}</code></div>
          </div>
          <p v-if="detail.description">{{detail.description}}</p>
          <p v-if="context?.period">统计日 {{context.period}} {{context.asOf?'· 历史资料，只读':''}}</p>
          <button class="impact" @click="impact">
            <Files :size="16"/>查看受影响的报送表项<ArrowUpRight :size="15"/>
          </button>
        </section>
        <section class="detail-block dc-card">
          <div class="section-bar"><h3><Columns3 :size="17"/>字段明细 <small>{{detail.columns.length}}</small></h3>
            <input v-model="fieldTerm" type="search" aria-label="在表内查找字段" placeholder="在表内查找字段">
          </div>
          <div class="field-list">
            <table>
              <thead><tr><th>字段名 / 中文名称</th><th>类型</th><th>定义</th></tr></thead>
              <tbody>
                <tr v-for="column in filteredColumns" :key="column.assetId" :class="{hit:matched(column)}">
                  <td><code>{{column.columnName}}</code><span>{{column.cnName}}</span></td>
                  <td><code>{{column.dataType}}</code></td>
                  <td>{{column.description || '—'}}</td>
                </tr>
              </tbody>
            </table>
            <p v-if="!filteredColumns.length" class="detail-empty">{{fieldTerm ? '没有匹配字段' : '暂无字段定义'}}</p>
          </div>
        </section>
        <section class="detail-block dc-card">
          <div class="section-bar"><h3><Network :size="17"/>直接关联表</h3><span>仅展示获授权的直接血缘</span></div>
          <p v-if="more.lineage!==null">速览仅显示部分内容，可打开完整详情继续加载。</p>
          <p v-if="sectionState.lineage==='loading'" role="status">正在读取关联表…</p>
          <p v-else-if="sectionState.lineage==='error'" role="alert">
            关联表加载失败 <button @click="loadSection('lineage')">重试关联表</button>
          </p>
          <p v-else-if="!lineage.length" class="detail-empty">暂无可见直接关联</p>
          <button v-for="edge in lineage" v-else :key="edge.source+'-'+edge.target" class="linked"
            @click="openAsset(edge.id,true,false)">
            <span>{{edge.direction}}</span><span><b>{{edge.name}}</b><code class="dc-tech">{{edge.table}}</code></span>
            <small>{{edge.proof}}</small><ChevronRight :size="15"/>
          </button>
        </section>
        <section class="detail-block dc-card">
          <div class="section-bar"><h3><BookOpenCheck :size="17"/>已发布业务规则</h3></div>
          <p v-if="more.rules!==null">速览仅显示部分内容，可打开完整详情继续加载。</p>
          <p v-if="sectionState.rules==='loading'" role="status">正在读取规则…</p>
          <p v-else-if="sectionState.rules==='error'" role="alert">
            业务规则加载失败 <button @click="loadSection('rules')">重试业务规则</button>
          </p>
          <p v-else-if="!published.length" class="detail-empty">暂无已发布规则</p>
          <details v-for="rule in published" v-else :key="rule.code" :open="published.length===1">
            <summary>{{rule.name}} · v{{rule.version}}</summary>
            <p class="rule-body">{{rule.content}}</p>
          </details>
        </section>
      </div>
    </aside>
  </div>
</template>
<script setup lang="ts">
import CorrectionForm from '@/components/CorrectionForm.vue'
import LinkedMetrics from './LinkedMetrics.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { isAxiosError } from 'axios'
import { ArrowLeft, ArrowRight, ArrowUpRight, BookOpenCheck, ChevronDown, ChevronRight, Eye, RefreshCw,
  Columns3, Database, Files, FolderClosed, FolderTree, Layers3, Network, RotateCcw, Search, X } from 'lucide-vue-next'
import DatasetDetailView from '@/views/DatasetDetailView.vue'
import AssetContracts from './AssetContracts.vue'
import ScopedRelations from './ScopedRelations.vue'
import { useCapabilities } from '@/api/portalCapabilities'
import { ElMessage } from 'element-plus'
import AssetIcon from '@/components/AssetIcon.vue'
import { http, scopedAssetApi, scopedKnowledgeApi, type ScopedDataset, type ScopedCatalogIndex, type ScopedDatasetDetail,
  type ScopedLineagePage, type ScopedPublishedRule } from '@/api/client'
import type { NavigationRequest } from '@/api/portalNavigation'

type Catalog = ScopedCatalogIndex["data"][number]
type Layer = ScopedCatalogIndex["layers"][number]
type Row = ScopedDataset
type Page = { data: Row[]; total?: number; nextOffset?: number|null }
type Section = 'lineage'|'rules'
const props = defineProps<{
  metricsEnabled?:boolean
  mode:'assets'|'search'
  initialQuery?:string
  initialCatalog?:string
  initialAsset?:string
  context?:NavigationRequest
}>()
const emit = defineEmits<{
  navigate:[page:'assets'|'search'|'reports'|'agent'|'work'|'metrics', request:NavigationRequest]
  remember:[context:NavigationRequest]
  detailState:[tab:string,field?:string]
  leaveDetail:[]
  unavailable:[]
}>()
const backLabel=computed(()=>({favorites:'返回我的收藏',profile:'返回个人中心',home:'返回首页',table:'返回上一张表',
  overview:'返回数据概览',metrics:'返回指标库',codes:'返回码表',standards:'返回数据标准',reports:'返回报送查询',results:'返回检索结果'})[props.context?.returnTo||'results'])
const searchView = computed(()=>props.mode==='search')
const catalogs = ref<Catalog[]>([]), layers = ref<Layer[]>([])
const catalog = ref(''), layer = ref(''), treeKeyword = ref('')
const mobileOpen = ref(false), compact = ref(false)
const loadingCatalogs=ref(false), catalogError=ref(false)
const catalogMap = computed(()=>new Map(catalogs.value.map(c=>[c.code,c])))
const current = computed(()=>catalogMap.value.get(catalog.value))
const selectedName = computed(()=>current.value?.name || catalog.value)
const filteredCatalogs = computed(()=>{
  const term = treeKeyword.value.trim().toLowerCase()
  return catalogs.value.filter(item=>!term || [item.name, item.code].some(text=>text?.toLowerCase().includes(term)))
})
function catalogLabel(row:Row){
  return row.catalogCode ? catalogMap.value.get(row.catalogCode)?.name || row.catalogCode : ''
}
const q=ref(''), applied=ref(''), offset=ref(0), pageSize=50
const searchTerms=computed(()=>[...new Set(applied.value.toLowerCase().split(/\s+/).filter(Boolean))])
const matchLabels={table:'匹配表名或业务名称',column:'匹配字段名或字段中文名',both:'表名与字段名均有匹配'}
const total=ref<number>(), nextOffset=ref<number|null>(null)
const busy=ref(false), error=ref(''), rows=ref<Row[]>([])
const currentPage=computed(()=>Math.floor(offset.value/pageSize)+1)
const visiblePages=computed(()=>{
  const pages=Math.ceil((total.value || 0)/pageSize)
  const start=Math.max(1,Math.min(currentPage.value-2,pages-4))
  return Array.from({length:Math.min(pages,5)},(_,i)=>i+start)
})
const {access}=useCapabilities()
const relationsPanel=ref<InstanceType<typeof ScopedRelations>>()
const full=ref(false),initialField=ref<string>()
function backToReport(){
  const {originItemId,originVersionId,datasetId,period,asOf}=props.context||{}
  emit('navigate','reports',{itemId:originItemId,originItemId,originVersionId,originDatasetId:datasetId,period,asOf})
}
function impact(){
  const context=props.context||{}
  emit('navigate','reports',{period:context.period,asOf:context.asOf,datasetId:activeId.value,
    originItemId:context.datasetId===activeId.value?context.originItemId:undefined,
    originVersionId:context.datasetId===activeId.value?context.originVersionId:undefined})
}
async function validate(){
  const id=detailVersion, prior=detail.value
  if(!prior)return false
  try{
    const latest=await scopedAssetApi.detail(prior.assetId)
    if(id!==detailVersion)return false
    if(latest.assetId===prior.assetId && latest.status==='ONLINE' && prior.status==='ONLINE'
      && JSON.stringify(latest.queryProfile)===JSON.stringify(prior.queryProfile)
      && latest.tableName===prior.tableName && JSON.stringify(latest.columns)===JSON.stringify(prior.columns))return true
    ElMessage.warning('字段有更新，请核对新版后再操作。')
    await openAsset(prior.assetId,false)
  }catch(cause){
    if(id===detailVersion&&!unavailable(cause))ElMessage.warning('暂时无法验证最新权限，已停止操作。')
  }
  return false
}
const activeId=ref(''), opening=ref(false), fieldTerm=ref('')
const detail=ref<ScopedDatasetDetail|null>(null)
const resultsPanel=ref<HTMLElement>(), detailTitle=ref<HTMLElement>(), inspector=ref<HTMLElement>()
const lineagePages=ref<ScopedLineagePage[]>([])
const published=ref<ScopedPublishedRule[]>([])
const more=reactive<Record<Section,number|null>>({lineage:null,rules:null})
const sectionState=reactive<Record<Section,'idle'|'loading'|'loading-more'|'error'|'ready'>>({lineage:'idle',rules:'loading'})
const lineage=computed(()=>lineagePages.value.flatMap(page=>page.rows).map(edge=>{
  const source=edge.source!==activeId.value
  return {...edge, direction:source?'上游':'下游', id:source?edge.source:edge.target,
    name:source?edge.sourceName:edge.targetName, table:source?edge.sourceTable:edge.targetTable,
    proof:edge.evidence==='CONFIRMED'?'已确认':edge.evidence==='INFERRED'?'推断':'未确认'}
}))
type Column = ScopedDatasetDetail['columns'][number]
function includesField(column:Column, term:string){
  return [column.columnName,column.cnName].some(name=>name?.toLowerCase().includes(term.toLowerCase()))
}
function matched(column:Column){return searchTerms.value.some(term=>includesField(column,term))}
const filteredColumns=computed(()=>{
  const term=fieldTerm.value.trim()
  return (detail.value?.columns||[]).filter(column=>!term || includesField(column,term))
})

// Keep independently arriving search, catalog and inspector responses in their own generation.
let pageVersion=0, catalogVersion=0, detailVersion=0
function clearDetail(){
  full.value=false
  ++detailVersion
  fieldTerm.value=activeId.value=''
  detail.value=null
  sectionState.lineage='idle'
  lineagePages.value=[]
  published.value=[]
  more.lineage=more.rules=null
  opening.value=false
}
function clearRows(){
  rows.value=[]
  total.value=undefined
  nextOffset.value=null
}
function unavailable(cause:unknown){
  const status=isAxiosError(cause) ? cause.response?.status : undefined
  if(!status || ![401,403,404,410].includes(status)) return false
  ++pageVersion
  ++catalogVersion
  clearRows()
  clearDetail()
  catalogs.value=[]
  layers.value=[]
  q.value=applied.value=treeKeyword.value=catalog.value=layer.value=''
  loadingCatalogs.value=busy.value=false
  error.value='访问权限或资产状态已变化，请刷新页面确认当前授权。'
  if(status===401 || status===403 || props.initialAsset) emit('unavailable')
  return true
}
async function loadCatalogs(){
  const id=++catalogVersion
  loadingCatalogs.value=true
  catalogError.value=false
  try{
    const data=await scopedAssetApi.catalogs()
    if(id!==catalogVersion)return
    catalogs.value=Array.isArray(data.data)?data.data:[]
    layers.value=Array.isArray(data.layers)?data.layers:[]
  }catch(cause){
    if(id!==catalogVersion)return
    if(isAxiosError(cause) && cause.response?.status===404)return
    if(!unavailable(cause))catalogError.value=true
  }finally{if(id===catalogVersion)loadingCatalogs.value=false}
}

async function load(start:number,focus=false){
  const id=++pageVersion
  if(activeId.value)clearDetail()
  clearRows()
  busy.value=true
  error.value=''
  offset.value=start
  try{
    const {data}=await http.get<Page>('/scoped/datasets',{params:{
      q:applied.value,offset:start,limit:pageSize,catalog:catalog.value||undefined,layer:layer.value||undefined,
    }})
    if(id!==pageVersion)return
    rows.value=data.data
    total.value=data.total
    nextOffset.value=data.nextOffset===undefined && data.data.length===pageSize ? start+pageSize : data.nextOffset??null
    if(start && !rows.value.length){void load(0,focus);return}
    busy.value=false
    if(focus || restoreFocus){
      await nextTick()
      if(id!==pageVersion)return
      const target=restoreFocus && resultsPanel.value?.querySelector<HTMLElement>('[data-asset="'+CSS.escape(restoreFocus)+'"]')
      restoreFocus=''
      if(target){target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'})}
      else if(focus)focusResults()
    }
  }catch(cause){
    if(id===pageVersion && !unavailable(cause))error.value=isAxiosError(cause) && cause.response?.status===422 && searchTerms.value.length>8
      ? '一次最多组合 8 个关键词，请减少关键词后检索。' : '检索失败，请重新检索。'
  }finally{if(id===pageVersion)busy.value=false}
}
function search(){
  applied.value=q.value.trim()
  void load(0)
}
function switchView(){
  emit('navigate','search',{q:q.value.trim(),period:props.context?.period})
}
function chooseCatalog(code:string){
  catalog.value=code
  mobileOpen.value=false
  if(!searchView.value)layer.value=''
  void load(0)
}
function chooseLayer(code:string){layer.value=code;void load(0)}
function clearFilters(){
  catalog.value=treeKeyword.value=layer.value=q.value=''
  search()
}
function focusResults(){
  resultsPanel.value?.focus({preventScroll:true})
  resultsPanel.value?.scrollIntoView({block:'start'})
}
function backToResults(){
  const target=resultsPanel.value?.querySelector<HTMLElement>('.quick-look[aria-expanded=true]')
  clearDetail()
  void nextTick(()=>target ? target.focus() : focusResults())
}

// Ordinary table and field reads do not need the neighbours' column inventory.
function detailState(tab:string,field?:string){
  if(tab==='relations' && sectionState.lineage==='idle')void loadSection('lineage')
  emit('detailState',tab,field)
}
async function expandLineage(){
  if(sectionState.lineage==='idle')void loadSection('lineage')
  await nextTick()
  relationsPanel.value?.expand()
}
async function loadSection(section:Section,append=false){
  const id=detailVersion, asset=activeId.value, start=append?more[section]:0
  if(!asset || start===null || (append && sectionState[section]==='loading-more'))return
  sectionState[section]=append?'loading-more':'loading'
  try{
    if(section==='lineage'){
      const page=await scopedAssetApi.lineage(asset,start,full.value)
      if(id!==detailVersion)return
      lineagePages.value=append?[...lineagePages.value,page]:[page]
      more.lineage=page.nextOffset
    }else{
      const page=await scopedKnowledgeApi.published(asset,start)
      if(id!==detailVersion)return
      published.value=append?[...published.value,...page.rows]:page.rows
      more.rules=page.nextOffset
    }
    sectionState[section]='ready'
  }catch(cause){
    if(id===detailVersion && !unavailable(cause))sectionState[section]='error'
  }
}

async function openAsset(asset:string,notify=true,complete=true,field?:string,detailTab?:string){
  if(asset && notify && complete){
    if(!full.value)emit('remember',{q:applied.value,period:props.context?.period,tableResults:searchView.value,catalog:catalog.value,listLayer:layer.value,
      listCompact:compact.value,listOffset:offset.value,listFocus:asset})
    const {asOf,period,originItemId,originVersionId,datasetId}=props.context||{}
    emit('navigate',props.mode,{assetId:asset,fieldId:field,detailTab,asOf,period,originItemId,originVersionId,datasetId})
    return
  }
  clearDetail()
  const id=detailVersion
  if(!asset)return
  activeId.value=asset
  full.value=complete
  initialField.value=field
  opening.value=true
  error.value=''
  try{
    const row=await scopedAssetApi.detail(asset)
    if(id!==detailVersion)return
    detail.value=row
    opening.value=false
    if(!complete || props.context?.detailTab==='relations')void loadSection('lineage')
    if(!props.context?.asOf)void loadSection('rules')
    await nextTick()
    if(id===detailVersion){
      if(complete){
        document.querySelector('main')?.scrollTo({top:0})
        window.scrollTo({top:0})
      }
      inspector.value?.scrollTo({top:0})
      detailTitle.value?.focus({preventScroll:true})
    }
  }catch(cause){
    if(id!==detailVersion || unavailable(cause))return
    clearDetail()
    error.value='详情读取失败，请重新选择该表。'
  }
}
let restoreFocus=''
function restart(){
  clearDetail()
  q.value=applied.value=(props.initialQuery||'').trim().slice(0,128)
  catalog.value=props.initialCatalog||''
  layer.value=props.context?.listLayer||''
  compact.value=props.context?.listCompact||false
  treeKeyword.value=''
  mobileOpen.value=false
  if(props.initialAsset){
    void openAsset(props.initialAsset,false,true,props.context?.fieldId)
    return
  }
  restoreFocus=props.context?.listFocus||''
  void loadCatalogs()
  void load(props.context?.listOffset||0)
}
watch(()=>[props.mode,props.initialQuery,props.initialCatalog] as const, (values,old)=>{
  if(values.some((v,i)=>(v||'')!==(old[i]||'')))restart()
})
watch(()=>props.initialAsset,id=>{if((id||'')!==activeId.value)void openAsset(id||'',false)})
onMounted(restart)
onBeforeUnmount(()=>{++pageVersion;++catalogVersion;++detailVersion})
</script>
<style scoped>
/* Atlas asset directory and search surfaces, with scoped data only. */

.catalog-atlas{min-height:100%}
.explore-link{display:flex;align-items:center;gap:8px;background:#fff;padding:11px 15px;border:1px solid #c8dcf8;border-radius:10px;color:#285eb9;font-size:14px;font-weight:690;box-shadow:var(--dc-shadow-sm)}
.explore-link:hover{background:#eff6ff}
.catalog-workspace{display:grid;grid-template-columns:242px minmax(0,1fr);align-items:start;gap:18px}
.tree-pane{position:sticky;top:80px;padding:17px 15px 19px;min-height:380px;background:linear-gradient(160deg,#fff,#fafcff)}
.pane-title{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:3px 5px 15px;color:#1c3963}
.pane-title>div{display:flex;align-items:center;gap:10px}.pane-title b{font-size:16px}
.pane-title>span{font-size:12px;color:#8295b1}
.tree-filter{margin-bottom:11px}
.tree-all{display:flex;align-items:center;gap:11px;width:100%;border:0;border-radius:9px;background:transparent;color:#527099;font-size:14px;font-weight:680;text-align:left;padding:11px 12px;cursor:pointer}
.tree-all span{flex:1}
.tree-all:hover,.tree-all.active{background:#e9f2ff;color:#215fd3}
.tree-scroll{max-height:calc(100dvh - 305px);min-height:200px;overflow:auto}
.tree-node{display:flex;align-items:center;gap:9px;min-width:0;color:#3f597a;font-size:14px}
.tree-node>svg{color:#6195e4;flex:none}
.tree-node span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tree-empty{padding:15px;color:#8799b4;font-size:13px}
.catalog-main{min-width:0}
.catalog-breadcrumb{display:flex;align-items:center;flex-wrap:wrap;gap:7px;color:#7c91af;font-size:13px;margin:1px 0 16px}
.catalog-breadcrumb button{border:0;padding:0;background:transparent;color:#2869d9;font-size:13px;cursor:pointer}
.directory-section{margin-bottom:19px}
.section-bar{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:12px}
.section-bar h3{font-size:17px;margin:0;color:#284467}
.section-bar span{font-size:12px;color:#879bb7}
.folder-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:11px}
.folder-card{display:flex;align-items:center;gap:12px;min-height:100px;padding:17px 14px;text-align:left;background:linear-gradient(145deg,#fff,#f4f9ff);border:1px solid #c9ddf8;border-radius:13px;box-shadow:0 7px 18px rgba(40,94,170,.075);cursor:pointer;transition:transform .17s,box-shadow .17s}
.folder-card:hover{transform:translateY(-2px);box-shadow:0 12px 25px rgba(40,94,170,.16);border-color:#98baf0}
.folder-icon{width:43px;height:43px;flex:none;display:grid;place-items:center;background:#e7f0ff;color:#2f70df;border:1px solid #cfe1fb;border-radius:11px}
.folder-copy{display:grid;flex:1;gap:5px;min-width:0}
.folder-copy b{font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#234167}
.folder-copy small{font:12px var(--dc-mono);color:#8c9eb8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.folder-card>svg{flex:none;color:#91a8c7}
.datasets-section{overflow:hidden}
.datasets-header{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:19px 21px}
.datasets-header h3{font-size:19px;margin:4px 0 0;color:#203a60}
.datasets-header h3 em{font-style:normal;font-size:13px;color:#386fd0;background:#eaf2ff;padding:4px 9px;border-radius:14px;margin-left:7px}
.dataset-tools{display:flex;align-items:center;gap:8px;min-width:0}
.dataset-tools :deep(.el-input){width:290px}
.query-btn{display:flex;align-items:center;gap:7px;padding:9px 14px;border:0;border-radius:9px;background:#2869ea;color:white;font-size:13px;font-weight:700;cursor:pointer}
.layer-tabs{display:flex;align-items:center;gap:4px;flex-wrap:wrap;padding:11px 20px;background:#f3f8ff;border-top:1px solid #e2ebf9;border-bottom:1px solid #e2ebf9}
.layer-tabs button{border:0;background:transparent;border-radius:7px;padding:8px 14px;color:#597492;font-size:13px;cursor:pointer;font-weight:660}
.layer-tabs button:hover,.layer-tabs button.active{background:white;color:#2163d4;box-shadow:0 2px 8px rgba(30,83,151,.12)}
.layer-tabs>span{margin-left:auto;color:#8b9eb6;font-size:12px}
.dataset-row{display:flex;align-items:center;gap:15px;padding:18px 20px;border-bottom:1px solid #edf2fa;transition:background .12s}
.dataset-row:hover{background:#f7fbff}
.dataset-info{display:grid;gap:4px;flex:1;min-width:0}
.dataset-info b{font-size:15px;color:#263f63;font-weight:740}
.dataset-info code{font:13px var(--dc-mono);color:#6a81a1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dataset-info small{font-size:12px;color:#8b9ab1}
.layer-badge{font-size:12px;font-weight:790;background:#e8f2ff;color:#2868d3;padding:5px 9px;border-radius:6px}
.layer-badge[data-layer="DWD"]{background:#dcf8f2;color:#05796b}
.layer-badge[data-layer="ADS"]{background:#fff0d7;color:#956312}
.row-arrow{color:#a1b5ce}
.pager{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 20px;color:#7d91ac;font-size:12px}
.pager>div{display:flex;gap:5px}
.pager button{border:1px solid #d1e0f4;background:#fff;border-radius:7px;padding:6px 10px;font-size:12px;cursor:pointer}
.pager button.active{color:#2164d8;background:#e7f1ff;border-color:#aac8f8}
.pager button:disabled{opacity:.4;cursor:default}
.dc-empty>svg{color:#82a5d9}
@media(max-width:1280px){.folder-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.catalog-workspace{grid-template-columns:255px minmax(0,1fr)}.dataset-owner,.dataset-frequency{display:none}}
@media(max-width:850px){.catalog-workspace{grid-template-columns:1fr}.tree-pane{position:static;min-height:0}.tree-scroll{max-height:240px}.folder-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.catalog-banner{padding:20px}.banner-metrics{display:none}}
@media(max-width:580px){.catalog-banner{gap:12px}.banner-mark{width:46px;height:46px}.catalog-banner h2{font-size:17px}.catalog-banner p{font-size:12px}.folder-grid{grid-template-columns:1fr}.directory-heading{flex-direction:column;align-items:flex-start}.datasets-header{align-items:stretch;flex-direction:column}.dataset-tools{width:100%}.dataset-tools :deep(.el-input){flex:1;width:auto}.layer-tabs>span{width:100%;margin:5px 0}.dataset-row{gap:9px;padding:13px}.dataset-info b{font-size:14px}.dataset-info small{display:none}.pager{flex-direction:column;align-items:flex-start}.explore-link{font-size:12px}}

/* Atlas 2.1 — enhanced intra-panel readability */

.dataset-row:nth-child(odd){background:#fff}
.dataset-row:nth-child(even){background:#f0f6ff}
.dataset-row:nth-child(even) .dataset-info code{color:#526f97}
.dataset-row:hover{background:#e5f0ff}
.dataset-row:focus-visible{outline:3px solid #72a4fa;outline-offset:-3px}
.layer-tabs{border-bottom:2px solid #cfdef5}
.layer-tabs button.active{box-shadow:inset 0 -2px #2d70e9,0 2px 8px #1b55911a}
.folder-card:nth-child(even){background:linear-gradient(145deg,#eff6ff,#fff)}
.folder-card:focus-visible{outline:3px solid #72a4fa;outline-offset:2px}

.search-hero{position:relative;padding:23px 27px;border-radius:17px;border:1px solid #cbdffa;background:linear-gradient(130deg,#fff,#f2f7ff 70%,#e6f1ff);box-shadow:0 12px 29px rgba(39,86,155,.09)}
.search-hero:after{content:'';position:absolute;right:32px;top:8px;width:170px;height:90px;pointer-events:none;background:radial-gradient(circle,#c8e0ff85,transparent 70%)}
.search-box-wrap{position:relative;z-index:2}
.search-box{height:60px;display:flex;align-items:center;gap:13px;border:1.5px solid #a8c7f1;background:white;padding:7px 8px 7px 17px;border-radius:11px;color:#387be5;box-shadow:0 5px 18px rgba(36,96,177,.07)}
.search-box:focus-within{border-color:#4d8df1;box-shadow:0 0 0 4px rgba(37,99,235,.09)}
.search-box input{flex:1;min-width:0;outline:0;border:0;background:transparent;font-size:15px;color:#253e63}
.search-box>button{height:44px;display:flex;align-items:center;gap:9px;background:linear-gradient(105deg,#2363eb,#4f8ef4);color:white;border:0;border-radius:9px;padding:0 20px;font-size:14px;font-weight:730;cursor:pointer}
.search-actions{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 3px 0;position:relative;z-index:1}
.query-meta{display:flex;align-items:center;gap:7px;flex-wrap:wrap;color:#6e84a2;font-size:13px}
.query-meta b{background:#e4efff;border:1px solid #cbdffa;color:#2a66cd;border-radius:8px;padding:5px 9px;font-size:13px}
.search-actions>button{border:0;display:flex;align-items:center;gap:8px;background:#e4efff;border-radius:8px;padding:9px 13px;color:#285fc6;font-weight:700;font-size:13px;cursor:pointer}
.search-actions>button:hover{background:#d7e7ff}
.density-switch{display:inline-flex;align-items:center;padding:3px;background:#eaf2fd;border:1px solid #d2e2f7;border-radius:9px;gap:2px}
.density-switch button{background:transparent;color:#607b9f;border:0;padding:6px 11px;font-size:12px;font-weight:680;border-radius:6px;cursor:pointer}
.density-switch button.active{background:#fff;color:#2469d9;box-shadow:0 2px 8px #2c64b51b}

.catalog-atlas button{cursor:pointer}
.catalog-atlas button:disabled{cursor:default}
.catalog-atlas .dataset-tools :deep(.el-input){width:min(290px,25vw)}
.catalog-atlas .tree-node{border:none;border-radius:8px;padding:10px 12px;text-align:left;width:100%;background:transparent;gap:10px;align-items:center}
.tree-node span{flex:1}
.tree-node small{font-size:12px;color:var(--dc-text-2)}
.catalog-atlas .tree-node:hover{background:#eff6ff}
.catalog-atlas .tree-node.active{color:#195bce;background:#e5f0ff;font-weight:700}
.tree-scroll{padding-top:5px;scrollbar-width:thin}
.tree-body .tree-all{padding:10px 12px}
.mobile-toggle{display:none}
.catalog-breadcrumb .reset{margin-left:auto;display:inline-flex;align-items:center;gap:6px}
.section-bar button,.detail-block p button,.dc-empty button,.warning button,.tree-empty button,.mobile-toggle{padding:0;background:none;border:none;color:#2765c8;font-size:13px}
.section-bar button{display:flex;align-items:center;gap:4px}
.warning{margin-bottom:16px;padding:14px 18px;color:#ad4529}
.warning button{margin-left:10px}
.folder-card{min-height:78px;padding:13px 12px;gap:10px}
.folder-copy small{color:#5b7393;font-family:inherit}
.folder-icon{width:39px;height:39px}
.datasets-section{scroll-margin-top:calc(var(--dc-topbar) + 15px)}
.datasets-section:focus{outline:none}
.dataset-tools button{flex:none}
.dataset-table{overflow:auto;max-height:max(360px,calc(100dvh - 370px));scrollbar-width:thin;scrollbar-color:#c7d9f5 transparent}
.result-note{font-size:13px;color:#637b99;margin:0;background:#f9fbff;padding:9px 20px;border-bottom:1px solid var(--dc-border)}
.dataset-row{width:100%;border:0;border-bottom:1px solid #e0eaf8;text-align:left;padding:13px 20px}
.dataset-row.selected{background:#dfedff;box-shadow:inset 4px 0 0 var(--dc-primary)}
.dataset-info b{width:fit-content;word-break:break-word}
.dataset-info small{color:#637b99}
.matches{display:flex;flex-wrap:wrap;gap:6px;padding:0 70px 12px 48px}
.matches button:hover,.matches button:focus-visible{background:#e8f2ff;border-color:#6897ee}
@media(max-width:700px){.matches{padding:0 8px 12px}}
.matches>button{cursor:pointer;display:inline-flex;gap:6px;align-items:center;padding:4px 7px;border:1px solid #cfdef4;border-radius:6px;background:#f8fbff;max-width:100%;color:#476287;font-size:12px;overflow-wrap:anywhere}
.matches svg{flex:none;color:#3574cd}
.matches code{color:#1a57a6;min-width:0}
.dataset-info .definition{padding:8px 12px;border-radius:7px;background:#f4f8ff;margin-top:6px;font-size:13px;color:#506580;line-height:1.65;overflow-wrap:anywhere}
.layer-badge{flex:none}
.layer-badge[data-layer="DWS"]{background:#ede8ff;color:#6841b2}
.row-arrow{flex:none}
.pager{border-top:1px solid var(--dc-border)}
.pager button{color:var(--dc-text-2)}
.atlas-search .search-hero{margin-bottom:20px}
.cards{padding:14px 15px 17px;background:linear-gradient(150deg,#f4f8ff,#edf5ff)}
.cards .dataset-row{border:1px solid #d7e5f7;border-radius:11px;box-shadow:0 3px 10px #244f8a0a;align-items:flex-start}
.cards .dataset-row:nth-child(even){background:#f8fbff;border-color:#c9ddf5}
.cards .dataset-row+.dataset-row{margin-top:11px}
.cards .dataset-row:hover,.cards .dataset-row.selected{background:#fff;border-color:#8fb8ed;box-shadow:0 8px 23px #2c65a21f}
.cards .dataset-info b{font-size:16px}
/* Non-modal panel. Selecting another result updates it in place. */
.inspector{position:fixed;z-index:21;right:0;top:var(--dc-topbar);width:min(690px,53vw);max-width:100%;height:calc(100dvh - var(--dc-topbar));overflow:auto;overscroll-behavior:contain;background:#f1f6fd;box-shadow:-12px 0 45px #122f6226;border-left:1px solid #c8d9f0;scrollbar-width:thin}
.inspector-head{position:sticky;top:0;z-index:2;padding:13px 20px;display:flex;justify-content:space-between;align-items:center;background:white;border-bottom:1px solid var(--dc-border)}
.inspector-head button{display:inline-flex;align-items:center;gap:6px;color:#2b61bb;font-size:14px;border:0;background:none;padding:5px;border-radius:6px}
.inspector-head button:hover{background:#ebf3ff}
.asset-detail{display:grid;gap:14px;min-width:0;padding:18px;overflow-wrap:anywhere}
.asset-detail section{padding:19px;min-width:0}
.detail-summary{background:linear-gradient(125deg,#fff,#f6faff)}
.title-block{display:flex;gap:13px;align-items:center}
.title-block h2{color:#163865;font-size:21px;line-height:1.35;margin:0 0 3px;outline:0}
.title-block .layer-badge{vertical-align:middle;margin-left:5px}
.asset-detail p{font-size:14px;line-height:1.8;color:#526989;margin:12px 0}
.impact{background:#e6efff;color:#215bb9;display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:700;border:1px solid #c8dcfb;padding:8px 12px;border-radius:8px;margin-top:6px}
.impact:hover{background:#d6e6ff}
.detail-block h3{display:flex;align-items:center;gap:7px;font-size:16px}
.detail-block h3 svg{color:#356dce}
.detail-block h3 small{font-size:12px;padding:2px 6px;background:#e9f2ff;border-radius:5px;color:#2868d3}
.detail-block input{border:1px solid #c9daf3;border-radius:8px;padding:6px 9px;min-width:0;width:150px;font-size:13px}
.field-list{max-height:35dvh;overflow:auto;scrollbar-width:thin;border-radius:9px;border:1px solid var(--dc-border)}
.field-list table{width:100%;border-spacing:0;text-align:left;color:#395670;table-layout:fixed;font-size:13px}
.field-list th,.field-list td{padding:10px;vertical-align:top}
.field-list th{position:sticky;top:0;background:#eaf3ff;color:#34527c}
.field-list th:nth-child(1){width:34%}
.field-list th:nth-child(2){width:23%}
.field-list tr:nth-child(even){background:#f6faff}
.field-list tr.hit{background:#e7f2ff;box-shadow:inset 3px 0 #377ae3}
.field-list td code{font:12px/1.7 var(--dc-mono);color:#365788}
.field-list td span{display:block;color:var(--dc-text)}
.linked{display:grid;grid-template-columns:auto 1fr auto auto;gap:10px;align-items:center;text-align:left;padding:9px 11px;color:#29456f;font-size:13px;width:100%;border:0;border-radius:7px;background:transparent}
.linked:nth-child(even),.linked:hover{background:#f0f6ff}
.linked b,.linked code{display:block}
.linked span:first-child{color:#2765bc;background:#e0edff;padding:3px 6px;border-radius:5px;font-size:12px}
.linked small{color:#59708c;font-size:12px}
.detail-empty{text-align:center}
.detail-block details{font-size:14px;color:#254771;padding:11px;background:#f6f9ff;border-radius:8px}
.detail-block details+details{margin-top:8px}
.detail-block summary{cursor:pointer;font-weight:640}
.detail-block .rule-body{white-space:pre-wrap;margin:6px 0 0}
@media(min-width:851px){
  .inspecting{--panel-width:clamp(432px,calc(100vw - 665px),690px);padding-right:var(--panel-width)}
  .inspecting .inspector{width:var(--panel-width)}
  .inspecting .catalog-workspace{grid-template-columns:1fr}
  .inspecting .tree-pane,.inspecting .catalog-banner,.inspecting .directory-section,
  .inspecting .dc-subtitle,.inspecting .explore-link,.inspecting .dataset-row>.asset-icon,
  .inspecting .row-arrow,.inspecting .dataset-tools button,.inspecting .result-note span{display:none}
  .inspecting .dc-title{font-size:23px}
  .inspecting .search-hero{padding:10px}
  .inspecting .search-actions{padding:8px 0 0}
  .inspecting .search-box{height:44px;padding:4px 5px 4px 11px}
  .inspecting .search-box svg{display:none}
  .inspecting .search-box input{font-size:14px}
  .inspecting .search-box button{height:34px;padding:0 10px;font-size:13px}
  .inspecting .datasets-header{flex-wrap:wrap;padding:14px;gap:10px}
  .inspecting .datasets-header .dc-eyebrow{display:none}
  .inspecting .datasets-header h3{font-size:16px;white-space:nowrap}
  .inspecting .dataset-tools{flex:1 0 180px}
  .inspecting .dataset-tools :deep(.el-input){width:100%}
  .inspecting .dataset-tools :deep(.el-input__inner){font-size:13px}
  .inspecting .dataset-table{max-height:max(340px,calc(100dvh - 425px))}
  .inspecting .layer-tabs{padding:10px}
  .inspecting .layer-tabs button{padding:6px 9px}
  .inspecting .dataset-row{padding:12px;gap:6px}
  .inspecting .dataset-info .definition{display:none}
  .inspecting .pager{flex-wrap:wrap;padding:10px}
  .inspecting .pager button{padding:5px 7px}
}
@media(min-width:1100px) and (max-width:1280px){
  .catalog-workspace{grid-template-columns:225px minmax(0,1fr)}
}
@media(min-width:851px) and (max-width:1280px){
  .folder-grid{grid-template-columns:repeat(3,minmax(0,1fr))}
  .folder-card{gap:8px;padding:10px}
  .folder-card>svg{display:none}
  .folder-copy b{font-size:14px}
}
@media(max-width:850px){
  .inspector{width:100%;top:0;height:100dvh}
  .catalog-workspace{gap:13px}
  .tree-pane{padding:12px 14px}
  .pane-title{padding:0}
  .mobile-toggle{display:flex;align-items:center;gap:6px}
  .pane-title>span{display:none}
  .tree-body{display:none;margin-top:12px}
  .tree-pane.is-open .tree-body{display:block}
  .tree-scroll{min-height:0}
  .folder-grid{grid-template-columns:repeat(3,minmax(0,1fr))}
  .catalog-atlas .dataset-tools :deep(.el-input){width:auto;min-width:0}
  .search-hero{padding:16px}
}
@media(max-width:650px){
  .folder-grid{grid-template-columns:1fr}
  .folder-card{min-height:58px;padding:9px 12px}
  .dataset-tools{flex:1}
  .dataset-tools :deep(.el-input){flex:1}
  .dataset-table .dataset-row{padding:13px;gap:9px}
  .dataset-table .row-arrow,.dataset-table .asset-icon,.search-box>svg{display:none}
  .search-box{height:50px;padding:5px 6px 5px 12px;gap:7px}
  .search-box>button{height:38px;padding:0 11px}
  .search-box>button svg{display:none}
  .search-actions,.section-bar{flex-wrap:wrap}
  .matches code{white-space:normal}
  .asset-detail{padding:11px;gap:10px}
  .asset-detail section{padding:13px}
  .title-block h2{font-size:18px}
  .field-list th,.field-list td{padding:7px}
  .field-list td code{font-size:11px}
  .pager>div{gap:4px}
}
.dataset-entry{position:relative}
.dataset-entry .dataset-row{padding-right:90px}
.cards .dataset-entry+.dataset-entry{margin-top:11px}
.quick-look,.open-full{color:var(--dc-primary-strong);border:0;background:none;font-size:13px;font-weight:650}
.quick-look{position:absolute;right:14px;top:15px;padding:5px}
.quick-look:hover{background:var(--dc-primary-soft);border-radius:6px}
.source-context{margin:0 0 14px;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;font-size:14px;color:var(--dc-text-2)}
.impact-box{padding:18px}.impact-box h3,.published h3{font-size:16px;color:#274a7b;margin:6px 0 12px}
.impact-box p,.published p{color:var(--dc-text-2);font-size:13px;line-height:1.75}
.impact-box .el-button{width:100%;margin:5px 0;white-space:normal}
.published{margin:16px 0 4px;padding-top:14px;border-top:1px solid var(--dc-border)}
.published summary{cursor:pointer;color:var(--dc-primary-strong);font-size:14px}
.published p{white-space:pre-wrap;overflow-wrap:anywhere}

.peek{background:#f5f9ff;color:#385572;padding:14px 22px;border-block:1px solid var(--dc-border);font-size:13px;overflow-wrap:anywhere}
.peek p{margin:0 0 10px;font-size:14px}
.peek-tools{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:8px}
.peek-tools button:first-of-type{margin-left:auto}
.peek button,.peek summary{cursor:pointer}
.peek-rules{padding-block:5px}
.catalog-atlas .dataset-row:not(.selected,:hover){background:white}
.catalog-atlas .dataset-row.selected{box-shadow:inset 3px 0 var(--dc-primary);background:var(--dc-primary-soft)}
.catalog-atlas .dataset-table{max-height:max(390px,calc(100dvh - 360px))}
.datasets-header .dc-eyebrow{display:none}
.catalog-atlas .dataset-entry .quick-look{font-size:13px}
.catalog-head,.catalog-heading,.quick-look,.open-full{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.catalog-head .dataset-tools{flex-wrap:nowrap}
.inspector-head .open-full{padding:5px 0}
.catalog-heading{min-width:0;flex:1 1 240px;gap:16px}
.catalog-heading .result-note{padding:0 0 0 16px;border:0;border-left:1px solid var(--dc-border-strong);background:transparent;color:var(--dc-text-2);font-size:14px;overflow-wrap:anywhere}
.catalog-head .explore-link{box-shadow:none;border:0;background:transparent;font-size:13px;padding:9px 0}
.catalog-head .dataset-tools :deep(.el-input){width:clamp(245px,24vw,420px);height:38px}
.query-btn,.reset-btn{flex-shrink:0;min-height:38px;padding:0 15px;border-radius:8px;font-size:14px}
.query-btn{background:var(--dc-primary)}
.reset-btn,.peek-tools button{border:1px solid var(--dc-border-strong);background:white;color:var(--dc-text)}
.pane-title>span{font-size:13px;font-weight:600;color:var(--dc-text-2);padding:3px 7px;background:#f2f6fb;border-radius:6px}
.tree-pane{background:white}
.tree-node>svg{color:inherit}
.tree-node.active small{color:inherit}
.datasets-header{padding:14px 18px;flex-wrap:wrap;gap:10px}
.datasets-header small,.directory-label{font-size:13px;color:var(--dc-text-2)}
.datasets-header .layer-tabs,.density-switch{background:#f1f5fa;gap:3px;border:0;border-radius:8px;padding:3px}
.layer-tabs button,.density-switch button{font-size:14px;font-weight:500;color:var(--dc-text-2);padding:7px 12px;border-radius:6px}
.layer-tabs button.active,.density-switch button.active{box-shadow:0 1px 4px #15346520;color:var(--dc-primary-strong);font-weight:650}
.catalog-columns{display:none}
.dataset-info b{color:var(--dc-text)}
.dataset-info code,.dataset-info small{color:var(--dc-text-2)}
.quick-look{gap:4px;justify-content:center;min-height:32px;flex-wrap:nowrap;white-space:nowrap}
.peek{padding:16px 20px;line-height:1.6;border:none}
.peek-tools button{padding:7px 11px;gap:6px;border-radius:7px}
.peek-tools .primary{background:var(--dc-primary);color:white;border-color:var(--dc-primary)}
.peek-tools .close-peek{background:transparent;border-color:transparent;color:var(--dc-primary-strong)}
.peek-tools button:hover,.reset-btn:hover{border-color:var(--dc-primary)}
.catalog-atlas:not(.atlas-search) .dataset-table{max-height:max(370px,calc(100dvh - 315px))}
.catalog-atlas:not(.atlas-search) .dataset-entry{border-bottom:1px solid var(--dc-border)}
.catalog-atlas:not(.atlas-search) .dataset-row{border:0}
.catalog-atlas:not(.atlas-search) .directory-label{display:block;padding:0 16px 12px 56px}
.atlas-search .search-hero{padding:16px 20px;background:#fff;border:1px solid var(--dc-border);box-shadow:var(--dc-shadow-sm);border-radius:14px}
.atlas-search .search-hero:after{display:none}
.atlas-search .search-actions{padding-top:9px}
.atlas-search .search-box>button{background:var(--dc-primary)}
.atlas-search .cards{background:#f6f9fe}
.atlas-search .cards .dataset-entry{background:white;border:1px solid var(--dc-border);border-radius:10px}
.atlas-search .cards .dataset-entry .dataset-row{border:none;box-shadow:none;border-radius:10px}
.atlas-search .cards .dataset-entry:has(.selected){border-color:var(--dc-primary)}
.query-meta,.matches button,.catalog-breadcrumb,.dataset-info .definition{overflow-wrap:anywhere;min-width:0}
@media(min-width:1100px){
  .catalog-atlas:not(.atlas-search) :is(.dataset-entry,.catalog-columns){display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr) 104px;align-items:center}
  .catalog-columns{position:sticky;top:0;z-index:1;color:#4b6586;background:#f4f7fb;border-block:1px solid var(--dc-border);font-size:13px;font-weight:600}
  .catalog-columns span{padding:10px 16px}
  .catalog-columns span:last-child{text-align:center}
  .catalog-atlas:not(.atlas-search) .dataset-row{min-height:74px;padding:12px 16px;gap:10px;background:transparent}
  .catalog-atlas:not(.atlas-search) .dataset-entry:hover{background:#f8faff}
  .catalog-atlas:not(.atlas-search) .dataset-entry:has(.selected){background:#eef5ff}
  .catalog-atlas:not(.atlas-search) .row-arrow{display:none}
  .catalog-atlas:not(.atlas-search) :is(.matches,.directory-label){padding:8px 16px;font-size:14px;overflow-wrap:anywhere}
  .catalog-atlas:not(.atlas-search) .matches button{max-width:100%;flex-wrap:wrap;justify-content:flex-start;text-align:left}
  .catalog-atlas:not(.atlas-search) .matches code{white-space:normal;overflow-wrap:anywhere}
  .catalog-atlas:not(.atlas-search) .quick-look{position:static;justify-self:center;padding:6px}
  .peek{grid-column:1/-1}
}
@media(max-width:760px){
  .catalog-heading{flex:auto}
  .catalog-head .dataset-tools{flex:1 1 100%;order:3}
  .catalog-head .dataset-tools :deep(.el-input){flex:1;min-width:0}
  .catalog-head .explore-link{padding:0}
  .catalog-atlas:not(.atlas-search) .directory-label{padding-left:14px}
  .atlas-search .search-hero{padding:10px}
  .pager>div{flex-wrap:wrap}
  .layer-tabs button{padding:6px 8px;font-size:13px}
}
</style>
