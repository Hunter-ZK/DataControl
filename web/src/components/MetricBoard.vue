<script setup lang="ts">
import {computed,ref,watch,onBeforeUnmount} from 'vue'
import {ChartNoAxesCombined,FolderTree,Link2,MousePointerClick} from 'lucide-vue-next'
import {metricApi,metricKinds,type MetricDays,type Usage,type MetricQuery,type MetricDiscovery,type Metric,type MetricKind} from '@/api/metricLibrary'
import {usePageRecheck} from '@/composables/usePageRecheck'
import BoardRing from './BoardRing.vue'
const props=defineProps<{period:string;days:MetricDays;usage?:Usage}>()
const emit=defineEmits<{browse:[filter:MetricQuery];open:[id:string];wide:[]}>()
const period=props.period
const days=ref(props.days), usage=ref(props.usage)
const data=ref<MetricDiscovery>(),top=ref<Metric[]>([]),fault=ref(false)
const byKind=ref(false),point=ref(0)
let pending:AbortController|undefined
async function refresh(){
  pending?.abort()
  const {signal}=pending=new AbortController()
  data.value=undefined
  top.value=[]
  fault.value=false
  try{
    const [summary,rank]=await Promise.all([
      metricApi.discovery(period,days.value,undefined,signal,usage.value),
      metricApi.list({period,days:days.value,sort:'uses',usage:usage.value},0,10,signal)
    ])
    if(signal.aborted)return
    data.value=summary
    top.value=rank.data.filter(r=>r.uses)
    point.value=(summary.activity?.length||1)-1
  }catch{if(!signal.aborted)fault.value=true}
}
watch([days,usage],refresh,{immediate:true})
usePageRecheck(refresh)
onBeforeUnmount(()=>pending?.abort())
const series=computed(()=>data.value?.activity||[])
const maximum=computed(()=>Math.max(1,...series.value.map(r=>r.uses)))
const total=computed(()=>series.value.reduce((n,r)=>n+r.uses,0))
const x=(i:number)=>600*i/Math.max(series.value.length-1,1)
const y=(n:number)=>153-146*n/maximum.value
const line=computed(()=>series.value.map((r,i)=>(i?'L':'M')+x(i)+' '+y(r.uses)).join(' '))
const distribution=computed(()=>byKind.value?Object.entries(data.value?.kinds||{}).map(([key,count])=>({
  key,name:metricKinds[key as MetricKind],count
})):data.value?.systems.map(r=>({key:r.code,name:r.name,count:r.count}))||[])
const browse=(query:Partial<MetricQuery>={})=>emit('browse',{period,days:days.value,usage:usage.value,...query})
</script>
<template>
  <div class="board">
    <div class="sect">
      <span>统计日 {{period}} · 当前授权范围</span>
      <div><button v-for="n in ([7,30] as const)" :key="n" :aria-pressed="days===n" @click="days=n">近 {{n}} 天</button>
        <button @click="emit('wide')">切换大屏</button></div>
    </div>
    <div v-if="fault" role="alert">统计暂不可用 <button @click="refresh">重新加载</button></div>
    <template v-else-if="data">
      <div class="tiles">
        <button @click="browse()"><span><ChartNoAxesCombined/>指标总量</span><strong>{{data.total}}</strong><small>当期生效指标</small></button>
        <button @click="byKind=false"><span><FolderTree/>业务体系</span><strong>{{data.systems.length}}</strong><small>{{data.systems.reduce((n,s)=>n+s.topics.length,0)}} 个指标主题</small></button>
        <button @click="browse({hasResult:'yes'})"><span><Link2/>结果绑定率</span><strong>{{data.total?+(100*data.withResults/data.total).toFixed(1)+'%':'—'}}</strong><small>已绑定 {{data.withResults}} 项</small></button>
        <button @click="browse({sort:'uses'})"><span><MousePointerClick/>使用次数</span><strong>{{total}}</strong><small>近 {{days}} 天 · 查看排序</small></button>
      </div>
      <div class="plots">
        <section>
          <div class="sect"><h2>使用频次趋势</h2>
            <select aria-label="使用类型" v-model="usage"><option :value="undefined">全部使用</option>
              <option value="COPY">复制口径</option><option value="COMPARE">指标对比</option><option value="LOCATE">定位结果</option></select>
          </div>
          <template v-if="series.length">
            <div class="key">{{series[point].day}}　使用 {{series[point].uses}} 次 · 访问 {{series[point].views}} 人次</div>
            <div class="plot">
              <svg viewBox="0 0 600 160" preserveAspectRatio="none">
                <defs><linearGradient id="flow" x2="0" y2="1"><stop stop-color="#3778f2" stop-opacity=".26"/><stop offset="1" stop-color="#3778f2" stop-opacity=".02"/></linearGradient></defs>
                <path v-for="tick in [7,43.5,80,116.5,153]" :key="tick" :d="'M0 '+tick+' H600'" stroke="#dfe8f4" stroke-dasharray="4 4"/>
                <path :d="line+' L600 153 L0 153 Z'" fill="url(#flow)"/>
                <path :d="line" fill="none" stroke="#346beb" stroke-width="2.6" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
                <path :d="'M'+x(point)+' 7V153'" stroke="#7da1fb" stroke-dasharray="3 4"/>
              </svg>
              <i :style="{left:x(point)/6+'%',top:y(series[point].uses)/1.6+'%'}"/>
              <button v-for="(r,i) in series" :key="r.day" @mouseenter="point=i" @focus="point=i" @click="point=i" :aria-label="r.day+' 使用 '+r.uses+' 次'">
                <small v-if="(days===7||i%6===0||i===29)">{{r.day.slice(5)}}</small>
              </button>
            </div>
          </template>
          <small>使用包括复制口径、指标对比和定位结果。访问按用户每天去重，统计日界为 UTC。</small>
        </section>
        <section><div class="sect"><h2>指标分布</h2><div>
          <button :aria-pressed="!byKind" @click="byKind=false">按业务</button><button :aria-pressed="byKind" @click="byKind=true">按类型</button>
        </div></div>
          <BoardRing :items="distribution" label="指标总量" @pick="key=>browse(byKind?{kind:key as MetricKind}:{systemCode:key})"/>
        </section>
        <section><div class="sect"><h2>指标体系</h2><button @click="browse()">全部指标 →</button></div>
          <div class="rows">
            <details v-for="(s,i) in data.systems" :key="s.code" :open="i===0">
              <summary>{{s.name}} · {{s.count}} 项</summary>
              <button v-for="t in s.topics" :key="t.name" @click="browse({systemCode:s.code,topic:t.name})">{{t.name}} <b>{{t.count}} ›</b></button>
            </details>
            <small v-if="!data.total">当期暂无可见指标</small>
          </div>
        </section>
        <section><div class="sect"><h2>使用排名</h2><button @click="browse({sort:'uses'})">查看全部 →</button></div>
          <div class="rows"><button v-for="(r,i) in top" :key="r.id" @click="emit('open',r.id)">{{i+1}}　{{r.name}}<b>{{r.uses}} 次</b></button>
          <small v-if="!top.length">所选期间暂无使用记录</small></div>
        </section>
      </div>
    </template>
    <p v-else>正在读取指标体系与使用记录…</p>
  </div>
</template>
<style scoped src="../styles/asset-board.css"></style>
<style scoped>
.board{background:#f4f7fd;padding:16px;border-radius:12px}
.board>.sect{margin:0}
.plot{position:relative;height:160px;display:flex;margin:6px 14px 32px}
.plot svg{position:absolute;inset:0;width:100%;height:100%}
.plot button{position:relative;flex:1;min-width:0;border:0;background:none;padding:0}
.plot small{position:absolute;top:100%;left:50%;transform:translateX(-50%);white-space:nowrap;font-size:11px}
.plot i{position:absolute;border-radius:50%;width:10px;height:10px;background:#2469f2;transform:translate(-50%,-50%);pointer-events:none}
.key{color:#3166b4;font-size:13px}
.rows{max-height:285px;overflow:auto}
summary{cursor:pointer;font-weight:650;background:#f3f7fd;padding:10px}
.rows button{width:100%;background:none;border:0;border-bottom:1px solid #edf2fa;display:flex;gap:10px;padding:11px 18px;text-align:left;overflow-wrap:anywhere}
.rows b{margin-left:auto;color:#2563ce;white-space:nowrap}
.rows button:hover{background:#f6faff;color:#2159cd}
</style>
