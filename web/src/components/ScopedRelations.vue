<template>
  <section class="relation">
    <dialog ref="workspace" :id="workspaceId" aria-label="关系与血缘工作区" @close="expanded=false" />
    <Teleport defer :to="'#'+workspaceId" :disabled="!expanded">
      <div class="explorer">
        <header class="panel-head">
          <div>
            <h3>{{ expanded ? row.bizName : '关系与血缘' }}</h3>
            <p v-if="expanded"><code>{{ row.tableName }}</code></p>
            <p>点选当前表字段追踪来源和去向。点击相邻表或字段查看详情。</p>
          </div>
          <label class="pick-field" v-if="row.columns.length">
            <span>追踪字段</span>
            <select aria-label="定位当前表字段" :value="pin" @change="selectTrace">
              <option value="">全部字段</option>
              <option v-for="field in row.columns" :key="field.assetId" :value="field.assetId">
                {{field.columnName}}{{field.cnName ? ' · '+field.cnName : ''}}
              </option>
            </select>
          </label>
          <button class="expand" @click="toggleWorkspace">
            <Minimize2 v-if="expanded" :size="15"/><Maximize2 v-else :size="15"/>
            {{ expanded ? '收起工作区' : '展开关系工作区' }}
          </button>
        </header>
        <dl class="summary-grid">
          <div v-if="pin" class="trace-summary" aria-live="polite">
            <dt>当前追踪　{{selectedColumn?.columnName}}</dt>
            <dd>{{fields.length}} 条映射 · {{fields.filter(e=>e.target.id===pin).length}} 上游 / {{fields.filter(e=>e.source.id===pin).length}} 下游</dd>
          </div>
          <div v-if="!pin"><dt>上游资产</dt><dd>{{ ready ? upstreamCount : '—' }}</dd></div>
          <div v-if="!pin"><dt>下游资产</dt><dd>{{ ready ? downstreamCount : '—' }}</dd></div>
          <div><dt>已载入字段映射</dt><dd>{{ mappings.length }}{{ truncated ? '+' : '' }}</dd></div>
          <div><dt>已确认表关系</dt><dd>{{ ready ? confirmed : '—' }}</dd></div>
        </dl>

        <section ref="graph" class="graph">
          <ScopedLineageGraph :row="row" :nodes="nodes" :edges="edges" :links="fields" :pin="pin" :expanded="expanded"
            @open="open" @trace="trace" />
          <p v-if="status==='loading' && !edges.length" class="empty" role="status">正在读取关联表…</p>
          <p v-else-if="status==='error' && !edges.length" class="empty" role="alert">
            关联表加载失败 <el-button link type="primary" @click="emit('retry')">重试关联表</el-button>
          </p>
          <p v-else-if="!edges.length" class="empty">暂无可见直接关联</p>
          <div v-if="edges.length && (more || status==='loading-more' || status==='error')" class="notice" role="status">
            {{ status==='error' ? '后续关系加载失败。' : '' }}统计及筛选仅涵盖已载入的 {{ edges.length }} 条表关系及对应映射。
            <el-button link type="primary" :disabled="status==='loading-more'" @click="emit('more')">
              {{ status==='loading-more' ? '正在加载…' : status==='error' ? '重试加载更多' : '加载更多表关系' }}
            </el-button>
          </div>
        </section>

        <LineagePaths :asset-id="row.assetId" :field-id="pin" @open="open"/>
        <slot name="contracts"/>
        <section class="field-section">
          <header>
            <h4>字段级血缘 <small aria-live="polite">{{ fields.length }} / {{ mappings.length }}</small></h4>
            <el-input v-model="term" :prefix-icon="Search" clearable placeholder="筛选字段关系" aria-label="筛选字段关系" />
          </header>
          <div class="filters">
            <div role="group" aria-label="字段映射方向">
              <button v-for="d in directions" :key="d" :aria-pressed="direction===d" @click="direction=d">{{ d }}</button>
            </div>
            <div class="choices">
              <select v-model="relationType" aria-label="映射类型">
                <option value="">全部映射</option><option value="DIRECT">直接映射</option>
                <option value="DERIVED">加工派生</option><option value="UNKNOWN">类型未登记</option>
              </select>
              <select v-model="proof" aria-label="证据状态">
                <option value="">全部证据</option><option value="CONFIRMED">已确认</option>
                <option value="INFERRED">推断</option><option value="UNKNOWN">待核验</option>
              </select>
            </div>
            <button v-if="pin" class="pinned" aria-label="取消字段定位" @click="clearPin">
              {{ selectedColumn?.columnName || '指定字段' }} <X :size="13"/>
            </button>
          </div>
          <p v-if="truncated" class="notice">部分字段映射未载入，筛选及追踪范围限于已载入的记录。</p>
          <div class="field-rows">
            <article v-for="(link,i) in fields.slice(0,fieldLimit)" :key="i">
              <button @click="go(link.source)"><small>{{ link.source.table }}</small><code>{{ link.source.column }}</code></button>
              <span class="transform"><ArrowRight :size="16" aria-hidden="true"/>
                <small v-if="link.relationType==='DERIVED'">派生</small>
                <small v-else-if="link.relationType==='DIRECT'">直接</small>
              </span>
              <button @click="go(link.target)"><small>{{ link.target.table }}</small><code>{{ link.target.column }}</code></button>
              <small class="evidence" :class="{ verified:link.evidence==='CONFIRMED' }">
                {{ link.evidence==='CONFIRMED'?'已确认':link.evidence==='INFERRED'?'推断':'待核验' }}
              </small>
            </article>
            <button v-if="fieldLimit<fields.length" class="more-fields" @click="fieldLimit+=batchSize">
              展示更多字段映射（{{ fieldLimit }} / {{ fields.length }}）
            </button>
            <p v-if="!fields.length" class="empty">
              {{ !mappings.length?'未查到授权范围内的字段映射。':'当前筛选范围内没有字段映射。' }}
            </p>
          </div>
        </section>
      </div>
    </Teleport>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from 'vue'
import { ArrowRight, Maximize2, Minimize2, Search, X } from 'lucide-vue-next'
import type { ScopedDatasetDetail, ScopedFieldEnd, ScopedLineagePage } from '@/api/client'
import LineagePaths from './LineagePaths.vue'
import ScopedLineageGraph, { type ScopedNeighbour } from './ScopedLineageGraph.vue'

const props=defineProps<{row:ScopedDatasetDetail; edges:ScopedNeighbour[]; pages?:ScopedLineagePage[]; status:string; focusField?:string; more?:boolean}>()
const emit=defineEmits<{open:[id:string,field?:string];retry:[];more:[];'update:focusField':[id?:string]}>()
const workspaceId='lineage-workspace-'+useId()
const workspace=ref<HTMLDialogElement>()
const expanded=ref(false)
defineExpose({expand:()=>{if(!expanded.value)toggleWorkspace()}})
function toggleWorkspace(){
  if(expanded.value){workspace.value?.close();return}
  workspace.value?.showModal()
  expanded.value=true
  void nextTick(()=>workspace.value?.querySelector('button')?.focus())
}
function open(id:string,field?:string){
  if(expanded.value)workspace.value?.close()
  emit('open',id,field)
}
function go(endpoint:ScopedFieldEnd){open(endpoint.datasetId,endpoint.id)}

const ready=computed(()=>props.status==='ready' || props.edges.length>0)
const upstreamRows=computed(()=>props.edges.filter(e=>e.direction.startsWith('上游')))
const downstreamRows=computed(()=>props.edges.filter(e=>e.direction.startsWith('下游')))
const upstreamCount=computed(()=>new Set(upstreamRows.value.map(e=>e.id)).size)
const downstreamCount=computed(()=>new Set(downstreamRows.value.map(e=>e.id)).size)
const confirmed=computed(()=>props.edges.filter(e=>!e.fieldOnly && e.proof==='已确认').length)
const nodes=computed(()=>new Map((props.pages??[]).flatMap(p=>p.nodes??[]).map(n=>[n.assetId,n])))
// Prefer the authorized page payload. Older servers include mappings in the table detail only.
const graphPages=computed(()=>props.pages?.filter(p=>p.fieldLinks!==undefined)??[])
const truncated=computed(()=>graphPages.value.length
  ? graphPages.value.some(page=>page.fieldLinksTruncated)
  : props.row.fieldLinksTruncated)
const mappings=computed(()=>{
  if(!graphPages.value.length)return props.row.fieldLinks??[]
  const rows=graphPages.value.flatMap(page=>page.fieldLinks??[])
  return Array.from(new Map(rows.map(link=>[JSON.stringify([link.source.datasetId,link.source.id,
    link.target.datasetId,link.target.id,link.evidence,link.relationType]),link])).values())
})
const term=ref(''), proof=ref(''), relationType=ref('')
const graph=ref<HTMLElement>()
const batchSize=100
const fieldLimit=ref(batchSize)
const directions=['全部','上游来源','下游使用'] as const
const direction=ref<typeof directions[number]>('全部')
const selectedColumn=computed(()=>props.row.columns.find(c=>c.assetId===props.focusField))
const pin=computed(()=>selectedColumn.value?.assetId ?? '')
function clearPin(){emit('update:focusField',undefined)}
function selectTrace(event:Event){
  const id=(event.target as HTMLSelectElement).value
  if(!id)clearPin()
  else if(props.row.columns.some(field=>field.assetId===id))emit('update:focusField',id)
}
function trace(id:string){
  if(pin.value===id){ clearPin(); return }
  emit('update:focusField',id)
}
watch(pin, id=>{
  if(!id)return
  // A new trace starts in both directions, independently of a prior list search.
  term.value=''
  direction.value='全部'
  proof.value=relationType.value=''
  void nextTick(()=>graph.value?.querySelector('.field.selected')?.scrollIntoView({block:'nearest'}))
},{immediate:true})
const fields=computed(()=>{
  const search=term.value.trim().toLowerCase()
  return mappings.value.filter(link=>{
    const ends=[link.source,link.target]
    if(proof.value && proof.value!==link.evidence)return false
    if(relationType.value && relationType.value!==(link.relationType||'UNKNOWN'))return false
    if(pin.value && !ends.some(e=>e.datasetId===props.row.assetId && e.id===pin.value))return false
    if(direction.value==='上游来源' && link.target.datasetId!==props.row.assetId)return false
    if(direction.value==='下游使用' && link.source.datasetId!==props.row.assetId)return false
    return ends.some(e=>(e.table+'.'+e.column).toLowerCase().includes(search))
  })
})
watch(fields,()=>{fieldLimit.value=batchSize})
</script>

<style scoped>
.relation,.explorer{min-width:0;color:var(--dc-text-2);font-size:13px}
.explorer{display:grid;grid-template-columns:minmax(0,1fr);gap:16px;container-type:inline-size}
dialog{position:fixed;inset:0;box-sizing:border-box;width:min(1180px,96vw);max-width:96vw;max-height:92dvh;margin:auto;padding:24px;border:0;border-radius:16px;overscroll-behavior:contain;box-shadow:var(--dc-shadow-md)}
dialog::backdrop{background:#0c214970}
@media(min-width:860px){
  dialog{padding:16px 20px;max-height:95dvh}
  dialog .explorer{gap:10px}
  dialog .panel-head>div{display:grid;grid-template-columns:auto 1fr;gap:3px 14px;align-items:baseline}
  dialog .panel-head p{margin:0}
  dialog .panel-head p:last-child{grid-column:1 / -1;font-size:12px}
  dialog .summary-grid>div{display:flex;align-items:center;justify-content:space-between;padding:6px 12px}
  dialog .summary-grid dd{margin:0;font-size:16px}
  dialog .graph :deep(.graph-head){padding:7px 12px}
  dialog .graph :deep(.chart){padding-top:8px}
  dialog .graph :deep(.field-name){padding-block:5px}
  dialog .graph :deep(.node-head){gap:2px;padding-block:6px}
  dialog .graph :deep(.fold){padding-block:6px}
}
header,.filters,.expand,.pinned{display:flex;align-items:center;gap:8px}
header,.filters{justify-content:space-between;flex-wrap:wrap}
h3,h4,p,dl,dd{margin:0}
h3,h4{color:var(--dc-text)}
h3{font-size:16px}h4{font-size:14px}h4 small{font-weight:500;color:var(--dc-text-2);margin-left:5px}
button{font:inherit;border:0;background:transparent;color:var(--dc-primary-strong);padding:0;cursor:pointer}
button:disabled{opacity:.36;cursor:default}
button:focus-visible{outline:2px solid var(--dc-primary);outline-offset:2px}
.panel-head>div{min-width:0;overflow-wrap:anywhere}.panel-head p{margin-top:6px;line-height:1.6}
.expand,.pinned{padding:8px 12px;background:var(--dc-primary-soft);border-radius:8px;font-weight:600}
.expand:hover,.pinned:hover{background:#e2edff}
.summary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px}
.summary-grid>div{background:#f5f9ff;padding:13px;border:1px solid #e1ebf9;border-radius:10px}
dt{font-size:12px}dd{margin-top:6px;font-size:21px;font-weight:700;color:#214b8e;font-variant-numeric:tabular-nums}
.graph,.field-section{border:1px solid var(--dc-border);border-radius:12px;overflow:hidden}
.field-section>header{padding:13px 15px;border-bottom:1px solid var(--dc-border)}
.filters{padding:10px 15px}.filters>div{display:flex;gap:2px}
.filters .choices{gap:6px;flex-wrap:wrap}
.choices select{border:1px solid var(--dc-border);background:white;font-size:12px;border-radius:6px;padding:5px;color:var(--dc-text-2)}
.transform{display:grid;justify-items:center;gap:1px;color:var(--dc-text-2);font-size:12px;white-space:nowrap}
.filters button{font-size:12px;padding:6px 9px;border-radius:6px}
.filters button[aria-pressed=true]{font-weight:650;color:var(--dc-primary-strong);background:var(--dc-primary-soft)}
.filters button[aria-pressed=false]{color:var(--dc-text-2)}
.pinned{max-width:100%;overflow-wrap:anywhere}
.el-input{max-width:210px}
.field-rows{max-height:365px;overflow:auto;overscroll-behavior:contain}
.more-fields{display:block;margin:12px auto}
dialog .field-rows{max-height:55dvh}
article{display:grid;align-items:center;grid-template-columns:minmax(0,1fr) 30px minmax(0,1fr) 60px;gap:10px;border-top:1px solid #e9f0f9;padding:13px 15px}
article button{display:grid;gap:4px;text-align:left;min-width:0;overflow-wrap:anywhere}
article button:hover code{text-decoration:underline}
article code{font-size:12px;font-family:var(--dc-mono)}
article button small{color:var(--dc-text-2);font-size:12px}
.evidence{justify-self:end;color:#775719;background:#fff6e6;padding:4px 7px;border-radius:6px}
.evidence.verified{color:var(--dc-success);background:#edf9f5}
.empty,.notice{line-height:1.65;text-align:center;padding:18px}
.notice{font-size:12px;padding:8px 10px}
@container (max-width:550px){
  .summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .field-section>header .el-input{max-width:none}
  article{grid-template-columns:minmax(0,1fr) 18px minmax(0,1fr);gap:6px}
  .evidence{grid-column:1/-1}
  .filters{padding:9px}.filters button{padding:6px}
}
@media(max-width:600px){dialog{padding:14px}}
.summary-grid .trace-summary{grid-column:span 2;background:#e9faf4;border-color:#c0eade;overflow-wrap:anywhere}
.trace-summary dd{color:#076856}
.summary-grid>div{padding:8px 12px}
.summary-grid dd{font-size:15px;margin:2px 0}
@media(min-width:860px){dialog{width:min(1560px,96vw)}}
.pick-field{margin-left:auto;display:flex;align-items:center;gap:8px;max-width:100%}
.pick-field select{height:36px;max-width:min(236px,56vw);min-width:0;background:white;color:var(--dc-text);border:1px solid var(--dc-border-strong);border-radius:7px;padding:5px 9px;font-size:13px}
.summary-grid>div{background:#f6f9fd;border-color:var(--dc-border);display:flex;align-items:baseline;justify-content:space-between;gap:8px;flex-wrap:wrap}
.summary-grid dt,.choices select,.filters button,article code,article button small{font-size:13px}
.summary-grid dd{font-size:16px;color:var(--dc-text)}
.summary-grid .trace-summary dd{color:#076856}
.field-section>header{background:#f7faff}
@container(max-width:860px){.pick-field{margin-left:0}.panel-head>div{flex-basis:100%}}
</style>
