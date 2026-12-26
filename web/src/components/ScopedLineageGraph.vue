<template>
  <header class="graph-head">
    <h4>表与字段血缘</h4>
    <el-input v-if="edges.length>4" v-model="tableTerm" :prefix-icon="Search" clearable
      placeholder="筛选已载入的关联表" aria-label="筛选已载入的关联表" />
    <button v-if="links.length && nodes.size && !pin" class="reveal" :aria-pressed="reveal" @click="reveal=!reveal">
      <GitFork :size="14" />{{ reveal ? '收起映射字段' : '展开映射字段' }}
    </button>
    <button v-if="pin" class="reveal" aria-label="退出字段追踪" @click="emit('trace',pin)">
      <span>追踪 {{ selectedName }} · {{ links.length }} 条映射</span><X :size="14"/>
    </button>
  </header>
  <div class="chart">
    <div class="legend">
      <span><KeyRound :size="12" />主键</span>
      <span v-if="!pin" class="sample">表关系</span><span class="sample mapped">字段映射</span>
      <span class="sample unknown">推断或待核验</span>
      <span class="mobile-hint">追踪时上下游字段同步高亮</span>
    </div>
    <p v-if="tableTerm && lanes.every(lane=>lane.center || !lane.items.length)" role="status">在已载入的关系中没有匹配的表。</p>
    <div ref="stage" class="stage">
      <svg class="connectors" aria-hidden="true">
        <defs>
          <marker v-for="(color,tone) in colors" :id="markerId+tone" :key="tone"
            markerUnits="userSpaceOnUse" markerWidth="7" markerHeight="7" refX="7" refY="3.5" orient="auto">
            <path d="M0 0 L7 3.5 L0 7 Z" :fill="color"/>
          </marker>
        </defs>
        <path v-for="(line,i) in lines" :key="i" :d="line.d" :stroke="colors[line.color]"
          :class="[line.field?'field-edge':'edge',line.confirmed?'solid':'dashed',{traced:pin && line.field}]"
          :marker-end="'url(#'+markerId+line.color+')'"/>
      </svg>
      <div v-for="lane in lanes" :key="lane.label" class="lane"
        :class="{ linked:lane.center ? lanes[0].items.length>0 : lane.index===2 && lane.items.length>0 }">
        <header class="lane-head">
          <span>{{ lane.label }}</span>
          <div v-if="lane.pages>1" class="pager">
            <button :aria-label="lane.label+'上一页'" :disabled="!lane.page" @click="turn(lane,-1)"><ChevronLeft :size="14"/></button>
            <span>{{ lane.page+1 }}/{{ lane.pages }}</span>
            <button :aria-label="lane.label+'下一页'" :disabled="lane.page+1>=lane.pages" @click="turn(lane,1)"><ChevronRight :size="14"/></button>
          </div>
        </header>
        <div class="nodes">
          <section v-for="card in lane.items" :key="card.id" class="node"
            :class="{center:lane.center,maybe:!lane.center && !card.confirmed}" :data-asset="card.id" :data-lane="lane.index">
            <component :is="lane.center?'div':'button'" class="node-head" :title="card.name+' · '+card.table"
              @click="!lane.center && emit('open',card.id)">
              <span class="meta">
                <Database v-if="lane.center" :size="13"/>
                <span>{{ card.label }}</span>
                <span v-if="card.columns" class="count">{{ card.columns.length }} 字段</span>
                <ArrowUpRight v-if="!lane.center" :size="13"/>
              </span>
              <b>{{ card.name }}</b><code>{{ card.table }}</code>
            </component>
            <div v-if="card.visible.length" class="columns" @scroll.passive="scheduleDraw">
              <div v-for="col in card.visible" :key="col.assetId" class="field" :data-column="col.assetId"
                :class="{selected:lane.center && pin===col.assetId,'has-link':card.counts.has(col.assetId),hit:!!pin && card.counts.has(col.assetId)}">
                <button class="field-name" :title="describe(col)"
                  :aria-label="(lane.center?'追踪字段 ':'查看字段 ')+card.table+'.'+col.columnName+(col.isPrimaryKey?' 主键':'')"
                  :aria-pressed="lane.center?pin===col.assetId:undefined"
                  @click="lane.center?emit('trace',col.assetId):emit('open',card.id,col.assetId)">
                  <KeyRound v-if="col.isPrimaryKey" class="pk" :size="13" aria-label="主键"/>
                  <span class="identity">
                    <code>{{ col.columnName }}</code>
                    <small v-if="col.cnName || col.dataType">{{ col.cnName || col.dataType }}</small>
                  </span>
                  <span v-if="card.counts.get(col.assetId)" class="matches" :title="card.counts.get(col.assetId)+' 条字段映射'">{{ card.counts.get(col.assetId) }}</span>
                </button>
                <button v-if="lane.center" class="inspect" :aria-label="'查看字段详情 '+col.columnName"
                  title="查看字段详情" @click="emit('open',card.id,col.assetId)"><ArrowUpRight :size="14"/></button>
              </div>
            </div>
            <div v-else-if="card.columns" class="missing">{{ card.columns.length ? '未登记主键' : '暂无可见字段' }}</div>
            <button v-if="card.canFold" class="fold" :aria-expanded="card.unfolded"
              :aria-label="(card.unfolded?'收起':'展开')+card.table+'的其他字段'" @click="toggle(card.key)">
              <component :is="card.unfolded?ChevronUp:ChevronDown" :size="14"/>
              {{ card.unfolded ? '收起其他字段' : (card.visible.length?'展开其余 ':'展开全部 ')+card.hidden+' 个字段' }}
            </button>
          </section>
          <span v-if="!lane.items.length" class="no-links">{{ tableTerm ? '无匹配表' : pin ? '暂无匹配字段映射' : '暂无已授权记录' }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, useId, watch } from 'vue'
import { ArrowUpRight, ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Database, GitFork, KeyRound, Search, X } from 'lucide-vue-next'
import type { ScopedDatasetDetail, ScopedFieldLink, ScopedLineageNode } from '@/api/client'

export type ScopedNeighbour = {id:string; name:string; table:string; direction:string; proof:string; fieldOnly?:boolean}
type Column=ScopedLineageNode['columns'][number]
const props=defineProps<{
  row:ScopedDatasetDetail; edges:ScopedNeighbour[]; nodes:Map<string,ScopedLineageNode>
  links:ScopedFieldLink[]; pin:string; expanded:boolean
}>()
const emit=defineEmits<{open:[id:string,field?:string];trace:[field:string]}>()

const tableTerm=ref('')
const reveal=ref(false)
const unfolded=ref(new Set<string>())
const perLane=computed(()=>props.expanded?8:4)
const pages=ref([0,0,0])
function toggle(key:string){
  if(unfolded.value.has(key))unfolded.value.delete(key)
  else unfolded.value.add(key)
}
function describe(col:Column){
  return [col.columnName,col.cnName,col.dataType,col.isPrimaryKey?'主键':''].filter(Boolean).join(' · ')
}
function turn(lane:{index:number;page:number},change:number){pages.value[lane.index]=lane.page+change}
watch(perLane,(size,old)=>{ pages.value=pages.value.map(page=>Math.floor(page*old/size)) })
watch(tableTerm,()=>{pages.value=[0,0,0]})
watch(()=>props.pin,pin=>{
  pages.value=[0,0,0]
  if(pin)tableTerm.value=''
})

const centerColumns=computed(()=>props.nodes.get(props.row.assetId)?.columns??props.row.columns)
const selectedName=computed(()=>centerColumns.value.find(c=>c.assetId===props.pin)?.columnName??'所选字段')
// Keep each side independent when an asset occurs both upstream and downstream.
const countsByLane=computed(()=>{
  const counts=[0,1,2].map(()=>new Map<string,Map<string,number>>())
  for(const {source,target} of props.links){
    for(const end of [source,target]){
      const index=end.datasetId===props.row.assetId?1:end===source?0:2
      const count=counts[index].get(end.datasetId)??new Map<string,number>()
      count.set(end.id,(count.get(end.id)??0)+1)
      counts[index].set(end.datasetId,count)
    }
  }
  return counts
})
const lanes=computed(()=>{
  const term=tableTerm.value.trim().toLowerCase()
  const peers=props.edges.filter(e=>(e.name+' '+e.table).toLowerCase().includes(term))
  const current:ScopedNeighbour={id:props.row.assetId,name:props.row.bizName,table:props.row.tableName,
    direction:'',proof:props.row.layerCode||'当前表'}
  return [peers.filter(e=>e.direction.startsWith('上游')),[current],peers.filter(e=>e.direction.startsWith('下游'))]
    .map((entries,index)=>{
      const center=index===1
      const byAsset=countsByLane.value[index]
      const unique=Array.from(new Map(entries.map(e=>[e.id,e])).values())
      const data=props.pin && !center ? unique.filter(e=>byAsset.has(e.id)) : unique
      const count=Math.ceil(data.length/perLane.value)
      const page=Math.max(0,Math.min(pages.value[index],count-1))
      const items=data.slice(page*perLane.value,(page+1)*perLane.value).map(link=>{
        const key=index+'-'+link.id
        const counts=byAsset.get(link.id)??new Map<string,number>()
        const columns=center?centerColumns.value:props.nodes.get(link.id)?.columns
        const ordered=[...(columns??[])].sort((a,b)=>Number(!!b.isPrimaryKey)-Number(!!a.isPrimaryKey)||a.ordinalNo-b.ordinalNo)
        const folded=ordered.filter(c=>c.isPrimaryKey||((reveal.value||props.pin)&&counts.has(c.assetId)))
        const hidden=ordered.length-folded.length
        return {...link,key,counts,columns,hidden,canFold:!center && hidden>0,unfolded:unfolded.value.has(key),
          label:link.fieldOnly?'仅字段关联':link.proof,confirmed:!link.fieldOnly && link.proof==='已确认',
          visible:center||unfolded.value.has(key)?ordered:folded}
      })
      return {index,center,label:['上游来源','当前数据集','下游使用'][index],pages:count,page,items}
    })
})

// Anchors are the actual visible rows. Never route a hidden field to a nearby key
// or derive field relationships from matching physical names.
const stage=ref<HTMLElement>()
const markerId='lineage-'+useId()
const colors={table:'#477edf',pending:'#8499b7',field:'#008579'}
type Line={d:string;field:boolean;confirmed:boolean;color:keyof typeof colors}
const lines=shallowRef<Line[]>([])
type Anchor={left:number;right:number;y:number}
function draw(){
  const root=stage.value
  if(!root?.offsetWidth)return
  const rect=root.getBoundingClientRect()
  const visible=[0,1,2].map(()=>new Map<string,{head:Anchor;fields:Map<string,Anchor>}>())
  for(const node of root.querySelectorAll<HTMLElement>('.node')){
    const box=node.getBoundingClientRect()
    const anchor=(r:DOMRect)=>({left:box.left-rect.left,right:box.right-rect.left,y:r.top+r.height/2-rect.top})
    const head=anchor(node.querySelector('.node-head')!.getBoundingClientRect())
    const fields=new Map<string,Anchor>()
    const list=node.querySelector('.columns')
    if(list){
      const viewport=list.getBoundingClientRect()
      for(const field of list.querySelectorAll<HTMLElement>('.field.has-link')){
        const r=field.getBoundingClientRect()
        const mid=r.top+r.height/2
        if(mid>=viewport.top && mid<=viewport.bottom)fields.set(field.dataset.column!,anchor(r))
      }
    }
    visible[Number(node.dataset.lane)].set(node.dataset.asset!,{head,fields})
  }
  const next:Line[]=[]
  function connect(from:Anchor|undefined,to:Anchor|undefined,confirmed:boolean,field:boolean){
    if(!from || !to || to.left<=from.right)return
    const x=(from.right+to.left)/2
    const d=['M',from.right,from.y,'C',x,from.y,x,to.y,to.left,to.y].join(' ')
    next.push({d,field,confirmed,color:field?'field':confirmed?'table':'pending'})
  }
  const current=visible[1].get(props.row.assetId)
  for(const side of [0,2]){
    for(const card of lanes.value[side].items){
      if(props.pin || card.fieldOnly)continue
      const peer=visible[side].get(card.id)
      if(side===0)connect(peer?.head,current?.head,card.confirmed,false)
      else connect(current?.head,peer?.head,card.confirmed,false)
    }
  }
  for(const {source,target,evidence} of props.links){
    const from=source.datasetId===props.row.assetId?current:visible[0].get(source.datasetId)
    const to=target.datasetId===props.row.assetId?current:visible[2].get(target.datasetId)
    connect(from?.fields.get(source.id),to?.fields.get(target.id),evidence==='CONFIRMED',true)
  }
  lines.value=next
}
let frame=0
function scheduleDraw(){
  if(!frame)frame=requestAnimationFrame(()=>{frame=0;draw()})
}
function revealSelected(){
  for(const field of stage.value?.querySelectorAll<HTMLElement>('.columns .hit,.columns .selected')??[]){
    const list=field.parentElement!
    if(list.querySelector('.hit,.selected')!==field)continue
    const box=field.getBoundingClientRect()
    const viewport=list.getBoundingClientRect()
    if(box.top<viewport.top||box.bottom>viewport.bottom)list.scrollTop+=box.top-viewport.top
  }
}
watch(lanes,()=>{
  if(props.pin)revealSelected()
  scheduleDraw()
},{flush:'post'})
let resize:ResizeObserver
onMounted(()=>{
  resize=new ResizeObserver(()=>{
    if(props.pin)revealSelected()
    scheduleDraw()
  })
  resize.observe(stage.value!)
})
onBeforeUnmount(()=>{resize?.disconnect();cancelAnimationFrame(frame)})
</script>

<style scoped>
button{font:inherit;border:0;background:transparent;color:var(--dc-primary-strong);padding:0;cursor:pointer}
button:disabled{opacity:.36;cursor:default}
button:focus-visible{outline:2px solid var(--dc-primary);outline-offset:-2px}
button:focus-visible svg{color:var(--dc-primary)}
h4,p{margin:0}
h4{font-size:14px;color:var(--dc-text)}
p{padding:12px 0;text-align:center}
.graph-head,.legend,.lane-head,.pager,.legend span,.meta,.reveal,.field,.field-name,.fold{display:flex;align-items:center;gap:6px}
.graph-head{justify-content:space-between;flex-wrap:wrap;gap:8px;padding:12px 15px;border-bottom:1px solid var(--dc-border)}
.el-input{max-width:210px}
.reveal{max-width:100%;font-size:12px;border:1px solid #c2d7fc;border-radius:7px;padding:6px 10px;background:#f5f9ff}
.reveal:hover,.reveal[aria-pressed=true]{background:#dfeaff}
.reveal span{overflow-wrap:anywhere}
.reveal svg,.meta svg,.pk{flex-shrink:0}
.chart{padding:12px 14px 18px;background:radial-gradient(#d9e4f7 1px,transparent 1px) 0 0/15px 15px,#f7faff}
.legend{font-size:12px;flex-wrap:wrap;gap:6px 16px;justify-content:center;padding:2px 0 6px}
.legend .mobile-hint{display:none}
.sample::before{content:'';width:18px;border-top:2px solid #477edf}
.mapped::before{border-color:#008579}
.unknown::before{border-top:2px dashed #8499b7}
.stage{position:relative;display:grid;grid-template-columns:29% 31% 29%;justify-content:space-between}
.connectors{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.edge,.field-edge{fill:none;stroke-width:1.55}
.dashed{stroke-dasharray:4 3}
.field-edge.traced{stroke-width:2.25}
.lane{display:grid;grid-template-rows:36px auto;min-width:0}
.lane-head{justify-content:center;gap:5px;font-weight:600;font-size:12px}
.pager{font-size:12px;gap:1px}.pager button{display:grid;place-items:center;width:19px;height:25px}
.nodes{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;align-content:center}
.node{background:white;border:1px solid #b7cdef;border-radius:10px;overflow:hidden;box-shadow:var(--dc-shadow-sm);color:var(--dc-text)}
.node.maybe{border-style:dashed;border-color:#91a9c5}
.node.center{border-color:#3673d4;box-shadow:0 4px 14px #24579820}
.node-head{display:grid;gap:4px;padding:9px 10px;box-sizing:border-box;width:100%;color:inherit;text-align:left;background:#f0f6ff}
.node-head b,.node-head code,.meta span,.identity code,.identity small{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.node-head code{display:block;font-family:var(--dc-mono);font-size:12px;color:var(--dc-text-2)}
.meta{font-size:12px;color:#3760a3}
.meta .count{margin-left:auto}
button.node-head:hover{background:#e0eeff}
.center .node-head{background:linear-gradient(115deg,#215add,#397de8);color:white}
.center .meta,.center .node-head code{color:white}
.columns{max-height:clamp(390px,55vh,640px);overflow-y:auto;scrollbar-width:thin;scrollbar-color:#b8cae4 transparent}
.field{gap:0;border-top:1px solid #edf1f8}
.field:hover,.field:focus-within{background:#f2f7ff}
.field-name{padding:6px 9px;min-width:0;flex:1;text-align:left;color:inherit}
.identity{display:flex;gap:7px;min-width:0;align-items:baseline}
.identity code{font:500 13px var(--dc-mono);flex-shrink:0;max-width:100%}
.identity small{color:var(--dc-text-2);font-size:12px}
.matches{margin-left:auto;color:#00786c;background:#e3f7f3;padding:1px 4px;border-radius:4px;font-size:12px;font-weight:600}
.hit,.selected{color:#075e5b;background:#def6f2;box-shadow:inset 3px 0 #008579}
.hit .matches,.selected .matches{background:#fff}
.pk,.legend svg{color:#9b6609}
.inspect{display:grid;place-items:center;width:24px;align-self:stretch;flex-shrink:0}
.inspect:hover{background:#dfeaff}
.fold{border-top:1px solid #e3ebf8;width:100%;padding:9px 5px;justify-content:center;font-size:12px}
.fold:hover{background:var(--dc-primary-soft)}
.missing,.no-links{text-align:center;font-size:12px;color:var(--dc-text-2);padding:12px 4px}
@container (max-width:550px){
  .stage{grid-template-columns:minmax(0,1fr)}
  .connectors{display:none}
  .lane.linked::before{content:'↓';text-align:center;font-size:19px;color:var(--dc-primary);padding-top:12px}
  .lane{grid-template-rows:auto}.lane-head{height:32px}
  .legend{justify-content:flex-start}
  .legend .sample{display:none}
  .legend .mobile-hint{display:inline}
  .identity{flex-wrap:wrap;gap:4px 10px}
}
</style>
