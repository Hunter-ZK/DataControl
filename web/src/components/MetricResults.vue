<template>
  <section class="results" aria-label="固定报表结果">
    <div v-if="!metric.results.length" class="dc-empty">
      当前范围没有登记可用的 ADS 结果位置。请先核对统计口径与计算依赖。
    </div>
    <template v-else>
      <section v-if="!goal && metric.results.length>1" class="compare" aria-label="结果位置对照">
        <h3>结果位置对照</h3>
        <p>同一指标可能同时有明细和合计。按需选用一处的粒度，避免重复汇总。</p>
        <div v-for="{row, key} in entries" :key="key" class="grain">
          <strong>{{ row.formCode }} · {{ row.position }}<small>{{ row.itemCode }} · {{ row.formVersion }}</small></strong>
          <span>{{ grain(row) }}<small>可汇总维度 · {{ row.additiveDimensions.join('、') || '未登记' }}</small></span>
          <button v-if="!metric.underReview" type="button" class="link" :aria-label="'采用 '+row.formCode+' '+row.position+' 的粒度'"
            @click="adopt(row)">采用此粒度<ArrowRight :size="14"/></button>
        </div>
      </section>
      <form v-if="!metric.underReview" class="assessment" @submit.prevent="assess">
        <header>
          <h3><ListChecks :size="18"/>复用判断 <small>{{period}}</small></h3>
          <button type="button" class="link" @click="reset">{{ goal ? '恢复建议条件' : '恢复首项条件' }}</button>
        </header>
        <div class="criteria">
          <label>目标频度
            <select v-model="request.frequency" required>
              <option v-if="goal?.frequency===''" value="">请选择</option>
              <option v-for="(label, key) in frequencies" :key="key" :value="key">{{ label }}</option>
            </select>
          </label>
          <label>计量单位<input v-model="request.unit" required maxlength="64" /></label>
          <label>归属口径<input v-model="request.geography" required maxlength="160" /></label>
        </div>
        <div class="dimensions" role="group" aria-label="目标维度">
          <span>目标维度</span>
          <button v-for="dim in dimensions" type="button" :key="dim"
            :aria-pressed="request.dimensions.includes(dim)" @click="toggle(dim)">
            <Check v-if="request.dimensions.includes(dim)" :size="14"/>{{ dim }}
          </button>
          <input v-model="extra" type="text" aria-label="补充目标维度" maxlength="160" placeholder="其他维度，用逗号分隔"/>
        </div>
        <label v-if="goal && !goal.dimensions && !target.length" class="confirm-total">
          <input v-model="confirmedTotal" type="checkbox" required/>未识别出目标维度。若需求是全部合计，请勾选确认，否则请选择或填写维度。
        </label>
        <footer>
          <span>按{{ target.length ? ' ' + target.join(' × ') + ' ' : '全部合计' }}核对，只检查已登记的口径和结果结构。</span>
          <button class="submit" type="submit" :disabled="busy || !request.frequency || !request.unit.trim() || !request.geography.trim() || needsConfirmation">
            {{ busy ? '核对中…' : '判断能否复用' }} <ArrowRight :size="15"/>
          </button>
        </footer>
        <p role="alert" v-if="error">{{ error }}</p>
      </form>
      <div class="list-caption">
        <b>结果位置 · {{ metric.results.length }}</b>
        <span role="status" aria-live="polite">{{ decisions.size ? '已核对，逐项查看下方结论' : '仅展示元数据' }}</span>
      </div>
      <article v-for="{row, verdict, key, reference} in entries" :key="key" class="binding" :aria-label="row.formCode+' '+row.position">
        <header :class="{assessed:!!verdict}">
          <div class="address"><FileSpreadsheet :size="18"/><b>{{ row.formCode }}</b> <span>表样 {{ row.formVersion }}</span>
            <span>表项 {{ row.itemCode }}</span></div>
          <strong class="cell">单元格 {{ row.position }}</strong>
          <button v-if="agentScope && verdict && !metric.underReview" type="button" class="locate" @click="collect(verdict)">
            加入需求单
          </button>
          <button v-if="reference" type="button" class="locate" @click="emit('report', reference)">
            <LocateFixed :size="16"/>定位表项
          </button>
        </header>
        <template v-if="verdict">
          <section class="verdict" :class="verdict.decision" role="status">
            <CircleCheck v-if="verdict.decision==='DIRECT'" :size="20" aria-hidden="true"/>
            <TriangleAlert v-else :size="20" aria-hidden="true"/>
            <div>
              <b>{{ labels[verdict.decision] }}</b>
              <p v-for="(reason, i) in verdict.reasons" :key="i">{{ reason }}</p>
              <p v-if="verdict.decision==='DIRECT'">登记口径可复用，实际批次和数据是否齐备仍需核实。</p>
            </div>
          </section>
          <table class="audit" aria-label="复用条件对照">
            <thead>
              <tr><th>核对项</th><th>本次需求</th><th>已发布结果 · {{ row.formCode }} {{ row.position }}</th><th>对照</th></tr>
            </thead>
            <tbody>
              <tr v-for="line in criteriaFor(row)" :key="line.label">
                <th scope="row">{{ line.label }}</th><td>{{ line.need }}</td><td>{{ line.published }}</td>
                <td><span :class="line.same ? 'same' : 'diff'">
                  <Check v-if="line.same" :size="15" aria-hidden="true"/>{{ line.same ? '一致' : '有差异' }}
                </span></td>
              </tr>
            </tbody>
          </table>
        </template>
        <dl>
          <template v-if="!agentScope || (technical && row.tableName && row.columnName)">
          <dt>结果表</dt><dd>
            <button class="link" @click="emit('locate', row)">
              {{ row.bizName }} <code>{{ row.tableName }}</code><ArrowUpRight :size="14"/>
            </button>
          </dd>
          <dt>结果字段</dt><dd>
            <button class="link" @click="emit('locate', row, true)">
              <code>{{ row.columnName }}</code> <ArrowUpRight :size="14"/>
            </button>
          </dd>
          </template>
          <dt>统计粒度</dt><dd>{{ grain(row) }}</dd>
          <dt>可汇总维度</dt><dd>{{ row.additiveDimensions.join('、') || '未登记可汇总维度' }}</dd>
          <template v-if="!agentScope || technical"><dt>定位条件</dt><dd>{{ row.conditions || '未登记附加条件' }}</dd></template>
        </dl>
      </article>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowRight, ArrowUpRight, Check, CircleCheck, FileSpreadsheet, ListChecks, LocateFixed, TriangleAlert } from 'lucide-vue-next'
import { frequencies, metricApi, agentMetricApi, resultKey, type Metric, type MetricDecision, type MetricRef, type MetricResult, type ReuseRequest } from '@/api/metricLibrary'
import { isConflict, isUnavailable } from '@/api/scopedReports'

import type { Reference } from '@/api/extractionSpec'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'
import type { ReuseGoal } from '@/utils/metricIntent'

const props = defineProps<{ metric: Metric; period: string; goal?: ReuseGoal; agentScope?: boolean; technical?: boolean }>()
const emit = defineEmits<{ collect:[entry:Reference]; locate: [row: MetricResult, field?: boolean]; report: [reference: MetricRef]; stale: [] }>()
const labels: Record<MetricDecision['decision'], string> = {
  DIRECT: '可直接复用', AGGREGATE: '需要汇总', REVIEW: '需要复核', REJECT: '不可复用',
}
const dimensions = computed(() => Array.from(new Set(props.metric.results.flatMap(r => r.dimensions))))
const extra = ref('')
const confirmedTotal = ref(false)
function grain(row: MetricResult) {
  return frequencies[row.frequency] + ' × ' + (row.dimensions.join(' × ') || '全部合计')
}
function adopt(row: MetricResult) {
  invalidate()
  extra.value = ''
  request.value.frequency = row.frequency
  request.value.dimensions = [...row.dimensions]
}
function defaults() {
  const first = props.metric.results[0]
  const wanted = props.goal ? props.goal.dimensions || [] : first?.dimensions || []
  extra.value = wanted.filter(d=>!dimensions.value.includes(d)).join('、')
  return {versionId: props.metric.versionId, period: props.period,
    frequency: props.goal?.frequency ?? first?.frequency ?? 'MONTH',
    unit: props.goal?.unit ?? props.metric.unit, geography: props.goal?.geography ?? props.metric.geography,
    dimensions: wanted.filter(d=>dimensions.value.includes(d))}
}
const request = ref(defaults())
const target = computed(() => Array.from(new Set([...request.value.dimensions,
  ...extra.value.split(/[,，、]/).map(x => x.trim()).filter(Boolean)])))
const needsConfirmation = computed(()=>props.goal && !props.goal.dimensions && !target.value.length && !confirmedTotal.value)
const decisions = ref(new Map<string, MetricDecision>())
const error = ref('')
const busy = ref(false)
// Normalize A1 coordinates the same way as the reporting registry (C06 and C6).
const address = (value: string) => value.toUpperCase().replace(/^([A-Z]+)0*([1-9][0-9]*)$/, '$1$2')
const entries = computed(() => props.metric.results.map(row => {
  const key = resultKey(row)
  // Only jump to a unique reference supplied by this authorized metric. An ADS
  // result and its report source can belong to different datasets.
  const refs = props.goal ? [] : props.metric.references.filter(ref=>
    ref.reportCode.toLowerCase()===row.formCode.toLowerCase() && ref.itemCode.toLowerCase()===row.itemCode.toLowerCase() &&
    ref.formVersion===row.formVersion && address(ref.position)===address(row.position))
  const reference = refs.length===1 ? refs[0] : undefined
  return {row, key, reference, verdict: decisions.value.get(key)}
}))

// Explain exact matches only. The server alone decides whether a difference
// allows aggregation, requires review or makes reuse impossible.
function criteriaFor(row: MetricResult) {
  const { frequency, geography, unit } = request.value
  const dims = target.value
  return [
    {label:'统计频度',need:frequency && frequencies[frequency],published:frequencies[row.frequency],
      same:frequency===row.frequency},
    {label:'统计维度',need:dims.join(' × ') || '全部合计',published:row.dimensions.join(' × ') || '全部合计',
      same:dims.length===row.dimensions.length && dims.every(d=>row.dimensions.includes(d))},
    {label:'计量单位',need:unit.trim(),published:props.metric.unit,same:unit.trim()===props.metric.unit},
    {label:'地区归属',need:geography.trim(),published:props.metric.geography,same:geography.trim()===props.metric.geography},
  ]
}
let active: AbortController | undefined
function invalidate() {
  active?.abort()
  active = undefined
  decisions.value.clear()
  assessed.value=undefined
  error.value = ''
  busy.value = false
}
function reset() {
  invalidate()
  confirmedTotal.value = false
  request.value = defaults()
}
function toggle(dim: string) {
  const current = request.value.dimensions
  request.value.dimensions = current.includes(dim) ? current.filter(d => d !== dim) : [...current, dim]
}
watch(target, ()=>{confirmedTotal.value = false}, {flush: 'sync'})
watch([request, extra, confirmedTotal], invalidate, {deep: true, flush: 'sync'})
onBeforeUnmount(invalidate)

const assessed=ref<ReuseRequest>()
function collect(row:MetricDecision) {
  if(!props.agentScope || !assessed.value || props.metric.underReview)return
  emit('collect',{kind:'metric',id:props.metric.id,period:props.period,request:assessed.value,
    key:resultKey(row),decision:row.decision})
}
async function assess() {
  const frequency = request.value.frequency
  if (busy.value || props.metric.underReview || !frequency || needsConfirmation.value) return
  invalidate()
  if (containsSensitiveInput(request.value.unit,request.value.geography,...target.value)){
    error.value=metadataWarning
    return
  }
  if (target.value.length > 32 || target.value.some(d => d.length > 64)) {
    error.value = '最多选择 32 个维度，每个维度不超过 64 个字符。'
    return
  }
  busy.value = true
  active = new AbortController()
  const signal = active.signal
  const body: ReuseRequest = {...request.value, frequency, unit: request.value.unit.trim(), geography: request.value.geography.trim(), dimensions: target.value}
  try {
    const rows = await (props.agentScope ? agentMetricApi : metricApi).assess(props.metric.id, body, signal)
    if (signal.aborted) return
    // Resolve by fixed form address, never API ordering. A changed result set requires a fresh detail.
    const map = new Map(rows.map(row => [resultKey(row), row]))
    if (map.size !== rows.length || map.size !== entries.value.length ||
        entries.value.some(e => !map.has(e.key))) {
      emit('stale')
      return
    }
    assessed.value = body
    decisions.value = map
  } catch (cause) {
    if (signal.aborted) return
    if (isUnavailable(cause) || isConflict(cause)) emit('stale')
    else error.value = '暂时无法核对。请检查频度、单位、归属和维度后重试。'
  } finally {
    if (!signal.aborted) busy.value = false
  }
}
</script>

<style scoped>
.results{display:grid;grid-template-columns:minmax(0,1fr);container:reuse / inline-size;gap:12px;line-height:1.6;overflow-wrap:anywhere}
header,footer,.list-caption,.address,.dimensions,.submit,h3,.link{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header,footer,.list-caption{justify-content:space-between}
h3,p,dl,dd{margin:0}
h3{font-size:17px}
button{border:0;background:none;padding:0;cursor:pointer;color:inherit}
.link,.address svg{color:var(--dc-primary-strong)}
.link{text-align:left;font-size:13px;min-width:0;max-width:100%}
.link:hover{text-decoration:underline}
.compare p,.grain small{font-size:13px;color:var(--dc-text-2);font-weight:400;display:block}
.compare p{margin:4px 0 10px}
.grain{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.6fr) auto;align-items:center;gap:10px;padding:9px 0;border-top:1px solid var(--dc-border);font-size:14px}
.assessment{display:grid;gap:12px;border-bottom:1px solid var(--dc-border);padding-bottom:14px}
.confirm-total{display:flex;align-items:center;gap:8px;cursor:pointer}
.confirm-total input{width:16px;height:16px;flex:none}
.criteria{display:grid;grid-template-columns:minmax(100px,1fr) minmax(120px,1.25fr) minmax(120px,2fr);gap:12px}
label,.dimensions>span,.list-caption span,.address span,footer span,dt{font-size:13px;color:var(--dc-text-2)}
input,select{display:block;min-width:0;width:100%;border-radius:7px;border:1px solid var(--dc-border-strong);background:#fff;color:var(--dc-text);font:inherit;font-size:14px;height:34px;padding:4px 9px}
label{display:grid;gap:4px;min-width:0}
.dimensions input{flex:1 1 162px}
.dimensions button{display:inline-flex;align-items:center;gap:3px;background:#fff;border:1px solid var(--dc-border-strong);padding:4px 9px;font-size:13px;border-radius:7px}
.dimensions button[aria-pressed=true]{color:var(--dc-primary-strong);border-color:#80aff8;background:#e5efff}
.submit{font-size:14px;font-weight:600;background:var(--dc-primary);color:#fff;border-radius:8px;padding:8px 14px}
.submit:hover{background:var(--dc-primary-strong)}
.submit:disabled{opacity:.6;cursor:not-allowed}
footer span{flex:1 1 215px}
p[role=alert]{color:var(--dc-danger);font-size:13px}
.binding{border:1px solid var(--dc-border);border-radius:10px;overflow:hidden}
.binding header{padding:11px 15px;background:#f6f9fd;border-bottom:1px solid var(--dc-border)}
.address{margin-right:auto}
.locate{display:inline-flex;align-items:center;gap:5px;padding:6px 10px;border-radius:7px;background:var(--dc-primary);color:#fff;font-size:13px}
.audit{border-collapse:collapse;table-layout:fixed;width:100%;text-align:left;font-size:14px;line-height:1.6}
.audit th,.audit td{padding:10px 14px;border-bottom:1px solid var(--dc-border)}
.audit th{font-weight:500}
.audit thead th{font-size:13px;background:#f4f7fb;color:var(--dc-text-2)}
.audit th:first-child{width:21%}
.audit th:last-child{width:17%}
.audit td span{display:inline-flex;align-items:center;gap:4px}
.same{color:#08735c}.diff{color:#985409;font-weight:600}
.cell{font:600 14px var(--dc-mono);color:#2057b9}
dl{display:grid;grid-template-columns:86px minmax(0,1fr);gap:9px 10px;font-size:14px;padding:14px 16px}
code{font:13px var(--dc-mono)}
.verdict{display:flex;align-items:flex-start;gap:10px;margin:14px;padding:13px 15px;border-radius:8px;color:#855313;background:#fff7df;font-size:14px}
.verdict.DIRECT{background:#e9faf5;color:#076953}
.verdict.REJECT{background:#fff2f0;color:#ad3842}
.verdict svg{flex:none;margin-top:2px}
.verdict b{font-size:16px}
.verdict p{margin-top:4px;font-size:13px}
h3 svg{color:var(--dc-primary)}
h3 small{font-size:13px;color:var(--dc-text-2);font-weight:500;border-left:1px solid var(--dc-border);padding-left:10px}
.assessment .criteria label{gap:6px;font-weight:500}
.assessment .dimensions button{padding:6px 10px}
.assessment select,.assessment input:not([type=checkbox]){height:36px}
.assessment input:focus,.assessment select:focus{outline:2px solid #b9d2fc;outline-offset:1px}
.assessment footer{padding-top:2px}
.list-caption b{font-size:15px}
.binding{display:flex;flex-direction:column;min-width:0}
.binding .assessed{order:1;border-bottom:none;border-top:1px solid var(--dc-border);background:#f8faff}
.binding dl{order:2}
.binding .cell{padding:3px 8px;border-radius:6px;background:#e9f2ff}
.binding .address b{color:var(--dc-text)}
.binding .verdict{border:1px solid #f7db9c}
.binding .verdict.DIRECT{border-color:#b5e8d9}
.binding .verdict.REJECT{border-color:#f4c7c7}
.binding .audit th{font-weight:600}
.binding .audit tr:last-child :is(th,td){border-bottom:0}
.binding .audit td:last-child span{font-weight:600;font-size:13px}
@container reuse (min-width:780px){
  .binding dl{grid-template-columns:84px minmax(0,1fr) 88px minmax(0,1fr);gap:12px 15px;padding:17px 18px}
  .binding dl dd:last-child:nth-child(4n+2){grid-column:2/-1}
  .binding .audit :is(td,th){padding:12px 17px}
}
@container reuse (max-width:550px){
  .audit th,.audit td{font-size:13px;padding:9px 6px}
  .audit th:first-child,.audit th:last-child{width:20%}
  .audit td span svg{display:none}
  .verdict{margin:9px;padding:11px}

  .grain{grid-template-columns:minmax(0,1fr) minmax(0,1.5fr)}
  .grain button{grid-column:1/-1}
  .criteria{grid-template-columns:1fr 1fr}
  .criteria label:last-child{grid-column:1/-1}
  dl{grid-template-columns:1fr;gap:3px}
  dd+dt{margin-top:7px}
}
</style>
