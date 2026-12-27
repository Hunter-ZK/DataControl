<template>
  <section class="attention" aria-label="需要关注">
    <div class="head">
      <h3>需要关注</h3>
      <small v-if="items.length">{{items.length}} 项</small>
      <button class="reload" title="刷新提醒" aria-label="刷新提醒" :disabled="busy" @click="load"><RefreshCw :size="15"/></button>
    </div>
    <div class="feed" :class="{expanded}">
      <p v-if="busy" role="status">正在核对近期动态…</p>
      <button v-for="entry in expanded ? items : items.slice(0,3)" :key="entry.key" class="entry" @click="emit('navigate',entry.page,entry.context)">
        <span :class="entry.tone">{{entry.tag}}</span>
        <span><b>{{entry.title}}</b><small>{{entry.hint}}</small></span>
        <ChevronRight :size="16"/>
      </button>
      <p v-if="error || state==='error'" class="warn" role="alert">部分提醒暂时无法核验，请稍后刷新。</p>
      <p v-else-if="!busy && !items.length" class="caught"><CheckCircle2 :size="19"/>近期暂无待处理事项</p>
    </div>
    <footer>
      <small>{{access.work?'近期任务与纠错工单':'近期纠错工单'}}{{more?' · 仅显示最近一页':''}}</small>
      <button v-if="items.length>3" @click="expanded=!expanded">{{expanded?'收起':'展开全部'}}</button>
    </footer>
  </section>
</template>
<script setup lang="ts">
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {CheckCircle2, ChevronRight, RefreshCw} from 'lucide-vue-next'
import {reportApi} from '@/api/scopedReports'
import {workApi} from '@/api/scopedWork'
import {attentionItems, type AttentionItem} from '@/api/portalActivity'
import {useCapabilities} from '@/api/portalCapabilities'
import type {NavigationRequest, Section} from '@/api/portalNavigation'

const emit=defineEmits<{navigate:[page:Section, request?:NavigationRequest]}>()
const {access,state}=useCapabilities()
const entries=ref<AttentionItem[]>([]), busy=ref(true), error=ref(false), more=ref(false), expanded=ref(false)
const items=computed(()=>entries.value.filter(item=>item.page!=='work'||access.value.work))
let epoch=0
async function load(){
  const id=++epoch
  entries.value=[]
  more.value=error.value=false
  busy.value=true
  if(state.value==='checking')return
  const [issues,work]=await Promise.allSettled([reportApi.issues(), access.value.work?workApi.list():Promise.resolve([])])
  if(id!==epoch)return
  error.value=issues.status==='rejected'||work.status==='rejected'
  const page=issues.status==='fulfilled'?issues.value:null
  const jobs=work.status==='fulfilled'?work.value:[]
  more.value=page?.nextOffset!=null || jobs.length>10
  entries.value=attentionItems(jobs.slice(0,10),page?.data||[])
  busy.value=false
}
// Each successful verification replaces the capability object, including on focus.
watch([access,state],load,{immediate:true})
onBeforeUnmount(()=>{++epoch})
</script>
<style scoped>
.attention{min-width:0;padding:18px 22px;color:var(--dc-text)}
.head,.entry,footer,.caught{display:flex;align-items:center;gap:10px}
.head{padding-bottom:12px;border-bottom:1px solid var(--dc-border)}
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
.blue,.head small{background:var(--dc-primary-soft);color:var(--dc-primary)}
p{font-size:14px;margin:0;padding:13px 0}
.warn{color:#944b12}
.caught svg{color:var(--dc-success)}
footer{justify-content:space-between;padding-top:5px}
footer small{font-size:12px}
@media(max-width:560px){.attention{padding:15px}}
</style>
