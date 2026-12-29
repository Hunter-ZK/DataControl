<template>
  <section class="metric-agent" aria-label="检查指标复用">
    <div class="dc-card requirements">
      <h2><ListChecks :size="20"/>已有报表能否满足取数需求？</h2>
      <p v-if="agentScope" class="scope-note"><ShieldCheck :size="16"/>仅核对已授权的指标定义与报表位置，不读取实际指标值。</p>
      <p>描述一个指标的统计时间、粒度和地区归属。问题只在本页解析，检索前请核对关键词和日期。</p>
      <textarea v-model="question" aria-label="指标取数需求" maxlength="500" rows="2"
        placeholder="例如，2026 年 9 月末的绿色贷款余额，按机构和绿色分类统计，机构所在地，单位元。"/>
      <form @submit.prevent="search()">
        <label>指标名称或编码<input type="search" v-model="keyword" maxlength="128" required placeholder="如 绿色贷款余额"/></label>
        <label>统计日期<input type="date" v-model="period" @change="commitDay" required/></label>
        <button class="lookup" :disabled="busy || !keyword.trim() || !period"><Search :size="16"/>检索候选</button>
      </form>
      <div v-if="question.trim()" class="suggested">
        <span>需求识别</span>
        <span v-if="goal.frequency">按{{ frequencies[goal.frequency] }}统计</span>
        <span v-if="goal.dimensions">{{ goal.dimensions.join(' × ') || '全部合计' }}</span>
        <span v-if="goal.geography">{{ goal.geography }}</span>
        <span v-if="goal.unit">{{ goal.unit }}</span>
        <span v-if="!keyword">请填写单个指标名称或编码</span>
      </div>
      <p class="warn" v-for="w in intent.warnings" :key="w" v-show="question.trim()">{{ w }}</p>
    </div>
    <p v-if="error" class="dc-card warn" role="alert">{{ error }}</p>
    <p v-else-if="busy" role="status" class="dc-card">正在核对版本和授权范围…</p>
    <div v-else-if="selected" class="dc-card confirmed">
      <header>
        <h2>{{ selected.name }} <code>{{ selected.code }}</code></h2>
        <div class="actions">
          <button @click="selected=undefined">重选指标</button>
          <button @click="emit('navigate','metrics',{metricId:selected.id,period})">在指标库查看<ArrowUpRight :size="15"/></button>
        </div>
      </header>
      <p>统计日 {{ period }} · 口径 v{{ selected.version }} · {{ selected.geography }} · {{ selected.unit }}</p>
      <p><b>指标含义</b>{{ selected.definition }}</p>
      <p><b>取数依据</b>{{ selected.sourceTitle || '未登记制度' }} {{ selected.sourceClause }}</p>
      <p><b>统计范围</b>{{ selected.filters || '未登记范围' }} · {{ selected.aggregation || '未登记聚合方式' }}</p>
      <div v-if="selected.underReview" class="warn" role="alert">
        <strong>当前口径待复核，暂不能判断复用。</strong>
        <p v-for="reason in selected.blockedReasons" :key="reason">{{ reason }}</p>
      </div>
      <p v-else-if="selected.results.length" class="tip">
        请确认下方条件。未指定的频度、单位和归属按候选口径预填。地区筛选、业务范围和实际数据仍需人工核实。
      </p>
      <MetricResults :key="selected.versionId" :agent-scope="agentScope" :technical="technical" :metric="selected" :period="period" :goal="goal"
        @stale="stale" @locate="locate" @collect="entry=>emit('collect',entry)"/>
    </div>
    <div v-else-if="page" class="dc-card candidates">
      <header>
        <h2>选择口径 · {{ page.total }}</h2>
        <span>{{ period }}</span>
      </header>
      <p v-if="!page.data.length">该统计日没有匹配的可见指标。请调整名称或日期。</p>
      <p v-else>核对定义、单位与归属后选择一个候选指标。</p>
      <button v-for="row in page.data" :key="row.id" class="candidate" @click="choose(row)">
        <span><strong>{{ row.name }}</strong> <code>{{ row.code }}</code> · {{ row.topic }} · v{{ row.version }}</span>
        <span>{{ row.definition }}</span>
        <span>{{ row.geography }} · {{ row.unit }} · {{ row.underReview ? '待复核' : row.results.length + ' 个结果位置' }}</span>
        <ChevronRight :size="17"/>
      </button>
      <footer v-if="offset || page.nextOffset!=null">
        <button :disabled="!offset" @click="search(offset-limit)">上一页</button>
        <span>{{ Math.floor(offset/limit)+1 }} / {{ Math.ceil(page.total/limit) }}</span>
        <button :disabled="page.nextOffset==null" @click="search(page.nextOffset ?? 0)">下一页</button>
      </footer>
    </div>
  </section>
</template>

<script setup lang="ts">
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {ArrowUpRight, ChevronRight, ListChecks, Search, ShieldCheck} from 'lucide-vue-next'
import {containsSensitiveInput,metadataWarning} from '@/utils/metadataInput'
import {usePageRecheck} from '@/composables/usePageRecheck'
import {metricApi, agentMetricApi, frequencies, type Metric, type MetricPage, type MetricResult} from '@/api/metricLibrary'
import type {NavigationRequest, Section} from '@/api/portalNavigation'
import {metricIntent} from '@/utils/metricIntent'
import type { Reference } from '@/api/extractionSpec'
import MetricResults from './MetricResults.vue'

const props = defineProps<{initialQuery:string; initialPeriod?:string; agentScope?:boolean; technical?:boolean}>()
const emit = defineEmits<{collect:[entry:Reference];period:[day:string];navigate:[section:Section, context:NavigationRequest]}>()
const question = ref(props.initialQuery)
const intent = computed(()=>metricIntent(question.value))
const goal = computed(()=>intent.value.goal)
const api = computed(()=>props.agentScope ? agentMetricApi : metricApi)
const retainedDay = ref(props.initialPeriod || '')
const period = ref(props.initialPeriod || intent.value.period)
function commitDay() {
  retainedDay.value=period.value
  if(period.value)emit('period',period.value)
}
const keyword = ref(intent.value.keyword)
const page = ref<MetricPage>()
const selected = ref<Metric>()
const busy = ref(false)
const error = ref('')
const limit = 8
const offset = ref(0)
let active:AbortController|undefined

function clear() {
  active?.abort()
  active = undefined
  selected.value = page.value = undefined
  busy.value = false
  error.value = ''
}
watch(question, ()=>{
  clear()
  keyword.value = intent.value.keyword
  const conflicting = intent.value.warnings.some(w=>w.includes('多个统计日'))
  period.value = conflicting ? '' : intent.value.period || retainedDay.value
}, {flush:'sync'})
watch([keyword,period],clear,{flush:'sync'})
onBeforeUnmount(clear)
function stale() {
  clear()
  error.value = '指标版本、绑定或访问权限已变化，请重新检索。'
}
async function load(task:(signal:AbortSignal)=>Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  active = new AbortController()
  const signal = active.signal
  try {
    await task(signal)
  } catch {
    if (!signal.aborted) {
      clear()
      error.value = '当前指标不可用，请核对访问权限或稍后重试。'
    }
  } finally {
    if (!signal.aborted) busy.value = false
  }
}
function search(start=0) {
  if (!keyword.value.trim() || !period.value || busy.value) return
  if(containsSensitiveInput(keyword.value,question.value)){clear();error.value=metadataWarning;return}
  commitDay()
  clear()
  return load(async signal=>{
    const response = await api.value.list({period:period.value,q:keyword.value.trim()},start,limit,signal)
    if (!signal.aborted) {
      page.value = response
      offset.value = start
    }
  })
}
function choose(row:Metric) {
  return load(async signal=>{
    const detail = await api.value.detail(row.id,period.value,signal)
    if (signal.aborted) return
    if (detail.versionId !== row.versionId || detail.id !== row.id) return stale()
    selected.value = detail
  })
}
usePageRecheck(async()=>{
  if(!props.agentScope) return
  const current=selected.value
  const hadPage=!!page.value
  clear()
  if(current) await choose(current)
  else if(hadPage) await search(offset.value)
})
function locate(row:MetricResult, field=false) {
  if(props.agentScope && !props.technical)return
  emit('navigate','assets',{assetId:row.datasetId, fieldId:field ? row.columnId : undefined,period:period.value})
}
</script>

<style scoped>
.metric-agent{width:min(100%,1040px);margin:0 auto;display:grid;grid-template-columns:minmax(0,1fr);gap:14px;font-size:14px;line-height:1.65;overflow-wrap:anywhere}
.dc-card{padding:21px 24px;display:grid;grid-template-columns:minmax(0,1fr);gap:9px}
h2,p{margin:0}
h2,header,footer,.actions,button,.suggested{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
header{justify-content:space-between}
p,label,.candidate span,header span,footer{color:var(--dc-text-2)}
h2{font-size:18px;line-height:1.4}
b,strong{color:var(--dc-text);padding-right:10px}
code{font-size:13px;color:var(--dc-primary-strong)}
textarea,input{font:inherit;color:var(--dc-text);border:1px solid var(--dc-border-strong);border-radius:8px;padding:8px 11px;width:100%;display:block;min-width:0;background:white}
textarea{resize:vertical;min-height:68px}
input{height:38px}
form{display:grid;grid-template-columns:minmax(0,1fr) minmax(150px,200px) auto;gap:12px;align-items:end}
label{font-size:13px}
button{border:0;background:transparent;color:var(--dc-primary-strong);cursor:pointer;font:inherit;padding:2px 4px;justify-content:center}
button:hover{color:var(--dc-primary)}
button:disabled{opacity:.5;cursor:not-allowed}
.lookup,.lookup:hover{background:var(--dc-primary);color:white;border-radius:8px;height:38px;padding:0 16px}
.suggested{color:var(--dc-text-2);font-size:13px}
.suggested span+span,.tip{color:var(--dc-primary-strong);background:var(--dc-primary-soft,#edf4ff);border-radius:6px;padding:3px 9px}
.warn{color:#935510}
.candidate{display:grid;grid-template-columns:1fr auto;gap:4px 12px;border:1px solid var(--dc-border);border-radius:8px;padding:12px 15px;text-align:left}
.candidate:hover{border-color:var(--dc-primary);background:var(--dc-surface-soft)}
.candidate span{grid-column:1}
.candidate svg{grid-column:2;grid-row:1 / 4}
footer{justify-content:center}
.scope-note{display:flex;align-items:center;gap:7px;color:#076d5a;font-size:13px}
.scope-note svg{flex:none}
.requirements h2 svg{color:var(--dc-primary)}
.requirements textarea{border-color:#b6cdf0;background:#fbfdff;padding:12px 14px}
.requirements :is(input,textarea):focus{outline:3px solid #e5efff;border-color:var(--dc-primary)}
.confirmed .tip,.confirmed .warn{padding:10px 13px;font-size:13px}
.confirmed .warn{background:#fff6e6;border-radius:8px}
.confirmed header,.candidates header{padding-bottom:10px;border-bottom:1px solid var(--dc-border)}
@media(max-width:640px){.dc-card{padding:15px}form{grid-template-columns:minmax(0,1fr)}}
</style>
