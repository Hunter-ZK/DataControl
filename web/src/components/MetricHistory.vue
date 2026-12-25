<template>
  <section aria-label="口径版本比较">
    <div class="header">
      <h3>口径沿革</h3>
      <span>截至 {{ period }} 的已发布版本</span>
    </div>
    <p v-if="busy" role="status">正在核对历史口径…</p>
    <p v-else-if="failed" role="alert">暂时无法读取口径记录。<button @click="load">重试</button></p>
    <template v-else-if="current">
      <label v-if="others.length">对照版本
        <select v-model="previousId">
          <option v-for="row in others" :key="row.versionId" :value="row.versionId">v{{ row.version }} · {{ row.effectiveFrom }} 生效</option>
        </select>
      </label>
      <p v-else>截至该日仅有当前版本可见。</p>
      <div class="matrix" :class="{compare:previous}">
        <div class="row labels">
          <span>比较项</span><strong>当期 v{{ current.version }}</strong><strong v-if="previous">对照 v{{ previous.version }}</strong>
        </div>
        <div v-for="line in comparison" :key="line.name" class="row" :class="{changed:line.changed}">
          <span>{{ line.name }}<small v-if="line.changed">有变更</small></span>
          <div>{{ line.now }}</div><div v-if="previous">{{ line.then }}</div>
        </div>
      </div>
      <p>有效期不含截止日。对照仅用于核对口径，复用判断仍按当期版本进行。</p>
    </template>
    <p v-else>截至该日暂无可见版本记录。</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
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
  ['名称',row=>row.name],
  ['业务归属',row=>[row.systemName,row.topic].filter(Boolean).join(' / ')],
  ['定义',row=>row.definition],
  ['统计粒度',row=>row.grain || '未登记'],
  ['计量单位',row=>row.unit],
]
const comparison = computed(()=>columns.map(([name,read])=>{
  const now = current.value && read(current.value)
  const then = previous.value && read(previous.value)
  return {name, now, then, changed:!!previous.value && now!==then}
}))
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
.header,label{display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:13px;color:var(--dc-text-2)}
.header{justify-content:space-between}
h3{font-size:15px;color:var(--dc-text);margin:0}
label{margin-top:12px}
select{font:inherit;font-size:14px;border:1px solid var(--dc-border-strong);border-radius:7px;background:#fff;padding:7px;color:var(--dc-text)}
p{font-size:13px;color:var(--dc-text-2);margin:11px 0 0}
button{color:var(--dc-primary-strong);background:none;border:0;cursor:pointer}
.matrix{overflow:hidden;border:1px solid var(--dc-border);border-radius:10px;margin-top:14px}
.row{display:grid;grid-template-columns:85px minmax(0,1fr);gap:10px;font-size:14px;padding:12px 14px}
.compare .row{grid-template-columns:85px repeat(2,minmax(0,1fr))}
.labels{background:var(--dc-primary-soft)}
.row+.row{border-top:1px solid var(--dc-border)}
.row span{color:var(--dc-text-2)}
.changed{background:#fffbf2}
.changed small{display:block;color:#92500c}
@container metrics (max-width:620px){
  .row,.compare .row{grid-template-columns:minmax(0,1fr);padding:10px}
  .labels span{display:none}
  .compare .labels{grid-template-columns:repeat(2,minmax(0,1fr))}
  .changed small{display:inline;margin-left:8px}
  .compare .row div:before{content:"当期 · ";color:var(--dc-primary-strong)}
  .compare .row div+div:before{content:"对照 · ";color:var(--dc-text-2)}
}
</style>
