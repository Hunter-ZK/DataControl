<template>
  <section class="dc-card selection" aria-label="指标口径对照">
    <header>
      <h2>指标口径对照 <span>{{ period }} · {{ rows.length }} 项</span></h2>
      <button class="link" type="button" @click="emit('close')"><ArrowLeft :size="15"/>继续选指标</button>
    </header>
    <p v-if="source">已带入「{{source.title}}」的目标条件。请按当前统计日重新核对并说明选用与排除理由。</p>
    <div class="switch" v-if="rows.length>1">
      <span>{{ differences.length ? '重点核对 ' + differences.map(x=>x.label).slice(0,4).join('、') : '展示项一致，仍需核对业务含义。' }}</span>
      <label><input type="checkbox" v-model="onlyDifferences"/>只看口径差异（{{ differences.length }}）</label>
    </div>
    <div class="matrix" tabindex="0" aria-label="同一统计日各指标的定义、规则与结果位置">
      <table :style="{minWidth:(110+rows.length*235)+'px'}">
        <thead><tr>
          <th scope="col">对照项</th>
          <th v-for="row in rows" :key="row.id" scope="col">
            <button class="link" @click="emit('open', row.id)">{{ row.name }}<ArrowUpRight :size="15"/></button>
            <small>{{ row.code }} · v{{ row.version }}</small>
            <small>{{ [row.departmentName,row.systemName,row.topic].filter(Boolean).join(' / ') }}</small>
          </th>
        </tr></thead>
        <tbody>
          <tr v-for="line in onlyDifferences?differences:lines" :key="line.label" :class="{different:line.different}">
            <th scope="row">{{ line.label }}<small v-if="line.different">有差异</small></th>
            <td v-for="(value,i) in line.values" :key="rows[i].id">{{ value || '未登记' }}</td>
          </tr>
          <tr>
            <th scope="row">固定报表<br/>与结果粒度</th>
            <td v-for="row in rows" :key="row.id">
              <p v-if="row.underReview" class="review">暂停复用 · {{ row.blockedReasons.join(' ') || '待核定' }}</p>
              <template v-if="!row.results.length">
                <p>无可见的固定报表结果</p>
                <button class="link" @click="emit('open', row.id)">查看指标依据</button>
              </template>
              <article v-for="cell in row.results" :key="resultKey(cell)">
                <b>{{ cell.formCode }} · {{ cell.position }}</b> <small>{{ cell.itemCode }} · 表样 {{ cell.formVersion }}</small>
                <p>{{ frequencies[cell.frequency] }} × {{ cell.dimensions.join(' × ') || '全部合计' }}</p>
                <p v-if="cell.dimensions.length">可汇总维度 · {{ cell.additiveDimensions.join('、') || '未登记' }}</p>
                <button v-if="!row.underReview" class="link" type="button" @click="adopt(row,cell)"
                  :aria-label="'按 '+row.code+' '+cell.formCode+' '+cell.position+' 填入目标'">按此结果填入目标<ArrowDown :size="14"/></button>
              </article>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <form v-if="eligible.length" @submit.prevent="assess">
      <h3><ListChecks :size="18"/>用同一需求核对结果</h3>
      <div class="criteria">
        <label>目标时间属性<select required v-model="goal.behavior">
          <option value="">请选择属性</option>
          <option v-for="(name,key) in behaviors" :key="key" :value="key">{{ name }}</option>
        </select></label>
        <label>目标频度<select required v-model="goal.frequency">
          <option value="">请选择频度</option>
          <option v-for="(name,key) in frequencies" :key="key" :value="key">{{ name }}</option>
        </select></label>
        <label>计量单位<input v-model="goal.unit" required maxlength="64" placeholder="按需求填写"/></label>
        <label>地区归属<input v-model="goal.geography" required maxlength="160" placeholder="按需求填写"/></label>
      </div>
      <div class="dimensions" role="group" aria-label="目标维度">
        <span>目标维度</span>
        <button type="button" :aria-pressed="goal.total" @click="total">全部合计</button>
        <button type="button" v-for="dim in dimensions" :key="dim" :aria-pressed="goal.dims.includes(dim)" @click="toggle(dim)">{{ dim }}</button>
        <input aria-label="其他目标维度" v-model="goal.extra" placeholder="其他维度，用逗号分隔" maxlength="160" @input="goal.total=false"/>
      </div>
      <footer>
        <span>仅比较登记的结果结构。先确认指标定义和统计范围符合需求，再核对实际批次。</span>
        <button class="submit" type="submit" :disabled="!ready || busy">{{ busy?'核对中…':'逐项核对复用条件' }}</button>
      </footer>
      <p v-if="error" role="alert">{{ error }}</p>
      <section v-if="checks.length" aria-label="各结果复用判断" aria-live="polite">
        <div class="outcome" v-for="{metric,note,decisions} in checks" :key="metric.id">
          <b>{{ metric.name }}<small>{{ metric.code }} · v{{ metric.version }}</small></b>
          <div>
            <span v-if="note" class="review">{{ note }}</span>
            <article v-for="d in decisions" :key="resultKey(d)">
              <strong :class="d.decision">{{ labels[d.decision] }}</strong> {{ d.formCode }} · {{ d.position }} · {{ d.itemCode }}
              <p v-for="reason in d.reasons" :key="reason">{{ reason }}</p>
            </article>
          </div>
          <button type="button" class="link" @click="emit('open',metric.id)">查看依据<ArrowUpRight :size="14"/></button>
        </div>
      </section>
    </form>
    <p v-else class="review">所选指标均无可核验的当期结果，请先查看计算依赖或待核定原因。</p>
    <MetricCaseSubmission v-if="checks.length && submittedTarget" :choices="checks" :target="submittedTarget"
      :source="source" @mine="emit('mine')"/>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowDown, ArrowLeft, ArrowUpRight, ListChecks } from 'lucide-vue-next'
import { behaviors, frequencies, metricApi, resultKey, useNotes, type Metric, type MetricDecision,
  type MetricFrequency, type MetricResult, type TimeBehavior } from '@/api/metricLibrary'
import { isConflict, isUnavailable } from '@/api/scopedReports'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'

import MetricCaseSubmission from './MetricCaseSubmission.vue'
import type { CaseTarget, CaseTemplate } from '@/api/metricCases'

const props=defineProps<{rows:Metric[];period:string;source?:CaseTemplate}>()
const emit=defineEmits<{open:[id:string];close:[];stale:[];mine:[]}>()
const fields: [string,(m:Metric)=>string][]=[
  ['时间属性', m=>behaviors[m.timeBehavior]+' · '+useNotes[m.timeBehavior]],
  ['指标定义', m=>m.definition],
  ['统计范围', m=>m.filters],
  ['地区归属', m=>m.geography],
  ['计量单位', m=>m.unit],
  ['汇总规则', m=>m.aggregation],
  ['计算公式', m=>m.formula],
  ['空值处理', m=>m.nullPolicy],
  ['适用期间', m=>m.validFrom+' 起'+(m.validTo?'，至 '+m.validTo+' 前':'，未设截止日')],
  ['制度依据', m=>[m.sourceTitle,m.sourceClause].filter(Boolean).join(' · ')],
]
const onlyDifferences=ref(false)
const lines=computed(()=>fields.map(([label,read])=>{
  const values=props.rows.map(read)
  return {label, values, different: new Set(values).size>1}
}))
const differences=computed(()=>lines.value.filter(x=>x.different))
const eligible=computed(()=>props.rows.filter(r=>!r.underReview && r.results.length))
const dimensions=computed(()=>[...new Set(eligible.value.flatMap(m=>m.results.flatMap(r=>r.dimensions)))])
const blankGoal=()=>({behavior:'' as TimeBehavior|'',frequency:'' as MetricFrequency|'',unit:'',geography:'',
  dims:[] as string[],extra:'',total:false})
const goal=ref(blankGoal())
if(props.source){
  const t=props.source.target
  goal.value={behavior:t.timeBehavior,frequency:t.frequency,unit:t.unit,geography:t.geography,
    dims:t.dimensions.filter(d=>dimensions.value.includes(d)),total:!t.dimensions.length,
    extra:t.dimensions.filter(d=>!dimensions.value.includes(d)).join('、')}
}
const target=computed(()=>[...new Set([...goal.value.dims,...goal.value.extra.split(/[,，、]/).map(x=>x.trim()).filter(Boolean)])])
const ready=computed(()=>!!(goal.value.behavior && goal.value.frequency && goal.value.unit.trim() && goal.value.geography.trim() &&
  (goal.value.total ? !target.value.length : target.value.length)))
function adopt(m:Metric, r:MetricResult){
  goal.value={behavior:m.timeBehavior,frequency:r.frequency,unit:m.unit,geography:m.geography,
    dims:[...r.dimensions],extra:'',total:!r.dimensions.length}
}
function total(){
  goal.value.dims=[]
  goal.value.extra=''
  goal.value.total=true
}
function toggle(dim:string){
  goal.value.total=false
  const dims=goal.value.dims
  goal.value.dims=dims.includes(dim)?dims.filter(d=>d!==dim):[...dims,dim]
}

const labels={DIRECT:'可直接复用',AGGREGATE:'需要汇总',REVIEW:'需要复核',REJECT:'不可复用'}
type Check={metric:Metric;note:string;decisions:MetricDecision[]}
const checks=ref<Check[]>([])
const submittedTarget=ref<CaseTarget>()
const busy=ref(false), error=ref('')
let request:AbortController|undefined
function clear(){
  request?.abort()
  request=undefined
  checks.value=[]
  submittedTarget.value=undefined
  busy.value=false
  error.value=''
}
watch(goal,clear,{deep:true,flush:'sync'})
watch([()=>props.period,()=>props.rows],()=>{goal.value=blankGoal()},{flush:'sync'})
onBeforeUnmount(clear)

async function assess(){
  const {behavior,frequency,unit,geography}=goal.value
  if(!ready.value || !frequency || !behavior || busy.value)return
  clear()
  if(containsSensitiveInput(unit,geography,...target.value)){error.value=metadataWarning;return}
  if(target.value.length>32 || target.value.some(d=>d.length>64)){error.value='最多选择 32 个维度，每个维度不超过 64 个字符。';return}
  busy.value=true
  request=new AbortController()
  const signal=request.signal
  const need={period:props.period,frequency,unit:unit.trim(),geography:geography.trim(),dimensions:[...target.value]}
  try {
    // All candidates use the same target, but only an assessment for that exact metric
    // version and complete set of fixed cells is sufficient to show a positive decision.
    const all=await Promise.all(props.rows.map(async (metric):Promise<Check>=>{
      const skip=(note:string)=>({metric,note,decisions:[]})
      if(metric.underReview)return skip('待核定，已暂停复用。')
      if(!metric.results.length)return skip('未绑定可见结果，请查看计算依据。')
      if(metric.timeBehavior!==behavior)return skip('时间属性不同，'+behaviors[metric.timeBehavior]+'不能替代'+behaviors[behavior]+'。')
      const decisions=await metricApi.assess(metric.id,{...need,versionId:metric.versionId},signal)
      const mapped=new Map(decisions.map(d=>[resultKey(d),d]))
      if(mapped.size!==decisions.length || mapped.size!==metric.results.length ||
        !metric.results.every(c=>mapped.has(resultKey(c))))throw new Changed()
      return {metric,note:'',decisions:metric.results.map(c=>mapped.get(resultKey(c))!)}
    }))
    if(!signal.aborted){
      checks.value=all
      submittedTarget.value={...need,timeBehavior:behavior}
    }
  } catch(cause) {
    if(signal.aborted)return
    clear()
    if(cause instanceof Changed || isConflict(cause) || isUnavailable(cause))emit('stale')
    else error.value='本次未能完整核对，请重新检查目标条件或稍后重试。'
  } finally {
    if(!signal.aborted)busy.value=false
  }
}
class Changed extends Error {}
</script>

<style scoped>
.selection{padding:18px 22px;min-width:0;line-height:1.6;font-size:14px}
header,.switch,.link,h3,footer,.dimensions,.switch label{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
header,.switch,footer{justify-content:space-between}
h2,h3,p{margin:0}
h2{font-size:18px}
h2 span,small,.switch,footer span,.dimensions>span{font-size:13px;color:var(--dc-text-2);font-weight:400}
h2 span{margin-left:10px}
h3{font-size:16px}
h3 svg{color:var(--dc-primary)}
.switch{margin:10px 0}
.switch input{accent-color:var(--dc-primary)}
button{cursor:pointer;background:none;color:inherit;padding:0;border:0;font:inherit}
.link{color:var(--dc-primary-strong);gap:3px;text-align:left}
.link:hover{text-decoration:underline}
.link svg{flex:none}
.matrix{border:1px solid var(--dc-border);border-radius:10px;overflow:auto;max-height:55vh}
table{width:100%;border-spacing:0;table-layout:fixed;text-align:left}
td,th{padding:10px 14px;vertical-align:top;white-space:pre-wrap;background:white}
tr+tr>*{border-top:1px solid var(--dc-border)}
th{position:sticky;left:0;z-index:1}
th:first-child{width:110px}
thead th{background:#f1f6ff;top:0;left:auto;z-index:2;border-bottom:1px solid var(--dc-border)}
thead th:first-child{left:0;z-index:3}
thead .link{font-size:15px;font-weight:650}
small{display:block;margin-top:2px}
.different th{background:#fff9e9}
.different small,.review,.AGGREGATE,.REVIEW{color:#90510a}
article+article{border-top:1px dashed var(--dc-border);padding-top:8px;margin-top:8px}
article .link{margin-top:5px;font-size:13px}
form{margin-top:20px}
.criteria{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:10px 0}
.criteria label{display:grid;gap:6px;color:var(--dc-text-2);font-size:13px}
.criteria select,.criteria input,.dimensions input,.dimensions button{font:inherit;font-size:14px;background:white;color:var(--dc-text);border:1px solid var(--dc-border-strong);border-radius:7px;padding:6px 10px;min-width:0}
.dimensions button[aria-pressed=true]{color:var(--dc-primary-strong);background:var(--dc-primary-soft);border-color:#88aef9}
.dimensions input{flex:1 1 150px}
footer{margin:14px 0}
footer span{flex:1 1 240px}
.submit{font-size:14px;font-weight:600;background:var(--dc-primary);color:white;border-radius:8px;padding:8px 14px}
.submit:disabled{cursor:not-allowed;opacity:.6}
.outcome{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2.8fr) auto;gap:14px;border-top:1px solid var(--dc-border);padding:16px 0}
.DIRECT{color:var(--dc-success)}
.REJECT,[role=alert]{color:var(--dc-danger)}
@container metrics (max-width:720px){
  .selection{padding:12px}
  .criteria{grid-template-columns:repeat(2,minmax(0,1fr))}
  .outcome{grid-template-columns:minmax(0,1fr)}
  th:first-child{width:80px}
  th,td{padding:8px}
}
</style>
