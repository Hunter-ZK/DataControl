<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ClipboardCheck, Search, RefreshCw, ArrowUpRight } from 'lucide-vue-next'
import { caseApi, caseError, casePageSize, caseText, statusLabels, targetLabel, type CaseDetails, type CasePage } from '@/api/metricCases'
import { usePageRecheck } from '@/composables/usePageRecheck'
import MetricCaseEvidence from './MetricCaseEvidence.vue'

const props=defineProps<{period:string; mine?:boolean; dirty:boolean}>()
const emit=defineEmits<{compare:[row:CaseDetails];open:[id:string];browse:[]}>()
const mine=ref(!!props.mine), query=ref(''), applied=ref('')
const page=ref<CasePage>(), selected=ref<CaseDetails>(), offset=ref(0)
const busy=ref(false), error=ref(''), notice=ref('')
const affected=computed(()=>page.value?.data.filter(c=>c.flags.length).length||0)
let current:AbortController|undefined
function begin(){
  current?.abort()
  current=new AbortController()
  busy.value=true
  notice.value=error.value=''
  return current.signal
}
async function load(start=0, currentId?:string){
  const signal=begin()
  page.value=undefined
  selected.value=undefined
  try{
    const data=await caseApi.list(props.period,applied.value,mine.value,start,signal)
    if(signal.aborted)return
    if(start&&!data.data.length)return void load(0)
    page.value=data
    offset.value=start
    const first=data.data.find(c=>c.id===currentId)||data.data[0]
    if(first)await inspect(first.id)
  }catch(e){if(!signal.aborted)error.value=caseError(e)}
  finally{if(!signal.aborted)busy.value=false}
}
async function inspect(id:string,action?:'compare'|'copy'){
  const signal=begin()
  selected.value=undefined
  try{
    const fresh=await caseApi.detail(id,props.period,signal)
    if(signal.aborted)return
    if(fresh.id!==id || fresh.period!==props.period)throw Error('日期或案例已变化')
    selected.value=fresh
    if(page.value)page.value.data=page.value.data.map(row=>row.id===id?fresh:row)
    if(props.dirty)return
    if(action==='compare' && fresh.canCompare)emit('compare',fresh)
    if(action==='copy' && fresh.canUse){
      const text=caseText(fresh)
      try{
        await navigator.clipboard.writeText(text)
        if(!signal.aborted)notice.value='已复制经当前统计日核验的方案，请另核实际批次。'
      }catch{if(!signal.aborted)notice.value='浏览器未允许复制，请在详情中手动选取。'}
    }
  }catch(e){
    if(!signal.aborted){page.value=undefined;error.value=caseError(e)}
  }finally{if(!signal.aborted)busy.value=false}
}
function find(){applied.value=query.value.trim();void load()}
function change(next:boolean){mine.value=next;find()}
onMounted(()=>void load())
usePageRecheck(()=>void load(offset.value,selected.value?.id))
onBeforeUnmount(()=>current?.abort())
</script>
<template>
  <section class="cases" aria-label="指标复用案例库">
    <form @submit.prevent="find" role="search" aria-label="复用案例检索" class="top dc-card">
      <div role="group" aria-label="范围">
        <button :aria-pressed="!mine" type="button" @click="change(false)">部门已核准</button>
        <button :aria-pressed="mine" type="button" @click="change(true)">我的送审</button>
      </div>
      <input type="search" aria-label="搜索复用案例" maxlength="120" placeholder="查需求、指标名、编码或业务体系" v-model="query"/>
      <button class="action" type="submit" :disabled="busy"><Search :size="16"/>查询案例</button>
      <button type="button" @click="emit('browse')">从指标新建案例</button>
    </form>
    <p class="error" v-if="error" role="alert">{{error}} <button @click="load(offset)">刷新</button></p>
    <p v-else-if="!page" role="status">正在核对组织授权与当期版本…</p>
    <template v-else-if="page.data.length">
      <p class="hint">按 {{period}} 重新检查结果粒度、表样与所有候选版本。<b v-if="affected">本页 {{affected}} 项需重核，暂不提供直接复用。</b></p>
      <div class="split">
        <aside class="dc-card">
          <button class="tile" type="button" v-for="entry in page.data" :key="entry.id" :aria-pressed="selected?.id===entry.id"
            @click="inspect(entry.id)" :disabled="busy">
            <span class="meta"><span>{{entry.departmentName}} · {{statusLabels[entry.status]}}</span>
              <b v-if="entry.flags.length" class="impact">需重新核对</b>
              <b v-else-if="entry.canUse">{{entry.method==='AGGREGATE'?'汇总复用':'直接复用'}}</b></span>
            <strong>{{entry.title}}</strong>
            <span>{{targetLabel(entry.target)}}</span>
            <small v-if="entry.code">{{entry.name}} · {{entry.code}}</small>
          </button>
          <footer v-if="offset||page.nextOffset!==null">
            <button :disabled="!offset||busy" @click="load(offset-casePageSize)">上一页</button>
            <button :disabled="page.nextOffset===null||busy" @click="page.nextOffset!==null&&load(page.nextOffset)">下一页</button>
          </footer>
        </aside>
        <article class="dc-card">
          <template v-if="selected">
            <div class="actions">
              <button v-if="selected.canUse" class="action" :disabled="busy||dirty" @click="inspect(selected.id,'copy')">
                <ClipboardCheck :size="16"/>重验并复制方案
              </button>
              <button v-if="selected.canCompare" :disabled="busy||dirty" @click="inspect(selected.id,'compare')">
                <RefreshCw :size="15"/>{{selected.canUse?'带入当前需求':'用当期指标重新核对'}}
              </button>
              <button v-if="selected.metric" :disabled="busy||dirty" @click="emit('open',selected.metric.id)">
                查看指标依据<ArrowUpRight :size="15"/>
              </button>
            </div>
            <p v-if="notice" role="status">{{notice}}</p>
            <MetricCaseEvidence :row="selected"/>
          </template>
          <p v-else role="status">正在读取案例依据…</p>
        </article>
      </div>
    </template>
    <div v-else class="dc-card empty">
      <h3>{{applied?'未找到匹配案例':mine?'暂无送审记录':'当前授权范围暂无已核准案例'}}</h3>
      <p>在指标检索中勾选 1–3 个候选，用同一需求核对，选择可用报表位置并说明理由后送审。</p>
      <button class="action" @click="emit('browse')">去选指标</button>
    </div>
  </section>
</template>
<style scoped>
.cases{font-size:14px;color:var(--dc-text-2);line-height:1.6}
.top,.top>div,.actions,footer,.meta,button{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.top,article,.empty{padding:16px 20px}
.top>div{background:#f3f6fb;padding:4px;border-radius:8px}
button,input{font:inherit;color:inherit;border:0;background:white;border-radius:7px;padding:7px 11px}
button{cursor:pointer;color:var(--dc-primary-strong)}
button:hover{background:var(--dc-primary-soft)}
button:disabled{opacity:.6;cursor:default}
button.action{background:var(--dc-primary);color:white}
.top button[aria-pressed=false]{background:none;color:var(--dc-text-2)}
input{min-width:0;flex:1 0 min(100%,230px);border:1px solid var(--dc-border)}
.split{display:grid;grid-template-columns:minmax(290px,34%) minmax(0,1fr);align-items:start;gap:16px}
aside{padding:6px}
.tile{display:grid;gap:4px;width:100%;text-align:left;padding:15px;color:var(--dc-text-2);border-bottom:1px solid var(--dc-border)}
.tile strong,.empty h3{color:var(--dc-text);font-size:16px}
.tile[aria-pressed=true]{background:#edf5ff;box-shadow:inset 3px 0 var(--dc-primary)}
.meta,small{font-size:12px}
.meta{justify-content:space-between}
.meta b{color:var(--dc-primary-strong)}
.meta .impact,.hint b,.error{color:#8d5304}
.actions{margin-bottom:15px}
footer{justify-content:space-between}
@container metrics (max-width:830px){.split{grid-template-columns:1fr}aside{max-height:290px;overflow:auto}}
</style>
