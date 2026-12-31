<script setup lang="ts">
import PortalBanner from "./PortalBanner.vue"
import type { NavigationRequest, Section } from '@/api/portalNavigation'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowUpRight, CalendarDays, ChevronLeft, ChevronRight, RefreshCw } from 'lucide-vue-next'
import { calendarRange, chartBuckets, fetchOverview, pageSize,
  type AssetOverview, type ChangeKind, type OverviewRange, type OverviewSelection } from '@/api/assetOverview'
import { usePageRecheck } from '@/composables/usePageRecheck'

import InventoryBoard from './InventoryBoard.vue'
import {BarChart3,Maximize,Minimize} from 'lucide-vue-next'
import InventoryHistory from './InventoryHistory.vue'

const wide=ref(false)

const props=defineProps<{metricsEnabled?:boolean;initialRange?:OverviewSelection}>()
const emit=defineEmits<{catalog:[code:string];asset:[id:string];range:[range:OverviewSelection];navigate:[section:Section,request:NavigationRequest]}>()
const presets=[{key:7,label:'近 7 天'},{key:30,label:'近 30 天'},{key:'month',label:'本月'},{key:'last',label:'上月'}] as const
const types={active:'有动态',added:'新增',changed:'变更',missing:'缺首次登记凭证'} as const
const {kind:initialKind='active',offset:initialOffset=0,history:initialHistory,...initialDates}=props.initialRange || (calendarRange(30) as OverviewSelection)
const historical=ref(!!initialHistory)
const remembered=ref<OverviewSelection|undefined>(props.initialRange)
const range=ref<OverviewRange>(initialDates)
const draft=ref({...range.value})
const kind=ref<ChangeKind>(initialKind)
const report=ref<AssetOverview>()
const offset=ref(initialOffset)
const loading=ref(false)
const error=ref('')
const list=ref<HTMLElement>()
let pending:AbortController|undefined

const fmt=(n:number)=>n.toLocaleString('zh-CN')
const day=(d:string)=>d.slice(5).replace('-','/')
const invalid=computed(()=>!draft.value.from || !draft.value.to || draft.value.from>draft.value.to)
const folders=computed(()=>report.value?.catalogs || [])
const selection=computed(()=>folders.value.find(x=>x.code===range.value.catalog))
const counts=computed(()=>{
  const totals={tables:0,fields:0,added:0,changed:0,active:0,changes:0,missing:0,unknown:0}
  for(const row of selection.value?[selection.value]:folders.value){
    for(const k of Object.keys(totals) as (keyof typeof totals)[]) totals[k]+=row[k]
  }
  return totals
})
const cards=computed(()=>[
  {key:'added',title:'新增表',caption:'首次登记的表'},
  {key:'changed',title:'变更表',caption:'共修订 '+fmt(counts.value.changes)+' 次'},
  {key:'active',title:'涉及表',caption:'其中 '+fmt(counts.value.added+counts.value.changed-counts.value.active)+' 张既新增又变更'},
] as const)
const buckets=computed(()=>chartBuckets(range.value,report.value?.trend || []))
const peak=computed(()=>Math.max(1,...buckets.value.map(p=>Math.max(p.added,p.changed))))
const hoverIndex=ref<number>()
const chartPoint=computed(()=>buckets.value[hoverIndex.value??-1])
const maxBusiness=computed(()=>Math.max(1,...folders.value.map(c=>Math.max(c.added,c.changed))))
const dirName=(key:string)=>folders.value.find(g=>g.code===key)?.name || key

async function load(next=range.value, filter:ChangeKind=kind.value, start=offset.value, focusList=false){
  pending?.abort()
  const controller=new AbortController()
  pending=controller
  error.value=''
  loading.value=true
  try{
    const value=await fetchOverview(next,filter,start,controller.signal)
    if(controller.signal.aborted)return
    if(start && !value.items.length)return void load(next,filter,0,focusList)
    hoverIndex.value=undefined
    range.value={...next}
    kind.value=filter
    offset.value=start
    report.value=value
    emit('range',{...next,kind:filter,offset:start})
    if(focusList){
      await nextTick()
      if(!controller.signal.aborted)list.value?.focus()
    }
  }catch{
    if(!controller.signal.aborted){
      report.value=undefined
      error.value='暂时无法读取该范围。请确认日期、业务目录和访问权限，或重新查询全部业务。'
    }
  }finally{
    if(!controller.signal.aborted)loading.value=false
  }
}
function submit(){
  if(invalid.value)return
  void load({...draft.value},'active',0)
}
function matchPreset(key:7|30|'month'|'last'){
  const p=calendarRange(key)
  return draft.value.from===p.from && draft.value.to===p.to
}
function preset(key:7|30|'month'|'last'){
  draft.value={...calendarRange(key),catalog:draft.value.catalog}
  submit()
}
function choose(code:string|undefined,type:ChangeKind){
  draft.value={...range.value,catalog:code}
  void load({...draft.value},type,0,true)
}
function latest(){
  if(!report.value?.lastKnown)return
  draft.value={...range.value,from:report.value.lastKnown.slice(0,8)+'01',to:report.value.lastKnown}
  submit()
}
function switchMode(history:boolean){
  if(historical.value===history)return
  pending?.abort()
  report.value=undefined
  loading.value=false
  historical.value=history
  if(!history){
    if(remembered.value?.history){
      const {from,to}=remembered.value
      range.value={from,to}
      draft.value={from,to}
      kind.value='active'
      offset.value=0
    }
    void load()
  }else remembered.value={from:range.value.from,to:range.value.to}
}
onMounted(()=>{if(!historical.value)void load(range.value,kind.value,offset.value,kind.value!=='active' || offset.value>0)})
onBeforeUnmount(()=>pending?.abort())
usePageRecheck(()=>{if(!historical.value){report.value=undefined;return load()}})
</script>

<template>
  <div class="dc-page" :class="{wide}"><div class="dc-container manager" :aria-busy="loading">
    <PortalBanner :icon="BarChart3" title="数据概览" eyebrow="DATA OVERVIEW">
      <button class="wallgo" @click="emit('catalog',historical?'':range.catalog || '')">进入数据集目录 <ArrowUpRight :size="16"/></button>
      <button class="wallgo" @click="wide=!wide"><component :is="wide?Minimize:Maximize" :size="16"/>{{wide?'退出大屏':'大屏'}}</button>
    </PortalBanner>
    <InventoryBoard v-if="!historical && report?.matrix" :report="report" :metrics-enabled="metricsEnabled"
      @navigate="(page,request)=>emit('navigate',page,request)"/>
    <nav class="overview-modes" aria-label="概览口径">
      <button :aria-pressed="!historical" @click="switchMode(false)">当前资产动态</button>
      <button :aria-pressed="historical" @click="switchMode(true)">历史快照与影响</button>
    </nav>
    <InventoryHistory v-if="historical" :initial="remembered" @range="value=>{remembered=value;emit('range',value)}"
      @asset="emit('asset',$event)" @navigate="(s,r)=>emit('navigate',s,r)"/>
    <template v-else>
    <form class="dc-card filters" @submit.prevent="submit">
      <label><CalendarDays :size="17"/>统计期间
        <input type="date" aria-label="开始日期" v-model="draft.from" required/>
        至 <input type="date" aria-label="结束日期" v-model="draft.to" required/>
      </label>
      <div class="preset"><button type="button" v-for="x in presets" :key="x.key"
        :aria-pressed="matchPreset(x.key)" @click="preset(x.key)">{{x.label}}</button></div>
      <label>业务
        <select v-model="draft.catalog" aria-label="业务目录">
          <option :value="undefined">全部业务</option>
          <option v-for="c in folders" :key="c.code" :value="c.code">{{c.name}}{{c.pending?' · 待分业务 '+c.code:''}}</option>
        </select>
      </label>
      <button class="primary" :disabled="invalid || loading">{{loading?'查询中…':'查询'}}</button>
      <span role="alert" v-if="invalid">请填写完整日期，开始日期不得晚于结束日期。</span>
    </form>
    <p class="notice" role="alert" v-if="error">{{error}}
      <button class="link" @click="draft={...range,catalog:undefined};submit()"><RefreshCw :size="14"/>重查全部业务</button>
    </p>
    <p v-else-if="!report" class="dc-empty" role="status">正在核对当前授权和变更凭证…</p>
    <template v-else>
      <div class="scope">
        <b>{{selection?.name || '全部业务'}} · {{range.from}} 至 {{range.to}}（北京时间，含首尾）</b>
        <button v-if="selection" class="link" @click="draft={...range,catalog:undefined};submit()">清除业务筛选</button>
        <details><summary>查看统计口径</summary>
          <p>存量按当前可见的在线表和当前目录统计。历史区间不还原当时的权限、已下线的表或旧目录归属。</p>
          <p>新增按首次导入、登记或字典新建凭证统计。变更包括字典修订、反向修订、口径、描述与字段调整。数据刷新、访问及更新时间不计入。</p>
          <p>每项按表标识去重。同一张表先新增再变更，新增和变更各计一张，涉及表只计一张。未识别的记录不计入。</p>
        </details>
      </div>
      <section class="figures" aria-label="当前存量与期间变化">
        <article class="dc-card stock">
          <b>当前在线表</b><strong>{{fmt(counts.tables)}} <small>张</small></strong>
          <span>{{fmt(counts.fields)}} 个字段 · {{selection?1:folders.length}} 个目录 · {{report.layers.length}} 层</span>
        </article>
        <button v-for="card in cards" :key="card.key" class="dc-card figure" :class="card.key"
          :disabled="loading" @click="choose(range.catalog,card.key)">
          <b>期间{{card.title}} <ArrowUpRight :size="16"/></b>
          <strong>{{fmt(counts[card.key])}} <small>张</small></strong><span>{{card.caption}}</span>
        </button>
      </section>
      <div class="notice" v-if="counts.missing || counts.unknown">
        <button v-if="counts.missing" class="link" @click="choose(range.catalog,'missing')">
          {{fmt(counts.missing)}} 张表缺首次登记凭证，未计入新增 <ArrowUpRight :size="14"/>
        </button>
        <span v-if="counts.unknown">{{fmt(counts.unknown)}} 条期间记录无法归类，已排除。</span>
      </div>
      <div class="breakdowns">
        <section class="dc-card panel business">
          <h2>各业务动态 <small>全部授权目录 · 按涉及表数排序</small></h2>
          <div class="scroll">
            <table aria-label="各业务动态"><thead><tr>
              <th>业务目录</th><th>在线表</th><th class="added">新增</th><th class="changed">变更</th><th>涉及表</th>
            </tr></thead><tbody>
              <tr v-for="c in folders" :key="c.code" :class="{current:range.catalog===c.code}">
                <td><button class="link" @click="choose(c.code,'active')">{{c.name}}</button><small v-if="c.pending">待分业务 · {{c.code}}</small></td>
                <td>{{fmt(c.tables)}}</td>
                <td v-for="k in (['added','changed'] as const)" :key="k">
                  <button class="row-bar" :class="k" :disabled="!c[k]" @click="choose(c.code,k)"
                    :aria-label="c.name+(k==='added'?'新增':'变更')+c[k]+' 张'">
                    <i><i :style="{width:c[k]/maxBusiness*100+'%'}"/></i>{{fmt(c[k])}}
                  </button>
                </td>
                <td><button class="link" :disabled="!c.active" @click="choose(c.code,'active')">{{fmt(c.active)}}</button></td>
              </tr>
            </tbody></table>
          </div>
          <p v-if="!folders.length">当前没有可见的在线表。</p>
          <p>点业务名或数量查看明细。按现有目录归属分组，未登记业务的来源目录单列。</p>
        </section>
        <div class="side">
          <section class="dc-card panel">
            <h2>期间变化 <small>{{selection?.name || '全部业务'}}</small></h2>
            <template v-if="counts.active">
              <div class="legend"><span class="added">新增登记</span><span class="changed">期内首次变更</span><small>单位为张</small></div>
              <div class="chart" aria-label="期间变化，选择日期区间可放大查看">
                <div aria-hidden="true" class="axis"><small>{{fmt(peak)}}</small><small>0</small></div>
                <button v-for="(b,i) in buckets" :key="b.from"
                  @focus="hoverIndex=i" @mouseenter="hoverIndex=i" @mouseleave="hoverIndex=undefined" @blur="hoverIndex=undefined"
                  :aria-label="b.from+' 至 '+b.to+' 新增 '+b.added+' 张，首次变更 '+b.changed+' 张'"
                  @click="draft={...range,from:b.from,to:b.to};submit()">
                  <i class="added" :style="{height:b.added/peak*100+'%'}"></i>
                  <i class="changed" :style="{height:b.changed/peak*100+'%'}"></i>
                  <small v-if="i===0 || i===buckets.length-1 || (buckets.length>5 && i===Math.floor(buckets.length/2))">{{day(b.from)}}</small>
                </button>
              </div>
              <p v-if="chartPoint">{{day(chartPoint.from)}} 至 {{day(chartPoint.to)}} · 新增 {{chartPoint.added}} 张，首次变更 {{chartPoint.changed}} 张</p>
              <p v-else>同表多次修订只在首次变更日计入。点柱形按该时段重查。</p>
            </template>
            <div v-else class="quiet">
              <b>期间未查到可核实的新增或变更</b>
              <button class="link" v-if="report.lastKnown" @click="latest">查看最近有记录的月份（{{report.lastKnown.slice(0,7)}}）</button>
              <span v-else>当前范围缺少可归类的登记和修订记录。</span>
            </div>
          </section>
          <section class="dc-card panel">
            <h2>数仓分层 <small>当前在线表</small></h2>
            <div class="layer" v-for="l in report.layers" :key="l.code">
              <b>{{l.code}}</b><i><i :style="{width:l.total/counts.tables*100+'%'}"/></i>
              <span>{{fmt(l.total)}} 张</span>
            </div>
            <p v-if="!report.layers.length">暂无可见分层。</p>
          </section>
        </div>
      </div>
      <section class="dc-card panel ledger" ref="list" tabindex="-1">
        <div class="list-title">
          <h2>表清单 <small>{{selection?.name || '全部业务'}} · {{types[kind]}} · {{fmt(report.total)}} 张</small></h2>
          <nav aria-label="表清单筛选">
            <button v-for="(caption,key) in types" :key="key" :aria-pressed="kind===key" :disabled="loading"
              @click="choose(range.catalog,key)">{{caption}}</button>
          </nav>
        </div>
        <div v-if="report.items.length" class="scroll">
          <table aria-label="表清单"><thead><tr>
            <th>表名</th><th>业务目录</th><th>首次登记</th><th>期内首次变更</th><th>修订次数</th><th>期内最近动态</th>
          </tr></thead><tbody>
            <tr v-for="r in report.items" :key="r.assetId">
              <td><button class="link" @click="emit('asset',r.assetId)">{{r.bizName}} <ArrowUpRight :size="14"/></button><code>{{r.tableName}}</code></td>
              <td>{{dirName(r.catalog)}} · {{r.layer}}</td><td>{{r.registered || '无凭证'}}</td>
              <td>{{r.firstChange || '—'}}</td><td>{{r.changes}}</td>
              <td>{{r.lastDate?r.lastDate+' · '+r.lastType:'—'}}</td>
            </tr>
          </tbody></table>
        </div>
        <p v-else>当前范围内没有符合条件的表。</p>
        <footer v-if="report.total>pageSize">
          <button :disabled="!offset || loading" @click="load(range,kind,offset-pageSize,true)"><ChevronLeft :size="16"/>上一页</button>
          第 {{1+offset/pageSize}} / {{Math.ceil(report.total/pageSize)}} 页
          <button :disabled="offset+pageSize>=report.total || loading" @click="load(range,kind,offset+pageSize,true)">下一页<ChevronRight :size="16"/></button>
        </footer>
      </section>
    </template>
    </template>
  </div></div>
</template>
<style scoped>
.wide{position:fixed;inset:0;z-index:1100;overflow:auto;background:#f4f7fc}
.wide .manager{max-width:none;padding:18px}
.overview-modes{display:flex;gap:6px;margin:0 0 14px}
.manager .overview-modes button[aria-pressed=true]{background:#e5eeff;color:#144ea2;border-color:#adc8fa;font-weight:650}
.manager{font-size:14px;font-variant-numeric:tabular-nums}
.manager button:not(.wallgo),.manager input,.manager select{font:inherit;color:inherit;border:1px solid var(--dc-border);background:white;padding:7px 12px;border-radius:8px;min-height:36px}
.manager button{cursor:pointer;display:inline-flex;align-items:center;gap:5px}
.manager :is(button,select):disabled{cursor:default;color:var(--dc-text-3)}
.manager button:not(:disabled):hover{color:var(--dc-primary-strong);border-color:#92b3ff;background:#f0f6ff}
.manager .link,.manager .row-bar{background:transparent;border:0;padding:2px 1px;min-height:26px;color:var(--dc-primary-strong);text-align:left}
.manager button.link:not(:disabled):hover,.manager button.row-bar:not(:disabled):hover{text-decoration:underline;background:transparent}
.filters,.filters label,.scope,.notice,.list-title,.ledger footer,.legend{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
.filters{padding:15px 18px}.filters label{gap:8px}.filters select{max-width:210px}.filters input{padding:5px 8px}
.manager button.primary{color:white;background:var(--dc-primary);padding-inline:21px}.manager button.primary:disabled{opacity:.65}
.manager .preset,.manager nav{display:flex;flex-wrap:wrap;gap:4px}
.preset button,.ledger nav button{padding:5px 9px;font-size:13px;border-color:transparent;color:var(--dc-text-2)}
.ledger nav [aria-pressed=true],.manager .preset [aria-pressed=true]{color:var(--dc-primary-strong);background:var(--dc-primary-soft);font-weight:650}
.scope,.panel p,.panel small,.ledger footer,.figures span,code{font-size:13px;color:var(--dc-text-2);font-weight:400}
.scope{margin:13px 0}.scope details{margin-left:auto}.scope summary{cursor:pointer;color:var(--dc-primary-strong)}.scope p{margin:4px 0}
.figures{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}
.figures .stock,.manager button.figure{display:grid;gap:5px;padding:17px 20px;text-align:left;border-radius:12px}
.figures .stock{background:linear-gradient(135deg,#1d4594,#205bd6);color:white;border-color:transparent}
.stock span{color:#e4eeff}.figures b{display:flex;justify-content:space-between;align-items:center}.figure b svg{color:var(--dc-text-3)}
.figures strong{font-size:30px;line-height:1.32;color:var(--tone,inherit)}.figures strong small{font-size:14px;font-weight:500}
.added{--tone:#205ce4}.changed{--tone:#087e66}
.notice{margin:14px 0;padding:10px 14px;background:#fff6e9;border-radius:8px;color:#8c4a0d;font-size:13px}
.breakdowns{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:16px;margin:16px 0}
.panel{padding:18px 22px;min-width:0}.panel h2{margin:0;font-size:17px}.panel h2 small{margin-left:6px}
.panel p{margin:12px 0 0}.scroll{overflow:auto;margin-top:12px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:9px 12px;white-space:nowrap}
th{background:#f3f7fc;color:var(--tone,#4b6785);font-size:13px;position:sticky;top:0;z-index:1}
td{border-bottom:1px solid #edf1f6}td small,code{display:block}code{font:12px/1.5 var(--dc-mono)}
tbody tr:hover,.current{background:#f4f8ff}.business .scroll{max-height:384px}
.business :is(td,th):not(:first-child){text-align:right}.business td{padding-block:5px}
.manager .row-bar{display:inline-grid;grid-template-columns:minmax(30px,68px) 3ch;gap:6px;justify-content:end;text-align:right;color:var(--tone);font-weight:650}
.row-bar:disabled{font-weight:400}
.row-bar i,.layer i{display:block;height:6px;border-radius:5px;background:#edf2fa}.row-bar i i,.layer i i{background:var(--tone,#6b9cf4)}
.side{display:flex;flex-direction:column;gap:16px;min-width:0}.side .panel{flex:1}
.layer{display:grid;grid-template-columns:5em 1fr 6em;gap:10px;align-items:center;margin-top:11px;font-size:13px}
.layer span{text-align:right}.layer b{overflow-wrap:anywhere}
.legend{gap:14px;font-size:13px;margin-top:12px}.legend span:before{display:inline-block;content:'';background:var(--tone);width:10px;height:10px;border-radius:3px;margin-right:5px}
.chart{display:flex;height:115px;gap:2px;margin:12px 0 28px;background:repeating-linear-gradient(transparent,transparent 28px,#edf2fa 28px,#edf2fa 29px);border-bottom:1px solid var(--dc-border)}
.axis{display:flex;flex-direction:column;justify-content:space-between;padding-right:4px;line-height:1}
.manager .chart button{position:relative;height:100%;flex:1;min-width:0;padding:0;border:0;border-radius:3px;gap:2px;justify-content:center;align-items:flex-end;background:transparent}
.manager .chart button:hover{background:#eaf2ff}.chart i{display:block;width:33%;max-width:26px;background:var(--tone);border-radius:3px 3px 0 0}
.chart small{position:absolute;top:100%;font-size:12px}.chart button:first-of-type small{left:0}.chart button:last-child small{right:0}
.quiet{display:grid;justify-items:center;gap:9px;margin:25px 0;color:var(--dc-text-2)}
.list-title{justify-content:space-between}.ledger footer{justify-content:flex-end;margin-top:14px}
.ledger{scroll-margin-top:80px}.ledger:focus{outline:2px solid #9dbcf9;outline-offset:2px}
@media(max-width:1210px){.breakdowns{grid-template-columns:1fr}.side{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}.figures{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:800px){.side{grid-template-columns:1fr}.panel{padding:15px}.filters,.filters label{gap:6px}.scope details{margin-left:0}}
@media(max-width:520px){.figures{gap:8px}.figures .stock,.manager button.figure{padding:13px}.figures strong{font-size:25px}.filters input{max-width:100%}.filters label{width:100%}.filters label:first-child{display:grid;grid-template-columns:20px auto;align-items:center}.filters label:first-child input{grid-column:2}}
</style>
