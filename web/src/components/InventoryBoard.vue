<script setup lang="ts">
import {computed,ref,onBeforeUnmount,onMounted} from 'vue'
import {Database,ChartNoAxesCombined,ListTree,BookOpenCheck} from 'lucide-vue-next'
import {assetReferences} from '@/api/assetReferences'
import {metricApi} from '@/api/metricLibrary'
import {today} from '@/api/scopedReports'
import type {AssetOverview} from '@/api/assetOverview'
import type {Section,NavigationRequest} from '@/api/portalNavigation'
import BoardRing from './BoardRing.vue'
import {usePageRecheck} from '@/composables/usePageRecheck'
const props=defineProps<{report:AssetOverview;metricsEnabled?:boolean}>()
const emit=defineEmits<{navigate:[page:Section,request:NavigationRequest]}>()
const measure=ref<'tables'|'fields'>('tables')
const counts=ref<Partial<Record<Section,number>>>({})
const period=today()
let pending:AbortController|undefined
function refresh(){
  pending?.abort()
  const {signal}=pending=new AbortController()
  counts.value={}
  function request(key:Section,promise:Promise<{total:number}>){
    promise.then(r=>{if(!signal.aborted)counts.value[key]=r.total}).catch(()=>{})
  }
  if(props.metricsEnabled)request('metrics',metricApi.list({period},0,1,signal))
  for(const key of ['codes','definitions'] as const)request(key,assetReferences.index(key,'',0,{period},undefined,signal))
}
onMounted(refresh)
usePageRecheck(refresh)
onBeforeUnmount(()=>pending?.abort())
const cells=computed(()=>props.report.matrix||[])
const layers=computed(()=>{
  const keys=new Set(cells.value.map(c=>c.layer))
  return [...new Set(['ODS','DIM','DWD','DWS','ADS','OLVER',...keys])].filter(k=>keys.has(k))
})
const grid=computed(()=>{
  const index=new Map<string,Map<string,number>>()
  for(const c of cells.value){
    if(!index.has(c.catalog))index.set(c.catalog,new Map())
    index.get(c.catalog)!.set(c.layer,c[measure.value])
  }
  return index
})
const max=computed(()=>cells.value.reduce((n,r)=>Math.max(n,r[measure.value]),1))
const totals=computed(()=>layers.value.map(key=>({key,name:key,count:cells.value.reduce((s,c)=>s+(key===c.layer?c[measure.value]:0),0)})))
const sum=(key:'tables'|'fields')=>props.report.catalogs.reduce((s,c)=>s+c[key],0)
const tiles=computed(()=>[
  {key:'assets',name:'数据集',icon:Database,n:sum('tables'),note:sum('fields').toLocaleString()+' 个字段'},
  {key:'metrics',name:'指标库',icon:ChartNoAxesCombined,n:counts.value.metrics,note:'当日生效指标'},
  {key:'codes',name:'码表',icon:ListTree,n:counts.value.codes,note:'字段引用码表'},
  {key:'definitions',name:'统计制度',icon:BookOpenCheck,n:counts.value.definitions,note:'当日报送引用制度'},
] as const)
function open(catalog?:string,listLayer?:string){emit('navigate','assets',{catalog,listLayer})}
</script>
<template>
  <div class="board">
    <div class="tiles">
      <button v-for="t in tiles" :key="t.key" @click="emit('navigate',t.key,t.key==='assets'?{}:{period})" :disabled="t.key==='metrics'&&!metricsEnabled">
        <span><component :is="t.icon"/>{{t.name}}</span><strong>{{t.n?.toLocaleString()??'—'}}</strong>
        <small>{{t.key==='metrics'&&!metricsEnabled?'未启用':t.note}}</small>
      </button>
    </div>
    <div class="plots">
      <section>
        <div class="sect"><h2>业务目录分布</h2>
          <div><button :aria-pressed="measure==='tables'" @click="measure='tables'">数据集</button>
          <button :aria-pressed="measure==='fields'" @click="measure='fields'">字段</button></div>
        </div>
        <div class="scroll">
          <table><thead><tr><th>业务目录</th><th v-for="l in layers" :key="l"><button @click="open(undefined,l)">{{l}}</button></th><th>合计</th></tr></thead>
            <tbody><tr v-for="g in report.catalogs" :key="g.code"><th><button @click="open(g.code)">{{g.name}}</button></th>
              <td v-for="l in layers" :key="l">
                <button v-if="grid.get(g.code)?.has(l)" :aria-label="g.name+' '+l+' '+grid.get(g.code)?.get(l)"
                  :style="{background:'rgba(50,117,244,'+(.07+.34*(grid.get(g.code)?.get(l)||0)/max)+')'}"
                  @click="open(g.code,l)">{{grid.get(g.code)?.get(l)}}</button>
                <span v-else>–</span>
              </td>
              <th><button @click="open(g.code)">{{g[measure]}}</button></th></tr></tbody>
          </table>
        </div>
        <small>点击单元格查看对应的数据集</small>
      </section>
      <section><div class="sect"><h2>数仓分层</h2><small>按{{measure==='tables'?'数据集':'字段'}}数量</small></div>
        <BoardRing :items="totals" label="合计" @pick="open(undefined,$event)"/>
      </section>
    </div>
  </div>
</template>
<style scoped src="../styles/asset-board.css"></style>
<style scoped>
.scroll{max-height:340px;overflow:auto;margin-bottom:12px}
table{width:100%;font-size:13px;white-space:nowrap;border-spacing:3px;text-align:center}
thead{background:#f6f9ff;position:sticky;top:0}
th:first-child{text-align:left}
table button{border:none;background:none;padding:9px 6px;min-width:42px;width:100%;border-radius:6px;text-align:inherit}
table button:hover{outline:1px solid #427cda;color:#1154c3}
</style>
