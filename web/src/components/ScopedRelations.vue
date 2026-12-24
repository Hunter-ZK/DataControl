<template>
  <section class="relation">
    <dialog ref="workspace" :id="workspaceId" aria-label="关系与血缘工作区" @close="expanded=false" />
    <Teleport defer :to="'#'+workspaceId" :disabled="!expanded">
      <div class="explorer">
        <header class="panel-head">
          <div>
            <h3>{{ expanded ? row.bizName : '关系与血缘' }}</h3>
            <p v-if="expanded"><code>{{ row.tableName }}</code></p>
            <p>仅显示已授权的直接关系。点击相邻表或字段可查看详情。</p>
          </div>
          <button class="expand" @click="toggleWorkspace">
            <Minimize2 v-if="expanded" :size="15"/><Maximize2 v-else :size="15"/>
            {{ expanded ? '收起工作区' : '展开关系工作区' }}
          </button>
        </header>
        <dl class="summary-grid">
          <div><dt>上游资产</dt><dd>{{ ready ? upstreamCount : '—' }}</dd></div>
          <div><dt>下游资产</dt><dd>{{ ready ? downstreamCount : '—' }}</dd></div>
          <div><dt>字段映射</dt><dd>{{ mappings.length }}{{ row.fieldLinksTruncated ? '+' : '' }}</dd></div>
          <div><dt>已确认表关系</dt><dd>{{ ready ? confirmed : '—' }}</dd></div>
        </dl>

        <section class="graph">
          <header class="graph-head">
            <h4>表级血缘</h4>
            <el-input v-if="edges.length>4" v-model="tableTerm" :prefix-icon="Search" clearable
              placeholder="筛选已载入的关联表" aria-label="筛选已载入的关联表" />
            <div class="legend"><span>已确认</span><span>推断或待核验</span></div>
          </header>
          <p v-if="status==='loading' && !edges.length" class="empty" role="status">正在读取关联表…</p>
          <p v-else-if="status==='error' && !edges.length" class="empty" role="alert">
            关联表加载失败 <el-button link type="primary" @click="emit('retry')">重试关联表</el-button>
          </p>
          <p v-else-if="!edges.length" class="empty">暂无可见直接关联</p>
          <p v-else-if="!upstream.length && !downstream.length" class="empty">在已载入的关系中没有匹配的表。</p>
          <div v-else class="chart">
            <div class="stage" :style="{ '--step': step+'px', '--node': nodeHeight+'px' }">
              <svg class="connectors" :viewBox="'0 0 1000 '+height" preserveAspectRatio="none" aria-hidden="true">
                <defs>
                  <marker v-for="tone in ['solid','dashed']" :id="markerId+'-'+tone" :key="tone"
                    markerUnits="userSpaceOnUse" markerWidth="12" markerHeight="9" refX="12" refY="4.5" orient="auto">
                    <path d="M0 0 L12 4.5 L0 9 Z" :fill="tone==='solid'?'#447be4':'#8097b4'"/>
                  </marker>
                </defs>
                <path v-for="line in connectors" :key="line.id" class="edge" :class="line.tone" :d="line.d"
                  :marker-end="'url(#'+markerId+'-'+line.tone+')'"/>
              </svg>
              <div v-for="lane in lanes" :key="lane.label" class="lane"
                :class="{ linked:lane.center ? upstream.length>0 : lane.index===2 && downstream.length>0 }">
                <header>
                  <span>{{ lane.label }}</span>
                  <div v-if="lane.pages>1" class="pager">
                    <button :aria-label="lane.label+'上一页'" :disabled="!lane.page" @click="turn(lane,-1)"><ChevronLeft :size="14"/></button>
                    <span>{{ lane.page+1 }}/{{ lane.pages }}</span>
                    <button :aria-label="lane.label+'下一页'" :disabled="lane.page+1>=lane.pages" @click="turn(lane,1)"><ChevronRight :size="14"/></button>
                  </div>
                </header>
                <div class="nodes">
                  <div v-if="lane.center" class="node center" :title="row.bizName+' · '+row.tableName">
                    <span><Database :size="13"/> {{ row.layerCode || '当前表' }}</span>
                    <b>{{ row.bizName }}</b><code>{{ row.tableName }}</code>
                  </div>
                  <template v-else>
                    <button v-for="(link,index) in lane.items" :key="link.id+'-'+index" class="node"
                      :class="{ maybe:link.proof!=='已确认' }" :title="link.name+' · '+link.table"
                      @click="open(link.id)">
                      <span>{{ link.proof }}<ArrowUpRight :size="13"/></span>
                      <b>{{ link.name }}</b><code>{{ link.table }}</code>
                    </button>
                    <span v-if="!lane.items.length" class="no-links">暂无已授权记录</span>
                  </template>
                </div>
              </div>
            </div>
          </div>
          <div v-if="edges.length && (more || status==='loading-more' || status==='error')" class="notice" role="status">
            {{ status==='error' ? '后续关系加载失败。' : '' }}表关系统计仅涵盖已载入的 {{ edges.length }} 条记录。
            <el-button link type="primary" :disabled="status==='loading-more'" @click="emit('more')">
              {{ status==='loading-more' ? '正在加载…' : status==='error' ? '重试加载更多' : '加载更多表关系' }}
            </el-button>
          </div>
        </section>

        <section ref="fieldSection" class="field-section">
          <header>
            <h4>字段级血缘 <small aria-live="polite">{{ fields.length }} / {{ mappings.length }}</small></h4>
            <el-input v-model="term" :prefix-icon="Search" clearable placeholder="筛选字段关系" aria-label="筛选字段关系" />
          </header>
          <div class="filters">
            <div role="group" aria-label="字段映射方向">
              <button v-for="d in directions" :key="d" :aria-pressed="direction===d" @click="direction=d">{{ d }}</button>
            </div>
            <button v-if="pin" class="pinned" aria-label="取消字段定位" @click="clearPin">
              {{ selectedColumn?.columnName || '指定字段' }} <X :size="13"/>
            </button>
          </div>
          <p v-if="row.fieldLinksTruncated" class="notice">只显示前 200 条直接映射，筛选范围限于本次载入的记录。</p>
          <div class="field-rows">
            <article v-for="(link,i) in fields" :key="i">
              <button @click="go(link.source)"><small>{{ link.source.table }}</small><code>{{ link.source.column }}</code></button>
              <ArrowRight :size="16" aria-hidden="true"/>
              <button @click="go(link.target)"><small>{{ link.target.table }}</small><code>{{ link.target.column }}</code></button>
              <small class="evidence" :class="{ verified:link.evidence==='CONFIRMED' }">
                {{ link.evidence==='CONFIRMED'?'已确认':link.evidence==='INFERRED'?'推断':'待核验' }}
              </small>
            </article>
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
import { ArrowRight, ArrowUpRight, ChevronLeft, ChevronRight, Database, Maximize2, Minimize2, Search, X } from 'lucide-vue-next'
import type { ScopedDatasetDetail, ScopedFieldEnd } from '@/api/client'

type Neighbour = { id:string; name:string; table:string; direction:string; proof:string }
const props=defineProps<{row:ScopedDatasetDetail; edges:Neighbour[]; status:string; focusField?:string; more?:boolean}>()
const emit=defineEmits<{open:[id:string,field?:string];retry:[];more:[];clearFocus:[]}>()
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
const tableTerm=ref('')
const upstreamRows=computed(()=>props.edges.filter(e=>e.direction.startsWith('上游')))
const downstreamRows=computed(()=>props.edges.filter(e=>e.direction.startsWith('下游')))
const upstreamCount=computed(()=>new Set(upstreamRows.value.map(e=>e.id)).size)
const downstreamCount=computed(()=>new Set(downstreamRows.value.map(e=>e.id)).size)
function matchesTable(link:Neighbour){
  return (link.name+' '+link.table).toLowerCase().includes(tableTerm.value.trim().toLowerCase())
}
const upstream=computed(()=>upstreamRows.value.filter(matchesTable))
const downstream=computed(()=>downstreamRows.value.filter(matchesTable))
const confirmed=computed(()=>props.edges.filter(e=>e.proof==='已确认').length)
const pages=ref([0,0,0])
watch(tableTerm,()=>{ pages.value=[0,0,0] })
const perLane=computed(()=>expanded.value?8:4)
const lanes=computed(()=>[upstream.value,[],downstream.value].map((data,index)=>{
  const count=Math.ceil(data.length/perLane.value)
  const page=Math.max(0,Math.min(pages.value[index],count-1))
  return { index, center:index===1, label:['上游来源','当前数据集','下游使用'][index], pages:count, page,
    items:data.slice(page*perLane.value,(page+1)*perLane.value) }
}))
function turn(lane:{index:number;page:number},change:number){pages.value[lane.index]=lane.page+change}
watch(perLane,(size,old)=>{ pages.value=pages.value.map(page=>Math.floor(page*old/size)) })

// Each SVG column ends at the adjacent card. The CSS grid spans 28%, 8%, 28%, 8%, 28%.
const nodeHeight=76, step=90
const height=computed(()=>nodeHeight+(Math.max(1,...lanes.value.map(l=>l.items.length))-1)*step)
const markerId='lineage-'+useId()
const connectors=computed(()=>lanes.value.flatMap(lane=>lane.items.map((link,i)=>{
  const center=height.value/2
  const y=center+(i-(lane.items.length-1)/2)*step
  const d=lane.index===0 ? 'M280 '+y+' C320 '+y+' 320 '+center+' 360 '+center
    : 'M640 '+center+' C680 '+center+' 680 '+y+' 720 '+y
  return {id:lane.index+'-'+i,d,tone:link.proof==='已确认'?'solid':'dashed'}
})))

const mappings=computed(()=>props.row.fieldLinks||[])
const term=ref('')
const pin=ref('')
const fieldSection=ref<HTMLElement>()
const directions=['全部','上游来源','下游使用'] as const
const direction=ref<typeof directions[number]>('全部')
const selectedColumn=computed(()=>props.row.columns.find(c=>c.assetId===pin.value))
function clearPin(){pin.value='';emit('clearFocus')}
watch(()=>props.focusField, id=>{
  pin.value=id || ''
  if(!id)return
  term.value=''
  direction.value='全部'
  void nextTick(()=>fieldSection.value?.scrollIntoView({block:'nearest'}))
},{immediate:true})
const fields=computed(()=>{
  const search=term.value.trim().toLowerCase()
  return mappings.value.filter(link=>{
    const ends=[link.source,link.target]
    if(pin.value && !ends.some(e=>e.datasetId===props.row.assetId && e.id===pin.value))return false
    if(direction.value==='上游来源' && link.target.datasetId!==props.row.assetId)return false
    if(direction.value==='下游使用' && link.source.datasetId!==props.row.assetId)return false
    return ends.some(e=>(e.table+'.'+e.column).toLowerCase().includes(search))
  })
})
</script>

<style scoped>
.relation,.explorer{min-width:0;color:var(--dc-text-2);font-size:13px}
.explorer{display:grid;grid-template-columns:minmax(0,1fr);gap:16px;container-type:inline-size}
dialog{position:fixed;inset:0;box-sizing:border-box;width:min(1180px,96vw);max-width:96vw;max-height:92dvh;margin:auto;padding:24px;border:0;border-radius:16px;overscroll-behavior:contain;box-shadow:var(--dc-shadow-md)}
dialog::backdrop{background:#0c214970}
header,.filters,.legend,.pager,.node span,.expand,.pinned{display:flex;align-items:center;gap:8px}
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
.graph-head,.field-section>header{padding:13px 15px;border-bottom:1px solid var(--dc-border)}
.legend{font-size:11px;gap:14px}.legend span{display:flex;align-items:center;gap:6px}
.legend span::before{content:'';width:20px;border-top:2px solid #447be4}
.legend span+span::before{border-top:2px dashed #8097b4}
.chart{padding:8px 14px 18px;background:radial-gradient(#d9e4f7 1px,transparent 1px) 0 0/15px 15px,#f7faff}
.stage{position:relative;display:grid;grid-template-columns:28% 28% 28%;justify-content:space-between}
.connectors{position:absolute;top:38px;width:100%;height:calc(100% - 38px);pointer-events:none}
.edge{fill:none;stroke:#447be4;stroke-width:1.6;vector-effect:non-scaling-stroke}
.edge.dashed{stroke:#8097b4;stroke-dasharray:4 3}
.lane{display:grid;grid-template-rows:38px auto;min-width:0}
.lane header{height:38px;justify-content:center;gap:3px;flex-wrap:nowrap;font-weight:600;font-size:12px}
.pager{font-size:11px;gap:1px}.pager button{display:grid;place-items:center;width:18px;height:22px}
.nodes{display:grid;grid-template-columns:minmax(0,1fr);gap:calc(var(--step) - var(--node));align-content:center}
.node{display:grid;gap:4px;align-content:center;padding:9px 11px;box-sizing:border-box;height:var(--node);background:white;text-align:left;border:1px solid #b8cef3;border-radius:10px;box-shadow:var(--dc-shadow-sm);color:var(--dc-text)}
.node span{font-size:11px;color:#3760a3;justify-content:space-between}
.node b,.node code{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.node code{font-size:11px;color:var(--dc-text-2)}
.node.maybe{border-style:dashed;border-color:#91a9c5}
button.node:hover{border-color:var(--dc-primary);background:#f5faff}
.center{background:linear-gradient(115deg,#2563eb,#4c8aff);color:white;border-color:#2563eb}
.center span,.center code{color:white}.center span{justify-content:flex-start}.no-links{text-align:center;font-size:12px}
.filters{padding:10px 15px}.filters>div{display:flex;gap:2px}
.filters button{font-size:12px;padding:6px 9px;border-radius:6px}
.filters button[aria-pressed=true]{font-weight:650;color:var(--dc-primary-strong);background:var(--dc-primary-soft)}
.filters button[aria-pressed=false]{color:var(--dc-text-2)}
.pinned{max-width:100%;overflow-wrap:anywhere}
.el-input{max-width:210px}
.field-rows{max-height:365px;overflow:auto;overscroll-behavior:contain}
dialog .field-rows{max-height:55dvh}
article{display:grid;align-items:center;grid-template-columns:minmax(0,1fr) 18px minmax(0,1fr) 60px;gap:10px;border-top:1px solid #e9f0f9;padding:13px 15px}
article button{display:grid;gap:4px;text-align:left;min-width:0;overflow-wrap:anywhere}
article button:hover code{text-decoration:underline}
article code{font-size:12px;font-family:var(--dc-mono)}
article button small{color:var(--dc-text-2);font-size:11px}
.evidence{justify-self:end;color:#775719;background:#fff6e6;padding:4px 7px;border-radius:6px}
.evidence.verified{color:var(--dc-success);background:#edf9f5}
.empty,.notice{line-height:1.65;text-align:center;padding:18px}
.notice{font-size:12px;padding:8px 10px}
@container (max-width:550px){
  .summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .stage{grid-template-columns:minmax(0,1fr)}.connectors{display:none}
  .lane.linked::before{content:'↓';text-align:center;font-size:19px;color:var(--dc-primary);padding-top:12px}
  .lane{grid-template-rows:auto}.lane header{height:32px}
  .field-section>header .el-input{max-width:none}
  article{grid-template-columns:minmax(0,1fr) 18px minmax(0,1fr);gap:6px}
  .evidence{grid-column:1/-1}
  .filters{padding:9px}.filters button{padding:6px}
}
@media(max-width:600px){dialog{padding:14px}}
</style>
