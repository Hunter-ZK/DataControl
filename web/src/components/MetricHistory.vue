<template>
  <section aria-label="口径版本比较" class="history">
    <div class="header">
      <h3>口径沿革</h3>
      <div v-if="previous" class="selector" role="group" aria-label="显示范围">
        <button :aria-pressed="!changesOnly" @click="changesOnly=false">全部 {{ comparison.length }} 项</button>
        <button :aria-pressed="changesOnly" @click="changesOnly=true">只看变化 {{ changes.length }}</button>
      </div>
    </div>
    <p v-if="busy" role="status">正在核对历史口径…</p>
    <p v-else-if="failed" role="alert">暂时无法读取口径记录。<button @click="load">重试</button></p>
    <template v-else-if="current">
      <label v-if="others.length>1">对照版本
        <select v-model="previousId">
          <option v-for="row in others" :key="row.versionId" :value="row.versionId">v{{ row.version }} · {{ row.effectiveFrom }} 生效</option>
        </select>
      </label>
      <p v-if="!others.length">截至该日仅有当前版本可见。</p>
      <div v-else-if="changes.length" class="impact">
        <TriangleAlert :size="20" aria-hidden="true"/>
        <div><b>{{ impact }}</b>
          <p>当期口径自 {{ current.effectiveFrom }} 起适用。{{ material.length ? '跨期比较前，请核对原文及业务影响。' : '请核对统计日所在的有效区间。' }}</p>
        </div>
      </div>
      <p v-else>两个版本的展示项均一致。</p>
      <div class="matrix" :class="{compare:previous}">
        <div class="row labels">
          <span>比较项</span><strong><b>当期 v{{ current.version }}</b><small>{{ current.effectiveFrom }} 生效</small></strong>
          <strong v-if="previous"><b>对照 v{{ previous.version }}</b><small>{{ previous.effectiveFrom }} 生效</small></strong>
        </div>
        <div v-for="line in visible" :key="line.name" class="row" :class="{changed:line.changed}">
          <span>{{ line.name }}<small v-if="line.changed">有变更</small></span>
          <div><InlineDiff v-if="line.diff" :runs="line.diff.after" addition/><template v-else>{{ line.now }}</template></div>
          <div v-if="previous"><InlineDiff v-if="line.diff" :runs="line.diff.before"/><template v-else>{{ line.then }}</template></div>
        </div>
      </div>
      <div v-if="material.length" class="key"><span>＋ 当期新增</span><span>− 原文删除</span></div>
      <p>截至 {{ period }} 的已发布版本。有效期不含截止日。对照仅用于核对口径，复用判断仍按当期版本进行。</p>
    </template>
    <p v-else>截至该日暂无可见版本记录。</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { TriangleAlert } from 'lucide-vue-next'
import { diffText } from './reports/textDiff'
import InlineDiff from './reports/InlineDiff.vue'
import { metricApi, type MetricVersion } from '@/api/metricLibrary'
import { isConflict, isUnavailable } from '@/api/scopedReports'
const props = defineProps<{id:string; period:string; versionId:string}>()
const emit = defineEmits<{stale:[]}>()
const versions = ref<MetricVersion[]>([])
const current = computed(()=>versions.value.find(row=>row.versionId===props.versionId))
const others = computed(()=>versions.value.filter(row=>row.versionId!==props.versionId))
const previousId = ref('')
const previous = computed(()=>others.value.find(row=>row.versionId===previousId.value))
const columns: [string,(row:MetricVersion)=>string][] = [
  ['有效期',row=>row.effectiveFrom+(row.effectiveTo?' 至 '+row.effectiveTo:' 起，未设截止日')],
  ['定义',row=>row.definition],
  ['名称',row=>row.name],
  ['业务归属',row=>[row.systemName,row.topic].filter(Boolean).join(' / ')],
  ['统计粒度',row=>row.grain || '未登记'],
  ['计量单位',row=>row.unit],
  ['统计范围',row=>row.filters || '未登记'],
]
const comparison = computed(()=>columns.filter(([name])=>name!=='统计范围' ||
  current.value?.filters!==undefined || previous.value?.filters!==undefined).map(([name,read])=>{
  const now = current.value && read(current.value)
  const then = previous.value && read(previous.value)
  const changed=!!previous.value && now!==then
  const diff=changed && name!=='有效期' ? diffText(then || '',now || '') : undefined
  return {name, now, then, changed, diff}
}))
const changesOnly = ref(false)
const changes = computed(()=>comparison.value.filter(line=>line.changed))
const material = computed(()=>changes.value.filter(line=>line.name!=='有效期'))
const visible = computed(()=>changesOnly.value && previous.value ? changes.value : comparison.value)
const impact = computed(()=>{
  const items=material.value
  if (!items.length) return '版本有效期有变化'
  return items.map(item=>item.name).join('、')+'有变化'
})
const busy = ref(false), failed = ref(false)
const controller = new AbortController()
const { signal } = controller
async function load() {
  if (busy.value) return
  busy.value=true
  failed.value=false
  try {
    const rows = await metricApi.history(props.id,props.period,signal)
    if (signal.aborted) return
    versions.value = rows
    if (rows.length && !current.value) return emit('stale')
    previousId.value=others.value[0]?.versionId || ''
  } catch (error) {
    if (signal.aborted) return
    if (isUnavailable(error) || isConflict(error)) emit('stale')
    else failed.value=true
  } finally {
    if (!signal.aborted) busy.value=false
  }
}
onMounted(load)
onBeforeUnmount(()=>controller.abort())
</script>

<style scoped>
.history{container:history / inline-size;min-width:0}
.header,label{display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:13px;color:var(--dc-text-2)}
.header{justify-content:space-between}
.selector{display:flex;gap:3px;padding:3px;background:#f1f5fb;border-radius:8px}
.selector button{padding:6px 11px;color:var(--dc-text-2);border-radius:6px;font-size:14px}
.selector button[aria-pressed=true]{background:#fff;color:var(--dc-primary-strong);box-shadow:0 1px 4px #223d7215;font-weight:650}
.impact{display:flex;gap:11px;align-items:flex-start;margin-top:14px;padding:14px 16px;color:#854707;background:#fff8e9;border:1px solid #f3dfb6;border-radius:9px}
.impact svg{flex:none}
.impact p{margin-top:5px;color:inherit;line-height:1.5}
.key{display:flex;gap:18px;font-size:13px;margin-top:14px;color:#046852}
.key span+span{color:#902924}
h3{font-size:17px;color:var(--dc-text);margin:0}
label{margin-top:12px}
select{font:inherit;font-size:14px;border:1px solid var(--dc-border-strong);border-radius:7px;background:#fff;padding:7px;color:var(--dc-text)}
p{font-size:13px;color:var(--dc-text-2);margin:11px 0 0}
button{color:var(--dc-primary-strong);background:none;border:0;cursor:pointer}
.matrix{overflow:hidden;border:1px solid var(--dc-border);border-radius:10px;margin-top:14px}
.row{display:grid;grid-template-columns:85px minmax(0,1fr);font-size:14px;line-height:1.65}
.compare .row{grid-template-columns:minmax(92px,16%) repeat(2,minmax(0,1fr))}
.labels{background:#f5f8fc}
.row>*{min-width:0;padding:13px 15px;overflow-wrap:anywhere}
.row>*+*{border-left:1px solid var(--dc-border)}
.compare .row>*:nth-child(2){background:#f7faff}
.compare .labels strong:nth-child(2){background:#eaf2ff;color:#164fac}
.row+.row{border-top:1px solid var(--dc-border)}
.row span{color:var(--dc-text-2)}
.row>span{background:#f7f9fc}
.changed small{display:block;color:#92500c}
.labels small{display:block;margin-top:3px;color:var(--dc-text-2);font-size:12px;font-weight:500}
.labels span{align-self:center;font-size:13px}
.matrix .changed>span{background:#fff9ef}
.matrix .changed>span small{font-size:12px}
@container history (max-width:500px){
  .row>*{padding:6px;border:0}
  .compare .row>span{font-weight:600}
  .row,.compare .row{grid-template-columns:minmax(0,1fr);padding:10px}
  .labels span{display:none}
  .compare .labels{grid-template-columns:repeat(2,minmax(0,1fr))}
  .changed small{display:inline;margin-left:8px}
  .compare .row div:before{content:"当期 · ";color:var(--dc-primary-strong)}
  .compare .row div+div:before{content:"对照 · ";color:var(--dc-text-2)}
}
</style>
