<template>
  <section class="attention" aria-label="需要关注">
    <div class="head">
      <h3>需要关注</h3>
      <button v-if="pending.length || resolved.length" class="group" :aria-pressed="!showResults" @click="switchGroup(false)">
        待处理 {{pending.length}}{{hasPending?'+':''}}
      </button>
      <button v-if="resolved.length" class="group" :aria-pressed="showResults" @click="switchGroup(true)">纠错结果 {{resolvedTotal}}</button>
      <button class="reload" title="刷新提醒" aria-label="刷新提醒" :disabled="busy" @click="load"><RefreshCw :size="15"/></button>
    </div>
    <div class="feed" :class="{expanded}">
      <p v-if="busy" role="status">正在核对近期动态…</p>
      <button v-for="entry in expanded ? items : items.slice(0,3)" :key="entry.key" class="entry" @click="emit('navigate',entry.page,entry.context)">
        <span :class="entry.tone">{{entry.tag}}</span>
        <span><b>{{entry.title}}</b><small>{{entry.hint}}<template v-if="entry.tone==='green'"> · {{new Date(entry.updatedAt).toLocaleDateString('zh-CN')}}</template></small></span>
        <ChevronRight :size="16"/>
      </button>
      <p v-if="error || state==='error'" class="warn" role="alert">部分提醒暂时无法核验，请稍后刷新。</p>
      <p v-else-if="!busy && !items.length" class="caught"><CheckCircle2 :size="19"/>近期暂无待处理事项</p>
    </div>
    <footer>
      <small>{{showResults?'已解决的报表纠错':access.work?'待办任务与报表纠错':'待处理报表纠错'}}</small>
      <button v-if="expanded && (showResults ? nextResolved!==null : hasPending)" @click="more()" :disabled="busy">加载更多</button>
      <button v-if="items.length>3" @click="expanded=!expanded">{{expanded?'收起':'展开'}}</button>
    </footer>
  </section>
</template>
<script setup lang="ts">
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {CheckCircle2, ChevronRight, RefreshCw} from 'lucide-vue-next'
import {reportApi} from '@/api/scopedReports'
import {workApi} from '@/api/scopedWork'
import {attentionItems, outcomes, type AttentionItem} from '@/api/portalActivity'
import {useCapabilities} from '@/api/portalCapabilities'
import type {NavigationRequest, Section} from '@/api/portalNavigation'

const emit=defineEmits<{navigate:[page:Section, request?:NavigationRequest]}>()
const {access,state}=useCapabilities()
const pending=ref<AttentionItem[]>([]), resolved=ref<AttentionItem[]>([])
const busy=ref(true),error=ref(false),expanded=ref(false),showResults=ref(false)
const nextPending=ref<number|null>(null),nextWork=ref<number|null>(null),nextResolved=ref<number|null>(null)
const resolvedTotal=ref(0)
const hasPending=computed(()=>nextPending.value!==null || nextWork.value!==null)
const items=computed(()=>showResults.value ? resolved.value : pending.value.filter(item=>item.page!=='work'||access.value.work))
let epoch=0
function switchGroup(result:boolean){
  showResults.value=result
  expanded.value=false
}
function merge(rows:AttentionItem[], page:AttentionItem[]){
  return [...new Map([...rows,...page].map(row=>[row.key,row])).values()].sort((a,b)=>Date.parse(b.updatedAt)-Date.parse(a.updatedAt))
}
async function more(initial=false){
  const id=++epoch
  const pendingPage=initial || !showResults.value ? nextPending.value : null
  const resultPage=initial || showResults.value ? nextResolved.value : null
  const workPage=(initial || !showResults.value) && access.value.work ? nextWork.value : null
  busy.value=true
  const [issues,outcome,jobs]=await Promise.allSettled([
    pendingPage===null?null:reportApi.reminders('OPEN',pendingPage),
    resultPage===null?null:reportApi.reminders('RESOLVED',resultPage),
    workPage===null?null:workApi.reminders(workPage),
  ])
  if(id!==epoch)return
  error.value=[issues,outcome,jobs].some(row=>row.status==='rejected')
  if(issues.status==='fulfilled' && issues.value){
    pending.value=merge(pending.value,attentionItems([],issues.value.data))
    nextPending.value=issues.value.nextOffset
  }else if(issues.status==='rejected'){
    pending.value=pending.value.filter(row=>row.page==='work')
    nextPending.value=null
  }
  if(jobs.status==='fulfilled' && jobs.value && workPage!==null){
    pending.value=merge(pending.value,attentionItems(jobs.value.slice(0,20),[]))
    nextWork.value=jobs.value.length>20 ? workPage+20 : null
  }else if(jobs.status==='rejected'){
    pending.value=pending.value.filter(row=>row.page!=='work')
    nextWork.value=null
  }
  if(outcome.status==='fulfilled' && outcome.value){
    resolved.value=merge(resolved.value,outcomes(outcome.value.data))
    nextResolved.value=outcome.value.nextOffset
    resolvedTotal.value=outcome.value.total
  }else if(outcome.status==='rejected'){
    resolved.value=[]
    nextResolved.value=null
    resolvedTotal.value=0
  }
  if(!resolved.value.length)showResults.value=false
  else if(!pending.value.length && initial)showResults.value=true
  busy.value=false
}
function load(){
  ++epoch
  pending.value=[]
  resolved.value=[]
  resolvedTotal.value=0
  error.value=false
  busy.value=true
  nextPending.value=nextResolved.value=0
  nextWork.value=access.value.work?0:null
  if(state.value!=='checking')void more(true)
}
// Each successful verification replaces the capability object, including on focus.
watch([access,state],load,{immediate:true})
onBeforeUnmount(()=>{++epoch})
</script>
<style scoped>
.attention{min-width:0;padding:18px 22px;color:var(--dc-text)}
.head,.entry,footer,.caught{display:flex;align-items:center;gap:10px}
.head{flex-wrap:wrap;padding-bottom:12px;border-bottom:1px solid var(--dc-border)}
h3{font-size:17px;margin:0 auto 0 0}
button{appearance:none;border:0;background:none;cursor:pointer;font-size:13px;color:var(--dc-primary);padding:0}
.reload{color:var(--dc-text-2);display:grid;padding:4px}
.reload:hover,.entry:hover{background:var(--dc-surface-soft);color:var(--dc-primary)}
.feed{min-width:0}
.expanded{max-height:320px;overflow:auto}
.entry{width:100%;padding:11px 0;gap:12px;text-align:left;color:inherit;min-height:64px}
.entry+.entry{border-top:1px solid #edf1f7}
.entry>span:first-child,.head small{font-size:12px;font-weight:600;padding:3px 7px;border-radius:6px;flex:none}
.entry span:nth-child(2){display:grid;min-width:0;flex:1;gap:2px}
.entry b{font-size:14px}
.entry b,.entry small{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.entry svg,small{color:var(--dc-text-2);font-size:13px}
.amber{background:#fff4de;color:#994e08}
.green{background:#e1f7ef;color:#06634e}
.group{font-size:12px;line-height:1.5;padding:4px 6px;border-radius:7px;color:var(--dc-text-2)}
.blue,.group[aria-pressed=true]{background:var(--dc-primary-soft);color:var(--dc-primary)}
p{font-size:14px;margin:0;padding:13px 0}
.warn{color:#944b12}
.caught svg{color:var(--dc-success)}
footer{justify-content:space-between;padding-top:5px}
footer small{font-size:12px}
@media(max-width:560px){.attention{padding:15px}}
</style>
