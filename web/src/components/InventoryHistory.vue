<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { calendarRange, pageSize, type OverviewSelection } from '@/api/assetOverview'
import { ledger, selections, snapshot, type Filter, type HistorySelection, type Ledger, type Snapshot } from '@/api/inventoryHistory'
import type { NavigationRequest, Section } from '@/api/portalNavigation'
import { usePageRecheck } from '@/composables/usePageRecheck'
import InventoryDiff from './InventoryDiff.vue'

const props=defineProps<{initial?:OverviewSelection}>()
const emit=defineEmits<{range:[value:OverviewSelection];asset:[id:string];navigate:[section:Section,request:NavigationRequest]}>()
const {from,to}=props.initial||calendarRange('month')
const range=ref({from,to}), draft=ref({from,to})
const selected=ref<HistorySelection>(props.initial?.history || {kind:'events',offset:0})
const data=ref<Ledger>(), detail=ref<Snapshot>(), error=ref('')
const busy=ref(false), opening=ref(false), list=ref<HTMLElement>(), panel=ref<HTMLElement>()
const invalid=computed(()=>!draft.value.from||!draft.value.to||draft.value.from>draft.value.to)
const timestamp=(stamp:string)=>stamp.slice(0,16).replace('T',' ')
const totals=computed(()=>data.value?.totals)
const groups=computed(()=>data.value?.groups||[])
const business=computed(()=>groups.value.find(g=>g.code===selected.value.catalog)?.name||'全部业务')
const cutoff=computed(()=>data.value && data.value.at.slice(0,10)<range.value.to?data.value.at.slice(0,10):range.value.to)
const incomplete=computed(()=>!!(data.value?.missing||data.value?.drift))
const partialStart=computed(()=>incomplete.value||!!data.value?.incompleteOpening)
const partialEnd=computed(()=>incomplete.value||!!data.value?.incompleteClosing)
const balance=computed(()=>!totals.value?.balance&&groups.value.every(g=>!g.balance))
const columns=['opening','registered','changed','assigned','restored','inbound','outbound','retired','baseline','closing'] as const
const blocks=['opening','registered','changed','retired','closing'] as const
function count(key:typeof columns[number],n:number){
  return (key==='opening'&&partialStart.value || key==='closing'&&partialEnd.value?'已知 ':'')+n.toLocaleString('zh-CN')
}
function remember(){
  emit('range',{...range.value,history:{...selected.value}})
}
let reading:AbortController|undefined, inspecting:AbortController|undefined
function close(){
  inspecting?.abort()
  opening.value=false
  detail.value=undefined
}
async function inspect(pointId:string,focus=true){
  close()
  const request=inspecting=new AbortController()
  opening.value=true
  selected.value={...selected.value,pointId}
  remember()
  try{
    const result=await snapshot(pointId,cutoff.value,request.signal)
    if(!request.signal.aborted)detail.value=result
  }catch{
    if(!request.signal.aborted){
      data.value=undefined
      error.value='无法核验该历史版本或当前权限，请重新查询。'
    }
  }finally{
    if(!request.signal.aborted){
      opening.value=false
      if(focus){await nextTick();panel.value?.focus()}
    }
  }
}
async function load(dates=range.value, target=selected.value, focus=false):Promise<void>{
  close()
  reading?.abort()
  const request=reading=new AbortController()
  busy.value=true
  error.value=''
  try{
    const result=await ledger(dates,target,request.signal)
    if(request.signal.aborted)return
    if(target.offset&&!result.rows.length)return load(dates,{...target,offset:0},focus)
    data.value=result
    selected.value={...target}
    range.value={...dates}
    draft.value={...dates}
    remember()
    if(target.pointId)void inspect(target.pointId,focus)
    if(focus){await nextTick();list.value?.focus()}
  }catch{
    if(!request.signal.aborted){
      data.value=undefined
      error.value='无法读取历史快照。请核对日期、业务目录和权限，或重新查询全部业务。'
    }
  }finally{
    if(!request.signal.aborted)busy.value=false
  }
}
function choose(kind:Filter,catalog?:string,offset=0){
  void load(range.value,{kind,catalog,offset},true)
}
function clearPoint(){
  close()
  selected.value={...selected.value,pointId:undefined}
  remember()
  list.value?.focus()
}
function search(preset?:'month'|'last'|30){
  if(preset){
    const dates=calendarRange(preset)
    draft.value={from:dates.from,to:dates.to}
  }
  if(!invalid.value)void load({...draft.value},{kind:'events',offset:0})
}
onMounted(()=>void load())
onBeforeUnmount(()=>{reading?.abort();inspecting?.abort()})
usePageRecheck(()=>{data.value=undefined;return load()})
</script>

<template>
  <div class="history" :aria-busy="busy">
    <form class="dc-card toolbar" @submit.prevent="search()">
      <strong>统计期间</strong>
      <input type="date" aria-label="快照开始日期" v-model="draft.from" required/>至
      <input type="date" aria-label="快照结束日期" v-model="draft.to" required/>
      <button type="submit" class="primary" :disabled="invalid||busy">查询全部业务</button>
      <button type="button" @click="search('month')">本月</button>
      <button type="button" @click="search('last')">上月</button>
      <button type="button" @click="search(30)">近 30 天</button>
      <span v-if="invalid" role="alert">请填写有效的起止日期。</span>
    </form>
    <p v-if="error" class="warning" role="alert">{{error}}</p>
    <p v-if="busy" role="status">正在核对历史登记…</p>
    <template v-if="data&&totals">
      <section class="dc-card">
        <div class="row">
          <h2>存量核对 <small>{{range.from}} 至 {{cutoff}} · 北京时间</small></h2>
          <strong v-if="partialStart||partialEnd" class="warn">覆盖不完整 · 仅列已知记录</strong>
          <strong v-else-if="balance" class="good">期初期末已核平</strong>
          <strong v-else class="warn">存在未核平业务</strong>
        </div>
        <p v-if="partialStart||partialEnd" class="warning" role="status">
          {{data.missing}} 张表缺少快照，{{data.drift}} 张记录不连续，已排除。
          {{data.incompleteOpening}} 张缺期初基线，{{data.incompleteClosing}} 张缺期末基线。
          基线仅确认首次观测时的状态，无法推断更早的存量与变更。
        </p>
        <div class="summary">
          <button v-for="key in blocks" :key="key" :disabled="busy" @click="choose(key)">
            {{selections[key]}}<b>{{count(key,totals[key])}}</b>
            <span v-if="key==='opening'||key==='closing'">{{(key==='opening'?totals.openingFields:totals.closingFields).toLocaleString('zh-CN')}} 个字段</span>
            <span v-else-if="key==='changed'">去重表数 · {{totals.revisions}} 次修订</span>
            <span v-else-if="key==='retired'">下线次数 · 恢复 {{totals.restored}} 次</span>
            <span v-else>另有 {{totals.assigned}} 张纳入授权</span>
          </button>
        </div>
        <p>期初 {{totals.opening}} ＋ 新增 {{totals.registered}} ＋ 纳入授权 {{totals.assigned}} ＋ 恢复 {{totals.restored}}
          ＋ 基线在册 {{totals.baseline}} − 下线 {{totals.retired}} ＝ {{totals.closing+totals.balance}}，期末在册 {{totals.closing}} 张。
          <button class="link" @click="choose('moved')">目录调类 {{totals.inbound}} 次</button>，跨目录转入与转出相抵。</p>
        <details>
          <summary>查看统计口径与快照覆盖</summary>
          <p>按当前可读部门统计，最早可核验日期为 {{data.earliest||'暂无'}}，数据截至 {{timestamp(data.at)}}。
            期初取开始日零点前最后版本，期末取结束日全天或当前时刻的最后版本，只计当时的在线表。下方可查看对应版本。</p>
          <p>此处按变更时的业务归属统计，下线后仍保留流转次数。变更包含字典修订和字段规则的发布、撤销，按表去重。
            同一张表在两个目录中分别修订，会在两个目录各计一次。当前资产动态只看今天仍在线的表，按当前目录归集登记和修订凭证。</p>
        </details>
      </section>
      <section class="dc-card">
        <h2>分业务变动 <small>点选数字查看明细，期末另计转入减转出</small></h2>
        <div class="scroll" v-if="groups.length">
          <table class="matrix">
            <thead><tr><th>业务目录</th><th v-for="key in columns" :key="key">{{selections[key]}}</th></tr></thead>
            <tbody><tr v-for="g in groups" :key="g.code" :class="{chosen:g.code===selected.catalog}">
              <th><button class="link" @click="choose('events',g.code)">{{g.name}}</button></th>
              <td v-for="key in columns" :key="key">
                <button v-if="g[key]" class="link" :aria-label="g.name+' '+selections[key]+' '+g[key]"
                  :disabled="busy" @click="choose(key,g.code)">{{g[key]}}</button><span v-else>0</span>
              </td>
            </tr></tbody>
          </table>
        </div>
        <p v-else>所选期间没有已核验的在册或流转记录。</p>
      </section>
      <section class="dc-card" ref="list" tabindex="-1">
        <div class="row">
          <h2>{{business}} · {{selections[selected.kind]}} <small>共 {{data.total}} 条记录</small></h2>
          <div class="toolbar">
            <select aria-label="筛选业务" :value="selected.catalog||''" @change="choose(selected.kind,($event.target as HTMLSelectElement).value||undefined)">
              <option value="">全部业务</option><option v-for="g in groups" :key="g.code" :value="g.code">{{g.name}}</option>
            </select>
            <select aria-label="筛选记录" :value="selected.kind" @change="choose(($event.target as HTMLSelectElement).value as Filter,selected.catalog)">
              <option v-for="(name,key) in selections" :key="key" :value="key">{{name}}</option>
            </select>
          </div>
        </div>
        <div class="scroll" v-if="data.rows.length">
          <table>
            <thead><tr><th>版本时间</th><th>数据表</th><th>当时业务</th><th>登记事项</th><th>字段数</th><th>核查</th></tr></thead>
            <tbody><tr v-for="(r,i) in data.rows" :key="r.pointId||i" :class="{chosen:r.pointId===selected.pointId}">
              <td>{{timestamp(r.at)}}</td><td>{{r.bizName||'已下线'}}<small>{{r.tableName}}</small></td>
              <td>{{r.previous?r.previous+' → ':''}}{{r.catalog}}</td><td>{{r.action}}</td><td>{{r.fieldCount??'—'}}</td>
              <td><button v-if="r.pointId" class="link inspect" :disabled="busy" @click="inspect(r.pointId)">快照与影响</button>
                <small v-else>仅维护岗可查</small></td>
            </tr></tbody>
          </table>
        </div>
        <p v-else>无符合条件的记录。</p>
        <footer v-if="data.total>pageSize" class="toolbar">
          <button :disabled="busy||!selected.offset" @click="choose(selected.kind,selected.catalog,selected.offset-pageSize)">上一页</button>
          第 {{1+selected.offset/pageSize}} / {{Math.ceil(data.total/pageSize)}} 页
          <button :disabled="busy||selected.offset+pageSize>=data.total" @click="choose(selected.kind,selected.catalog,selected.offset+pageSize)">下一页</button>
        </footer>
      </section>
      <p v-if="opening" role="status">正在核对版本和下游关系…</p>
      <section v-if="detail" ref="panel" tabindex="-1" class="dc-card">
        <InventoryDiff :detail="detail" @close="clearPoint" @asset="emit('asset',$event)" @navigate="(s,r)=>emit('navigate',s,r)"/>
      </section>
    </template>
  </div>
</template>
<style scoped>
.history{display:grid;gap:14px;min-width:0;grid-template-columns:minmax(0,1fr);color:var(--dc-text)}
.history .dc-card{min-width:0;padding:20px;scroll-margin-top:90px}
.row,.toolbar{display:flex;align-items:center;gap:9px;flex-wrap:wrap}.row{justify-content:space-between}
.history button,.history select,.history input{font:inherit;background:#fff;color:inherit;border-radius:8px;border:1px solid var(--dc-border);padding:7px 12px}
.history button,summary{cursor:pointer}.history button.primary{color:white;background:var(--dc-primary)}
h2{font-size:17px;margin:0}p,small,.summary span,summary{color:var(--dc-text-2);font-size:13px;line-height:1.8}
small{font-weight:400;margin-left:8px}td small{display:block;margin:0}
.summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:14px 0}
.summary button{display:grid;text-align:left;gap:5px;padding:15px;background:#f6f9ff}
.summary b{font-size:26px;color:#164f9b}
.warning,.warn{color:#965407}.warning{padding:12px;background:#fffaeb;border-radius:8px}.good{color:#08725c}
.scroll{overflow:auto;margin-top:12px}.history table{border-collapse:collapse;width:100%;text-align:left;white-space:nowrap}
th,td{padding:9px;border-bottom:1px solid var(--dc-border)}thead{background:#f4f7fb;color:var(--dc-text-2)}
.matrix td,.matrix th:not(:first-child){text-align:right}
.matrix td span{color:var(--dc-text-3);padding:0 6px}
.history button.link{background:transparent;border:0;color:var(--dc-primary);padding:4px 6px}
.history button:disabled{cursor:default;opacity:.65}.history button:not(:disabled):hover,.chosen{background:#eaf3ff;color:#16478d}
footer{margin-top:14px;justify-content:flex-end}
@media(max-width:520px){.history .dc-card{padding:12px}.summary{grid-template-columns:repeat(2,minmax(0,1fr))}.summary button{padding:9px}.summary b{font-size:21px}}
</style>
