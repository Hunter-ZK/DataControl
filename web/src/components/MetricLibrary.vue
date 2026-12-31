<template>
  <div class="dc-page library">
    <div class="dc-container">
      <template v-if="!metricId">
        <PortalBanner :icon="ChartNoAxesCombined" title="指标库" eyebrow="METRIC LIBRARY"
          :stats="[[discovery?.systems.length??'—','业务体系'],[discovery?.total??'—','指标总量'],[discovery?.withResults??'—','已绑定结果']]">
          <button class="wallgo" @click="dashboard=true"><BarChart3 :size="16"/>指标驾驶舱<ArrowUpRight :size="15"/></button>
        </PortalBanner>
        <el-dialog v-if="dashboard" v-model="dashboard" :fullscreen="wide" title="指标驾驶舱" top="4vh" width="min(1320px,96vw)" destroy-on-close>
          <MetricBoard :period="applied.period" :days="days" :usage="usage" @wide="wide=!wide" @browse="drill" @open="open"/>
        </el-dialog>
        <nav class="views" aria-label="指标库视图">
          <button v-for="item in views" :key="item.key" :aria-pressed="view===item.key" @click="switchView(item.key)">
            <component :is="item.icon" :size="16"/>{{ item.label }}
          </button>
          <button v-if="view==='recent'" @click="switchView('rankings')">访问排名</button>
        </nav>
      </template>
      <form class="toolbar" :class="metricId ? 'detail-tools' : 'dc-card'" role="search" @submit.prevent="submit">
        <button v-if="metricId" type="button" class="dc-back" @click="back"><ArrowLeft :size="16"/>返回指标库</button>
        <div v-else-if="view!=='search'" class="active-date">当前统计日 <b>{{ applied.period }}</b></div>
        <label v-else class="query">
          <Search :size="18"/>
          <input type="search" v-model="search" aria-label="搜索指标" maxlength="128" placeholder="搜名称、编码、口径、报表或 ADS 字段" title="最多输入 8 个关键词，空格分隔，可组合匹配多个字段"/>
        </label>
        <label class="date">统计日期<input type="date" required v-model="period"/></label>
        <button type="button" class="link" @click="lastMonth">上月末</button>
        <button type="submit" class="primary" :disabled="loading || tooMany">
          {{ metricId ? '核对当期版本' : view==='search' ? '查询指标' : '更新范围' }}
        </button>
        <button v-if="!metricId" type="button" class="link" @click="reset">重置</button>
      </form>
      <p class="warning" v-if="tooMany" role="alert">一次最多组合 8 个关键词，请减少关键词后再查询。</p>
      <p class="warning" v-else-if="dirty">条件尚未提交，以下内容仍按 {{ applied.period }} 已执行的条件展示。</p>
      <section v-if="selected.length && !loading && !error && view==='search'" class="dc-card tray" aria-label="已选指标">
        <b><Columns3 :size="16"/>已选 {{ selected.length }}/3</b>
        <button v-for="m in selected" :key="m.id" :title="m.name+' · '+m.code"
          :aria-label="'移除 '+m.name+' '+m.code" class="picked" @click="toggleSelection(m)">
          <span>{{ m.name }} · {{ m.code }}</span><X :size="14"/>
        </button>
        <span v-if="selected.length===1">还可跨检索选取，切换统计日后清空。</span>
        <button class="link" @click="clearSelection">清空</button>
        <button type="button" class="primary" :disabled="!selected.length || dirty" @click="compare">
          {{ comparing?'重新核对版本':selected.length===1?'核对并登记案例':'对比口径与复用条件' }}
        </button>
      </section>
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
              <CorrectionForm :name="metric.name+' · v'+metric.version"
                :target="{kind:'metric',targetId:metric.id,period:applied.period,versionId:metric.versionId}"/>
            </div>
            <div class="meta">
              <span>{{ [metric.systemName,metric.topic].filter(Boolean).join(' / ') }}</span>
              <span v-if="metric.departmentName">{{ metric.departmentName }}</span>
              <span class="current" :class="{pending:metric.underReview}">{{ metric.underReview ? '待核定' : '当期' }} v{{ metric.version }}</span>
              <span>{{ behaviors[metric.timeBehavior] }} · {{ metric.unit }}</span>
              <span>{{ metric.geography }}</span>
            </div>
          </div>
          <dl class="summary">
            <div><dt>结果位置</dt><dd>{{ metric.results.length }} 处</dd></div>
            <div><dt>上游指标</dt><dd>{{ metric.inputs.length }} 项</dd></div>
            <div><dt>下游指标</dt><dd>{{ metric.dependents.length }} 项</dd></div>
          </dl>
          <div class="tabs" role="group" aria-label="指标详情视图">
            <button v-for="label in tabs" :key="label" :aria-pressed="tab===label" @click="tab=label">{{label}}</button>
          </div>
        </section>
        <p v-if="viewFailed" class="warning" role="status">本次访问未能确认写入，最近访问和排名可能未更新。</p>
        <div v-if="metric.underReview" class="warning" role="alert">
          <b>该期暂停复用判断</b>
          <p v-for="(reason, i) in metric.blockedReasons" :key="i">{{ reason }}</p>
          <p v-if="!metric.blockedReasons?.length">请联系指标负责人核对当前版本和引用依据。</p>
        </div>
        <div class="layout">
          <section class="dc-card main">
            <template v-if="tab==='固定报表结果'">
              <p class="time-rule"><b>{{ behaviors[metric.timeBehavior] }}</b>{{ useNotes[metric.timeBehavior] }}</p>
              <MetricResults :metric="metric" :period="applied.period" @locate="locate" @report="report" @stale="stale"/>
              <div v-if="!metric.results.length" class="source">
                <h3>{{ metric.formula ? '按计算说明追溯来源' : '核对统计依据' }}</h3>
                <p>{{ metric.formula || metric.definition }}</p>
                <button class="link" @click="tab=metric.formula?'计算依赖':'口径与制度'">
                  {{ metric.formula ? '查看计算关系' : '查看口径与制度' }}
                </button>
              </div>
            </template>
            <MetricHistory v-else-if="tab==='版本比较'" :version-id="metric.versionId"
              :id="metric.id" :period="applied.period" @stale="stale"/>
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
              <div class="flow" aria-label="计算关系">
                <span>{{ metric.inputs.length }} 个上游</span><ArrowRight :size="16"/><b>{{ metric.name }}</b>
                <ArrowRight :size="16"/><span>{{ metric.dependents.length }} 个下游</span>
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
              <h3><CalendarDays :size="17"/>当期口径 <span class="dc-chip">v{{ metric.version }}</span></h3>
              <p>{{ metric.definition }}</p>
              <button class="link" @click="copyDefinition">复制口径</button> <small role="status">{{copyStatus}}</small>
              <dl class="guardrails">
                <dt>统计日期</dt><dd>{{applied.period}}</dd>
                <dt>适用期间</dt><dd>{{ validity }}</dd>
                <dt>聚合方式</dt><dd>{{ metric.aggregation || '未登记聚合方式' }}</dd>
                <dt>空值处理</dt><dd>{{ metric.nullPolicy || '未登记空值处理' }}</dd>
              </dl>
              <div class="reference-source">
                <h3><BookOpen :size="17"/>制度依据</h3>
                <p>{{ metric.sourceTitle || '未登记' }}</p>
              </div>
            </section>
            <section class="dc-card side">
              <h3><FileSpreadsheet :size="17"/>引用报表 <span class="ref-count">{{ metric.references.length }}</span></h3>
              <button class="reference" v-for="ref in metric.references" :key="ref.versionId" @click="report(ref)">
                <b>{{ ref.reportName }} <ArrowUpRight :size="14"/></b>
                <span>{{ ref.reportCode }} · {{ ref.itemCode }} · {{ ref.position }}</span>
                <small>表样 {{ ref.formVersion }}</small>
              </button>
              <p v-if="!metric.references.length">本期暂无可见的报表引用。</p>
            </section>
          </aside>
        </div>
      </template>
      <MetricSelection v-else-if="comparing && selected.length>=1" :rows="selected" :period="applied.period"
        :source="fromCase" @mine="showMine" @close="comparing=false" @open="open" @stale="stale"/>
      <MetricCases v-else-if="view==='cases' && !metricId" :period="applied.period" :mine="ownCases" :dirty="dirty"
        @compare="prepareCase" @open="open" @browse="switchView('search')"/>
      <div v-else-if="!metricId" class="layout browse">
        <MetricDirectory :view="view" :discovery="discovery" :topics="topics" :system="applied.systemCode"
          :topic="view==='search' ? applied.topic : undefined" @select="selectTopic"/>
        <section class="dc-card main" ref="results" tabindex="-1" aria-label="指标检索与访问">
          <template v-if="view==='search' && page">
            <header class="list-head">
              <h2>{{ applied.topic || systemName || '全部指标' }} <small>{{ page.total }} 项</small></h2>
              <span>统计日 {{ applied.period }} · 勾选 1–3 项，对比口径、核对复用条件并登记案例</span>
            </header>
            <div class="facets">
              <div class="kinds" role="group" aria-label="指标类型">
                <button @click="filter({kind: undefined})" :aria-pressed="!applied.kind">全部类型</button>
                <button v-for="(label, key) in metricKinds" :key="key" @click="filter({kind:key})" :aria-pressed="applied.kind===key">{{ label }}</button>
              </div>
              <div class="selects">
                <select aria-label="结果频度" :value="applied.frequency || ''" :class="{chosen:applied.frequency}" @change="selectFacet('frequency',$event)">
                  <option value="">全部频度</option>
                  <option v-for="(label,key) in frequencies" :key="key" :value="key">{{ label }}度</option>
                </select>
                <select aria-label="时间属性" :value="applied.timeBehavior || ''" :class="{chosen:applied.timeBehavior}" @change="selectFacet('timeBehavior',$event)">
                  <option value="">时间属性</option>
                  <option v-for="(label,key) in behaviors" :key="key" :value="key">{{ label }}</option>
                </select>
                <select aria-label="结果绑定" :value="applied.hasResult || ''" :class="{chosen:applied.hasResult}" @change="selectFacet('hasResult',$event)">
                  <option value="">结果绑定</option>
                  <option value="yes">有结果位置</option><option value="no">无结果位置</option>
                </select>
              </div>
            </div>
            <div class="activity-controls">
              <span>使用按操作计，访问按用户每天去重</span>
              <button class="link" @click="switchView('rankings')">访问排名</button>
              <select v-model="usage" @change="load(0)" aria-label="使用类型">
                <option :value="undefined">全部使用</option><option value="COPY">复制口径</option>
                <option value="COMPARE">指标对比</option><option value="LOCATE">定位结果</option>
              </select>
              <select :value="days" aria-label="统计时段" @change="changeDays(Number(($event.target as HTMLSelectElement).value) as MetricDays)">
                <option value="7">近 7 天</option><option value="30">近 30 天</option>
              </select>
              <select v-model="sort" aria-label="指标排序" @change="load(0)">
                <option :value="undefined">默认排序</option><option value="uses">使用从高到低</option><option value="usesAsc">使用从低到高</option>
                <option value="views">访问从高到低</option><option value="viewsAsc">访问从低到高</option>
              </select>
            </div>
            <div class="applied" v-if="filtered">
              <span v-if="applied.systemCode || applied.topic">{{ [systemName, applied.topic].filter(Boolean).join(' / ') || '业务筛选' }}</span>
              <span v-if="applied.q">关键词 · {{ applied.q }}</span>
              <button class="link" @click="clearFilters"><X :size="14"/>清除筛选</button>
            </div>
            <template v-if="page.data.length">
              <div class="rows">
                <div class="row-layout legend"><span>对比</span><div class="grid">
                  <span>指标 / 业务归属</span><span>统计特征</span><span>结果粒度</span><span>固定报表位置</span>
                  <span class="activity-pair">
                    <button v-for="key in (['uses','views'] as const)" :key="key" @click="order(key)">{{key==='uses'?'使用':'访问'}}{{sort===key?'↓':sort===key+'Asc'?'↑':'↕'}}</button>
                  </span>
                </div></div>
                <div class="row-layout candidate" v-for="{row,result} in searchRows" :key="row.id" :class="{chosen:picked(row)}">
                  <label class="choice" :title="picked(row)?'从对照中移除':selected.length===3?'每次最多选三项':'加入指标对照'">
                    <input type="checkbox" :aria-label="'对比 '+row.name+' '+row.code" :checked="picked(row)"
                      :disabled="!picked(row) && selected.length>=3" @change="toggleSelection(row)"/>
                  </label>
                  <button class="grid metric-row" :aria-label="'查看指标 '+row.name+' '+row.code"
                    :data-metric="row.id" @click="open(row.id)">
                    <span class="title"><AssetIcon type="METRIC" :size="20"/><span>
                      <b>{{ row.name }}</b><code class="dc-tech">{{ row.code }}</code>
                      <small>{{ [row.systemName,row.topic].filter(Boolean).join(' / ') }}</small>
                    </span></span>
                    <span><b>{{ behaviors[row.timeBehavior] }}</b><small>{{ metricKinds[row.kind] }} · {{ row.unit }}</small></span>
                    <span v-if="result">
                      {{ frequencies[result.frequency] }} × {{ result.dimensions.join(' × ') || '全部合计' }}
                      <small>{{ row.geography }}</small>
                    </span>
                    <span v-else>{{ row.formula ? '按公式计算' : '暂无可见结果' }}<small>{{ row.geography }}</small></span>
                    <span>
                      <b v-if="result" class="position">{{ result.formCode }} · {{ result.position }}</b>
                      <span v-else>{{ row.inputs.length ? row.inputs.length+' 个上游指标' : '未绑定结果' }}</span>
                      <small v-if="row.underReview" class="review">暂停复用</small>
                      <small v-else-if="row.results.length>1">共 {{ row.results.length }} 个位置</small>
                      <small v-else>口径 v{{ row.version }}</small>
                    </span>
                    <span class="activity-pair"><b><em>使用 </em>{{row.uses??'—'}}</b><b><em>访问 </em>{{row.views??'—'}}</b></span>
                    <ChevronRight class="arrow" :size="16"/>
                    <span class="scope-note">
                      <span :title="row.definition">{{ row.definition }}</span>
                      <small>{{ useNotes[row.timeBehavior] }}</small>
                    </span>
                    <span v-if="applied.q && row.matchReasons?.length" class="matches">
                      <Search :size="13"/>匹配依据 · {{ row.matchReasons.join('、') }}
                    </span>
                  </button>
                </div>
              </div>
              <footer>
                <span>第 {{ offset+1 }}–{{ offset+page.data.length }} 项</span>
                <button class="link" :disabled="!offset" @click="load(offset-limit,true)">上一页</button>
                <button class="link" :disabled="page.nextOffset==null" @click="page.nextOffset!=null && load(page.nextOffset,true)">下一页</button>
              </footer>
            </template>
            <div v-else class="dc-empty"><p>此统计日及授权范围内没有匹配的已发布指标。</p></div>
          </template>
          <MetricActivity v-else-if="view!=='search' && discovery" :ranking="view==='rankings'"
            :period="applied.period" :system-name="systemName" :days="days" :items="view==='rankings'?discovery.rankings:discovery.recent"
            @open="open" @set-days="changeDays" @browse="switchView('search')"/>
          <p v-if="discoveryFailed" class="warning" role="status">
            业务体系和访问记录暂时不可用。<button class="link" @click="load()">重新获取</button>
          </p>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import {ChartNoAxesCombined,BarChart3} from 'lucide-vue-next'
import MetricBoard from './MetricBoard.vue'
import type {ActivitySort,Usage} from '@/api/metricLibrary'
import PortalBanner from "./PortalBanner.vue"
import CorrectionForm from '@/components/CorrectionForm.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { Columns3, ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, CalendarDays, ChevronRight, FileSpreadsheet, FunctionSquare, History, Search, X } from 'lucide-vue-next'
import AssetIcon from './AssetIcon.vue'
import MetricActivity from './MetricActivity.vue'
import MetricDirectory from './MetricDirectory.vue'
import MetricHistory from './MetricHistory.vue'
import MetricSelection from './MetricSelection.vue'
import MetricCases from './MetricCases.vue'
import type { CaseDetails, CaseTemplate } from '@/api/metricCases'
import { usePageRecheck } from '@/composables/usePageRecheck'
import MetricResults from './MetricResults.vue'
import { behaviors, useNotes, frequencies, metricApi, metricKinds, type Metric, type MetricKind, type MetricPage,
  type MetricQuery, type MetricRef, type MetricResult, type MetricDays, type MetricDiscovery, type MetricView } from '@/api/metricLibrary'
import { isConflict, isUnavailable } from '@/api/scopedReports'
import type { NavigationRequest, Section } from '@/api/portalNavigation'

const props = defineProps<{initial: NavigationRequest}>()
const emit = defineEmits<{
  navigate: [section: Section, context: NavigationRequest]
  remember: [context: NavigationRequest]
  period: [value: string]
  unavailable: []
}>()
const limit = 20
function monthEnd() {
  const now = new Date()
  const day = new Date(now.getFullYear(), now.getMonth(), 0)
  return [day.getFullYear(), String(day.getMonth()+1).padStart(2,'0'), String(day.getDate()).padStart(2,'0')].join('-')
}
const views = [
  {key:'search',label:'指标检索',icon:Search},
  {key:'cases',label:'复用案例',icon:BookOpen},
  {key:'recent',label:'最近访问',icon:History},
] as const
const initial = props.initial
const dashboard=ref(false),wide=ref(false),copyStatus=ref('')
const sort=ref<ActivitySort|undefined>(initial.metricSort)
const usage=ref<Usage|undefined>(initial.metricUsage)
function order(key:'uses'|'views'){
  sort.value=sort.value===key?(key==='uses'?'usesAsc':'viewsAsc'):sort.value===key+'Asc'?undefined:key
  void load(0)
}
function drill(query:MetricQuery){
  dashboard.value=false
  const {days:windowDays,usage:action,sort:order,...filters}=query
  days.value=windowDays||7
  usage.value=action
  sort.value=order
  view.value='search'
  search.value=''
  period.value=query.period
  applied.value=filters
  void load(0)
}
function track(row:Metric,action:Usage){
  void metricApi.recordUsage(row.id,applied.value.period,row.versionId,action).catch(()=>{})
}
async function copyDefinition(){
  const row=metric.value
  if(!row)return
  try{
    await navigator.clipboard.writeText(row.definition)
    if(metric.value===row){copyStatus.value='已复制';track(row,'COPY')}
  }catch{copyStatus.value='请选中口径文字手动复制'}
}
const view = ref<MetricView>(initial.metricView || 'search')
const days = ref<MetricDays>(initial.metricDays || 7)
const discovery = ref<MetricDiscovery>()
const discoveryFailed = ref(false), viewFailed = ref(false)
const metricId = initial.metricId
const period = ref(initial.period || monthEnd())
const search = ref(initial.q || '')
const applied = ref<MetricQuery>({period:period.value, q:initial.q, topic:initial.topic, systemCode:initial.metricSystem,
  frequency:initial.metricFrequency, timeBehavior:initial.metricTimeBehavior, hasResult:initial.metricHasResult,
  kind: Object.keys(metricKinds).find(key => key===initial.metricKind) as MetricKind | undefined})
const dirty = computed(() => period.value!==applied.value.period ||
  (!metricId && view.value==='search' && search.value.trim()!==(applied.value.q || '')))
const tooMany = computed(()=>!metricId && view.value==='search' && new Set(search.value.trim().toLowerCase().split(/\s+/)).size>8)
const filtered = computed(()=>Object.entries(applied.value).some(([key,value])=>key!=='period' && !!value))
const systemName = computed(()=>discovery.value?.systems.find(s=>s.code===applied.value.systemCode)?.name)
const offset = ref(Math.max(0, (initial.metricPage || 1)-1)*limit)
const page = ref<MetricPage>()
const metric = ref<Metric>()
// Avoid mounting and immediately aborting a case search before the initial permission check.
const loading = ref(view.value==='cases'), error = ref('')
const selected = ref<Metric[]>([])
const comparing = ref(false)
const fromCase=ref<CaseTemplate>()
const ownCases=ref(false)
function showMine(){
  ownCases.value=true
  switchView('cases')
}
function prepareCase(row:CaseDetails){
  if(!row.canCompare || dirty.value || row.period!==applied.value.period)return
  clearSelection()
  fromCase.value={id:row.id,target:row.target,title:row.title,scope:row.scope}
  view.value='search'
  period.value=applied.value.period
  search.value=''
  applied.value={period:row.period}
  void load(0,false,true,row.candidates)
}
function picked(m:Metric){return selected.value.some(item=>item.id===m.id)}
function toggleSelection(row:Metric){
  fromCase.value=undefined
  comparing.value=false
  if(picked(row))selected.value=selected.value.filter(item=>item.id!==row.id)
  else if(selected.value.length<3)selected.value.push(row)
}
function clearSelection(){
  fromCase.value=undefined
  selected.value=[]
  comparing.value=false
}
function compare(){
  if(dirty.value || !selected.value.length)return
  void load(offset.value,false,true,undefined,true)
}
const results = ref<HTMLElement>(), profile = ref<HTMLElement>()
const topics = computed(() => page.value?.topics || [])
// Pick a matching, authorized cell for the preview. Do not change server order or count.
const searchRows = computed(()=>{
  const {frequency,q}=applied.value
  const terms = q?.toLowerCase().split(/\s+/) || []
  return (page.value?.data || []).map(row=>{
    const cells=frequency ? row.results.filter(cell=>cell.frequency===frequency) : row.results
    let best=-1, result:MetricResult|undefined
    for (const cell of cells) {
      const text=[cell.formCode,cell.formVersion,cell.itemCode,cell.position,cell.bizName,
        cell.tableName,cell.columnName,...cell.dimensions].join(' ').toLowerCase()
      const score=terms.filter(word=>text.includes(word)).length
      if (score>best) {
        best=score
        result=cell
      }
      if (score===terms.length) break
    }
    return {row,result}
  })
})
const tabs = ['固定报表结果','口径与制度','计算依赖','版本比较'] as const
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
  const {period,q,topic,kind,systemCode,frequency,hasResult,timeBehavior} = applied.value
  return {period,q,topic,metricKind:kind,metricSystem:systemCode,metricPage:1+offset.value/limit,
    metricFrequency:frequency,metricTimeBehavior:timeBehavior,metricHasResult:hasResult,
    metricView:view.value,metricDays:days.value,metricSort:sort.value,metricUsage:usage.value}
}
function open(id:string) {
  emit('remember', {...context(), metricId, listFocus: id})
  emit('navigate', 'metrics', {...context(), metricId:id})
}
function back() {
  emit('navigate','metrics',{...context(), listFocus: metricId})
}
function locate(row:MetricResult, field=false) {
  if(metric.value)track(metric.value,'LOCATE')
  emit('navigate','assets',{assetId:row.datasetId, fieldId:field ? row.columnId : undefined, period:applied.value.period})
}
function report(row:MetricRef) {
  emit('navigate','reports',{itemId:row.itemId, period:applied.value.period, originItemId:row.itemId,
    originVersionId:row.versionId, originDatasetId:row.datasetId})
}
function submit() {
  if (!period.value || tooMany.value) return
  const q = !metricId && view.value==='search' ? search.value.trim() || undefined : applied.value.q
  if(applied.value.period!==period.value)clearSelection()
  applied.value = {...applied.value, period:period.value, q}
  emit('period',period.value)
  void load(metricId?offset.value:0)
}
function lastMonth() {
  period.value = monthEnd()
  submit()
}
function switchView(next: MetricView) {
  if (view.value===next) return
  clearSelection()
  if(next!=='cases')ownCases.value=false
  view.value=next
  void load()
}
function changeDays(next: MetricDays) {
  if (days.value===next) return
  days.value=next
  void load()
}
function selectTopic(systemCode?:string, topic?:string) {
  filter({systemCode,topic})
}
function selectFacet(key: 'frequency'|'timeBehavior'|'hasResult', event:Event) {
  const value=(event.target as HTMLSelectElement).value || undefined
  const change: Partial<MetricQuery> = {[key]:value}
  // Asking for a result frequency requires a visible result, and vice versa.
  if (key==='hasResult' && value==='no') change.frequency=undefined
  if (key==='frequency' && value && applied.value.hasResult==='no') change.hasResult=undefined
  filter(change)
}
function filter(change: Partial<MetricQuery>) {
  applied.value = {...applied.value, ...change}
  void load(0)
}
function clearFilters() {
  search.value = ''
  period.value = applied.value.period
  applied.value={period:period.value}
  void load(0)
}
function reset() {
  clearSelection()
  period.value = monthEnd()
  search.value = ''
  days.value=7
  applied.value={period:period.value}
  void load(0)
}
function stale() {
  clearSelection()
  active?.abort()
  loading.value=false
  viewFailed.value=false
  discovery.value=undefined
  metric.value = undefined
  page.value = undefined
  error.value = '指标版本、结果位置或访问权限已变化，请重新查询。'
  emit('unavailable')
}

async function recordView(row:Metric, signal:AbortSignal) {
  try {
    await metricApi.recordView(row.id,applied.value.period,row.versionId,signal)
  } catch (cause) {
    if (signal.aborted) return
    if (isUnavailable(cause) || isConflict(cause)) stale()
    else viewFailed.value=true
  }
}

async function discover(signal:AbortSignal) {
  try {
    const result = await metricApi.discovery(applied.value.period,days.value,applied.value.systemCode,signal)
    if (Array.isArray(result?.systems)) return result
  } catch (cause) {
    if (isUnavailable(cause)) throw cause
    if (!signal.aborted) discoveryFailed.value = true
  }
}

let active: AbortController | undefined
let restore = initial.listFocus
async function load(start=offset.value, focus=false, compareNow=false, candidates?:CaseDetails['candidates'],recordComparison=false) {
  active?.abort()
  active = new AbortController()
  const signal = active.signal
  const anchors = candidates ?? selected.value.map(({id,versionId})=>({id,versionId}))
  comparing.value=false
  loading.value = true
  error.value = ''
  discoveryFailed.value = viewFailed.value = false
  discovery.value = page.value = metric.value = undefined
  offset.value = start
  try {
    if (metricId) {
      copyStatus.value=""
      const current = await metricApi.detail(metricId, applied.value.period, signal)
      if (signal.aborted) return
      metric.value = current
      void recordView(current,signal)
    } else {
      // A shortlist lives only on this page. Recheck every off-page identity on each
      // search, focus change and comparison. Comparing must never count as a visit.
      const [directory,found,checked] = await Promise.all([
        discover(signal),
        view.value==='search' ? metricApi.list({...applied.value,days:days.value,sort:sort.value,usage:usage.value},start,limit,signal) : undefined,
        Promise.all(anchors.map(m=>metricApi.detail(m.id,applied.value.period,signal))),
      ])
      if (signal.aborted) return
      const day=applied.value.period
      if(checked.some((m,i)=>m.id!==anchors[i].id || m.versionId!==anchors[i].versionId ||
          m.validFrom>day || (m.validTo && m.validTo<=day) ||
          found?.data.some(r=>r.id===m.id && r.versionId!==m.versionId)))return stale()
      if(recordComparison && checked.length>1)checked.forEach(r=>track(r,'COMPARE'))
      selected.value=checked
      comparing.value=compareNow && checked.length>=1
      if (found && !found.data.length && start > 0) return void load(0,focus,compareNow)
      discovery.value=directory
      if (!directory && !found) discoveryFailed.value=true
      page.value=found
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
    } else if (metricId || comparing.value) {
      window.scrollTo?.({top:0})
      document.querySelector('main')?.scrollTo?.({top:0})
      profile.value?.focus({preventScroll:true})
    }
  } catch (cause) {
    if (signal.aborted) return
    clearSelection()
    if (isUnavailable(cause) || isConflict(cause)) stale()
    else error.value = '暂时无法读取指标库，请检查统计日期或稍后重试。'
  } finally {
    if (!signal.aborted) loading.value = false
  }
}
usePageRecheck(()=>{
  if(selected.value.length && !loading.value)void load(offset.value,false,comparing.value)
})
onMounted(() => void load())
onBeforeUnmount(() => active?.abort())
</script>

<style scoped>
.library .views{width:fit-content;margin:0 0 14px}
.activity-controls,.activity-pair{display:flex;align-items:center;gap:6px}
.activity-controls{flex-wrap:wrap;justify-content:flex-end;color:#5e7390;font-size:12px;padding:10px 0}
.activity-controls span{margin-right:auto}
.activity-controls select{border:1px solid #d7e2f3;border-radius:6px;color:#31587a;padding:6px;background:white}
.library .activity-pair{display:grid;grid-template-columns:1fr 1fr;text-align:center;font-variant-numeric:tabular-nums;color:#245eb6}
.activity-pair button{color:inherit;font:inherit}
.activity-pair em{display:none;font-style:normal}
@media(max-width:1000px){.activity-pair em{display:inline}.library .activity-pair{grid-column:1/-1}}

.library{overflow-wrap:anywhere}
.dc-container{container:metrics / inline-size}
.dc-page-head{align-items:center;flex-wrap:wrap;gap:15px}
.dc-subtitle b{color:var(--dc-primary-strong);font-variant-numeric:tabular-nums}
.views,.views button,.facets,.selects,.applied,.applied button,.matches,.summary,.flow{display:flex;align-items:center;gap:8px}
.views{padding:4px;border:1px solid var(--dc-border-strong);border-radius:11px;background:#ffffffb3;box-shadow:var(--dc-shadow-sm);gap:3px}
.views button{padding:9px 15px;white-space:nowrap;border-radius:8px;font-size:14px;color:var(--dc-text-2)}
.views button:hover{color:var(--dc-primary-strong)}
.views button[aria-pressed=true]{background:var(--dc-primary);box-shadow:0 3px 9px #2563eb2b;color:#fff;font-weight:650}
.facets{justify-content:space-between;flex-wrap:wrap;margin:12px 0 15px}
.selects{flex-wrap:wrap}
select{background:#fff;border:1px solid var(--dc-border);padding:6px 7px;min-height:33px;border-radius:7px;font:inherit;font-size:13px;color:var(--dc-text-2);cursor:pointer}
select.chosen{color:var(--dc-primary-strong);background:var(--dc-primary-soft);border-color:#89b3fe}
.applied{font-size:13px;color:var(--dc-text-2);flex-wrap:wrap;margin:0 0 12px}
.applied span{padding:4px 10px;background:var(--dc-surface-soft);border-radius:6px}
.applied .link{margin-left:auto;font-size:13px;gap:3px}
.matches{grid-column:1/-1;color:var(--dc-primary-strong);font-size:13px;gap:5px}
.matches svg{flex:none}
.summary{flex:none;align-self:center;margin-left:auto;gap:16px;text-align:center;border-left:1px solid var(--dc-border);padding:8px 0 8px 18px}
.summary dt,.guardrails dt{color:var(--dc-text-2);font-size:13px}
.summary dd{font-size:18px;font-weight:650;color:var(--dc-primary-strong)}
.guardrails{display:grid;grid-template-columns:68px minmax(0,1fr);gap:13px 12px;font-size:14px;line-height:1.6}
.guardrails,.reference-source{margin-top:15px;border-top:1px solid var(--dc-border);padding-top:15px}
.guardrails dd{white-space:pre-wrap}
.toolbar.detail-tools{padding:0;gap:12px;margin-bottom:12px}
.detail-tools .dc-back{margin:0 auto 0 0;display:inline-flex;align-items:center;gap:7px}
.detail-tools input,.detail-tools .primary{height:36px}
.flow{justify-content:center;gap:8px;font-size:14px;margin-top:18px}
.flow span,.flow b{padding:8px 10px;border:1px solid var(--dc-border);border-radius:8px;text-align:center}
.flow b{background:var(--dc-primary-soft);color:var(--dc-primary-strong)}
.flow svg{flex:none;color:var(--dc-text-2)}
button{border:0;background:none;color:inherit;cursor:pointer;padding:0}
button:disabled{opacity:.5;cursor:not-allowed}
h1,h2,h3,p,dl,dd{margin:0}
.dc-back{padding:0;font-size:14px;color:var(--dc-text-2)}
h1{font-size:23px;line-height:1.4}
.dc-title{font-size:var(--dc-font-title);margin-top:0}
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
.layout{display:grid;grid-template-columns:minmax(0,1fr) clamp(260px,29%,420px);gap:18px;align-items:start}
.browse{grid-template-columns:clamp(216px,21%,282px) minmax(0,1fr)}
.layout aside:not(.directory){display:grid;gap:15px;min-width:0}
.side{padding:18px}
.side h3 svg,.source h3 svg{color:var(--dc-primary)}
.kinds button{border-radius:8px;font-size:14px;color:var(--dc-text-2);padding:7px 12px}
.kinds button:hover,.metric-row:hover,.relation:hover,.reference:hover{background:#f6f9ff}
.kinds button[aria-pressed=true]{color:var(--dc-primary-strong);background:var(--dc-primary-soft);font-weight:650}
.main{padding:18px 20px;min-width:0;scroll-margin-top:80px}
.list-head{justify-content:space-between}
.kinds{gap:4px}
.rows{overflow:hidden;border:1px solid var(--dc-border);border-radius:10px}
.tray,.tray b,.picked,.scope-note,.time-rule{display:flex;align-items:center;gap:9px}
.tray{position:sticky;top:calc(var(--dc-topbar) + 6px);z-index:5;margin:0 0 14px;padding:11px 15px;flex-wrap:wrap;font-size:13px;box-shadow:var(--dc-shadow-md)}
.tray b,.time-rule b{color:var(--dc-primary-strong)}
.tray>span,.scope-note,.time-rule{color:var(--dc-text-2)}
.tray .link{margin-left:auto}
.picked{padding:5px 8px;border-radius:7px;font-size:13px;min-width:0;max-width:22%;color:var(--dc-primary-strong);background:var(--dc-primary-soft)}
.picked span,.scope-note>span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.picked svg{flex:none}
.tray .primary{font-size:13px;height:auto;padding-block:8px}
.scope-note{grid-column:1/-1;justify-content:space-between;font-size:13px}
.scope-note small{flex:none;margin-top:0}
.time-rule{padding-bottom:12px;margin-bottom:14px;border-bottom:1px solid var(--dc-border);font-size:14px}
.time-rule b{flex:none}
.source button{margin-top:10px}
.row-layout{display:grid;grid-template-columns:42px minmax(0,1fr);align-items:center}
.row-layout>span{text-align:center}
.candidate{border-top:1px solid var(--dc-border);padding:11px 15px}
.candidate.chosen{background:var(--dc-surface-soft)}
.choice{display:grid;place-items:center;cursor:pointer;height:100%}
.choice input{width:16px;height:16px;padding:0;cursor:pointer;accent-color:var(--dc-primary)}
.choice input:disabled{cursor:not-allowed}
.grid{display:grid;grid-template-columns:minmax(0,1.75fr) minmax(0,1.16fr) minmax(0,1.3fr) minmax(0,1fr) 116px 16px;gap:12px;align-items:center;width:100%;text-align:left}
.legend{font-size:13px;line-height:1.55;font-weight:650;color:#4a6484;background:#eff5ff;padding:11px 15px}
.metric-row{font-size:14px;padding-left:8px;scroll-margin-top:155px}
.legend .grid{padding-left:8px}
.metric-row:focus-visible{outline-offset:-2px}
.grid>span,.title span{min-width:0}
.title b{font-size:15px}.title small{margin-top:0}
.title code,.grid small{display:block;margin-top:3px}
.grid small,.reference small,.reference span{font-size:12px;color:var(--dc-text-2)}
.grid .review{color:#9e5b0c}
.position,.arrow,.metric-row:hover .title b,.relation:hover b,.reference:hover b{color:var(--dc-primary-strong)}
footer{justify-content:flex-end;margin-top:14px;gap:15px}
footer span{margin-right:auto}
.profile>div{min-width:0}
.profile{display:flex;flex-wrap:wrap;gap:14px;padding:19px 22px 0;margin-bottom:16px;align-items:center}
.profile .current{display:inline-flex;align-items:center;gap:5px;background:#eafaf4;color:#08735c;border-radius:5px;padding:3px 8px;font-weight:600}
.profile .current:before{content:"";width:6px;height:6px;background:currentColor;border-radius:50%}
.profile .pending{color:#9e5b0c;background:#fff5e1}
.profile .identity{align-items:baseline}
.profile .dc-tech{font-size:13px}
.profile p,.related p,.side p,.source p{color:var(--dc-text-2);line-height:1.75;margin-top:9px;font-size:14px;white-space:pre-wrap}
.profile .meta{font-size:13px;margin-top:12px;color:var(--dc-text-2);gap:6px 0}
.meta span:not(:last-child,.current){border-right:1px solid var(--dc-border-strong);padding-right:14px;margin-right:14px}
.tabs{gap:5px 29px;flex-basis:100%;margin:0}
.tabs button{margin-bottom:-1px;border-bottom:3px solid transparent;padding:6px 0 13px;font-size:15px;color:var(--dc-text-2)}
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
.meta .current{margin-right:14px}
.profile .identity h1{font-size:24px}
.profile .identity code{color:var(--dc-text-2);font-size:14px}
.profile .tabs{border-top:1px solid var(--dc-border);padding-top:5px}
.profile .summary dd{margin-top:4px}
.side h3{font-size:16px}
.side .guardrails dd{color:var(--dc-text)}
.side .reference{border-radius:8px;background:#f7faff;border:1px solid #e1ebfa;padding:12px 14px;gap:5px}
.side .reference:hover{border-color:#adc8f5;background:#f0f6ff}
.ref-count{font-size:13px;font-weight:500;color:var(--dc-text-2);padding:2px 7px;border-radius:5px;background:#f1f5fa}
.main .legend{background:#f3f7fd}
.metric-row .position{display:inline-block;background:#edf4ff;border-radius:5px;padding:3px 7px;font-size:13px}
.metric-row .dc-tech{font-size:13px;color:var(--dc-text-2);white-space:normal}
@container metrics (min-width:1001px){
  .dc-page-head>div{display:flex;align-items:center;gap:18px}
  .dc-subtitle{margin:0;border-left:1px solid var(--dc-border-strong);padding-left:18px}
  .candidate{padding:13px 16px}
  .metric-row small{font-size:13px}
  .main,.side{padding:20px 22px}
}
@container metrics (max-width:1000px){
  .browse{grid-template-columns:188px minmax(0,1fr)}
  .candidate,.legend{padding-inline:8px}
  .grid{gap:8px}
  .row-layout{grid-template-columns:30px minmax(0,1fr)}
  .metric-row .title :deep(.asset-icon){display:none}
}
@container metrics (max-width:820px){
  .profile{flex-wrap:wrap}
  .profile>div{flex:1 1 200px}
  .summary{width:100%;padding:10px 0 0;justify-content:space-around;border-left:0;border-top:1px solid var(--dc-border)}
  .layout{grid-template-columns:minmax(0,1fr)}
  .toolbar{gap:12px}
}
@container metrics (max-width:720px){
  .views{width:100%;max-width:460px;flex-wrap:wrap}
  .views button{justify-content:center;gap:5px;flex:1;padding:8px 6px;font-size:13px}
  .selects{gap:5px}
  select{font-size:13px;padding:5px 3px}
  .flow{gap:4px;font-size:13px}
  .flow span,.flow b{padding:6px}
  .metric-row .title small{margin:0}
  .main,.profile,.toolbar:not(.detail-tools){padding:14px}
  .profile{padding-bottom:0}
  .detail-tools .dc-back{flex:1 1 100%}
  .query,.active-date{flex:1 1 100%}
  .query input{font-size:13px}
  .profile{gap:10px}
  .profile :deep(.asset-icon){display:none}
  .legend{display:none}
  .metric-row{grid-template-columns:1fr 1fr;gap:8px 12px;font-size:13px}
  .candidate:nth-child(2){border-top:0}
  .candidate{align-items:start;padding-inline:6px 10px}
  .choice{height:24px}
  .scope-note{display:grid;grid-template-columns:minmax(0,1fr);gap:4px}
  .tray{padding:8px;gap:6px}
  .tray .picked{max-width:34%}
  .tray>span{display:none}
  .tray .primary{font-size:12px;padding:6px 9px}
  .metric-row .title{grid-column:1/-1}
  .metric-row>span:nth-child(2){grid-column:1/-1;display:flex;align-items:center;gap:7px}
  .metric-row>span:nth-child(2) small{margin:0}
  .metric-row .arrow{display:none}
  .kinds button{padding:6px 8px;font-size:13px}
  .tabs{gap:8px 15px}
  .tabs button{font-size:13px}
  .facts{grid-template-columns:73px minmax(0,1fr)}
}
@container metrics (max-width:370px){
  .views button svg{display:none}
  .views button{flex:1 0 40%}
  .dc-subtitle{font-size:13px}
  .kinds button{padding-inline:5px}
  .tabs{gap:8px}
}
</style>
