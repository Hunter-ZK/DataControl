<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowRight, ChevronRight, Search, Columns3 } from 'lucide-vue-next'
import AssetIcon from './AssetIcon.vue'
import { http, type ScopedDataset } from '@/api/client'
import { today, type Report } from '@/api/scopedReports'
import { behaviors, type Metric } from '@/api/metricLibrary'
import type { ReferenceSummary, ReferenceMode } from '@/api/assetReferences'
import type { RegistryRequest, RecordSummary } from '@/api/referenceRegistry'
import type { NavigationRequest, Section } from '@/api/portalNavigation'
import { usePageRecheck } from '@/composables/usePageRecheck'

const props=defineProps<{initial:NavigationRequest; metricsEnabled:boolean}>()
const emit=defineEmits<{navigate:[page:Section, request:NavigationRequest];remember:[request:NavigationRequest]}>()
const groups = {
  metrics:{label:'指标',icon:'METRIC',hint:'核对时间口径、统计单位和复用条件',endpoint:'metrics'},
  reports:{label:'报表项',icon:'REFERENCE',hint:'定位报表、单元格和当期填报依据',endpoint:'reports/items'},
  assets:{label:'表与字段',icon:'TABLE',hint:'按业务目录和分层找表，查看字段及血缘',endpoint:'datasets'},
  definitions:{label:'统计制度',icon:'STAT_SYSTEM',hint:'从制度条款追溯报表和表项',endpoint:'references/definitions'},
  standards:{label:'数据标准',icon:'STANDARD',hint:'核对同一标准在不同字段上的使用差异',endpoint:'references/standards'},
  codes:{label:'码表',icon:'CODE_TABLE',hint:'从代码或含义查找码表和引用字段',endpoint:'references/codes'},
}
type Kind=keyof typeof groups
type Entry={id:string;name:string;description:string;target:NavigationRequest;fields?:ScopedDataset['matchedFields']}
type Result={total:number;rows:Entry[];failed?:boolean;official?:{data:RecordSummary[];total:number}}
const available=computed(()=>(Object.keys(groups) as Kind[]).filter(k=>k!=='metrics'||props.metricsEnabled))
const draft=ref((props.initial.q||'').trim().slice(0,128))
const day=ref(props.initial.period || today())
const input=ref<HTMLInputElement>()
const query=ref(''), period=ref(day.value)
const results=ref<Partial<Record<Kind,Result>>>({})
const pending=computed(()=>!!query.value && available.value.some(k=>!results.value[k]))
const matches=computed(()=>available.value.filter(k=>results.value[k]?.rows.length || results.value[k]?.official?.total))
const prompt=ref('')
let current:AbortController|undefined

function reference(kind:ReferenceMode, row:ReferenceSummary & {valueMatches?:number}):Entry {
  const policy=kind==='definitions'
  const detail=policy ? [row.department,row.reports+' 张报表',row.clauses+' 条依据',row.bindings+' 个表项']
    : [row.department,row.name && '引用字段 · '+row.name,row.tables+' 张表',row.bindings+' 个字段',
       row.valueMatches ? row.valueMatches+' 个匹配码值' : '']
  return {id:row.departmentId+'|'+row.key,name:row.key,description:detail.filter(Boolean).join(' · '),
    target:{q:query.value,withinDept:row.departmentId,referenceKey:row.key,referenceDept:row.departmentId}}
}

async function fetchGroup(kind:Kind, signal:AbortSignal) {
  // Only scoped endpoints. Each type has its own authorization, relevance and count.
  const dated=kind==='metrics'||kind==='reports'||kind==='definitions'
  const params={q:query.value,limit:4,...(groups[kind].endpoint.startsWith('references/')?{registryPeriod:period.value}:{}),...(dated?{period:period.value}:{})}
  const load=async <T,>(map:(r:T)=>Entry)=>{
    const {data}=await http.get<{total:number;data:T[];official?:Result['official']}>('/scoped/'+groups[kind].endpoint,{params,signal})
    if(!signal.aborted)results.value[kind]={total:data.total,rows:data.data.map(map),official:data.official}
  }
  try {
    switch(kind) {
      case 'assets':
        return await load<ScopedDataset>(r=>({id:r.assetId,name:r.bizName||r.tableName,
          description:[r.tableName,r.layerCode].filter(Boolean).join(' · '),fields:r.matchedFields,target:{assetId:r.assetId}}))
      case 'reports':
        return await load<Report>(r=>({id:r.itemId,name:r.name,description:[r.reportName,r.reportCode,r.position,r.unit,
          r.underReview?'有争议':''].filter(Boolean).join(' · '),target:{itemId:r.itemId,itemVersionId:r.versionId}}))
      case 'metrics':
        return await load<Metric>(r=>({id:r.id,name:r.name,description:[r.code,r.systemName,r.geography,behaviors[r.timeBehavior],
          r.unit].filter(Boolean).join(' · '),target:{metricId:r.id}}))
      default:
        return await load<ReferenceSummary>(r=>reference(kind,r))
    }
  } catch {
    if(!signal.aborted)results.value[kind]={total:0,rows:[],failed:true}
  }
}
function refresh(){
  current?.abort()
  results.value={}
  if(!query.value)return
  const controller=current=new AbortController()
  for(const k of available.value)void fetchGroup(k,controller.signal)
}
function apply(){
  if(!day.value){prompt.value='请选择统计日。';return}
  if(new Set(draft.value.trim().toLowerCase().split(/\s+/)).size>8){prompt.value='请将关键词减少到 8 个以内。';return}
  prompt.value=''
  query.value=draft.value.trim()
  period.value=day.value
  emit('remember',{q:query.value,period:period.value})
  refresh()
}
function formal(kind:Kind,row?:RecordSummary){
  const request:RegistryRequest={registry:true,q:query.value,period:period.value,registryId:row?.id}
  emit('navigate',kind,request)
}
function open(kind:Kind, target?:NavigationRequest) {
  if(!target && results.value[kind]?.official?.total && !results.value[kind]?.total)return formal(kind)
  const listing=kind==='assets'&&!!query.value&&!target
  const request=target || {q:query.value,tableResults:listing,reportView:kind==='reports'?'items':undefined}
  emit('navigate',listing?'search':kind,{...request,period:period.value})
}
onMounted(()=>{apply();if(!query.value)input.value?.focus()})
watch(()=>props.metricsEnabled,refresh)
usePageRecheck(refresh)
onBeforeUnmount(()=>current?.abort())
</script>
<template>
  <div class="dc-page dc-container discovery">
    <header class="dc-page-head"><div>
      <h1 class="dc-title">全局检索</h1>
      <p class="dc-subtitle">按统计日查当期口径与制度。正式版本按统计日匹配，表与字段引用按当前授权展示。</p>
    </div></header>
    <form role="search" @submit.prevent="apply">
      <label><Search :size="19"/><input type="search" ref="input" v-model="draft" maxlength="128"
        aria-label="跨类型关键词" placeholder="输入业务名称、字段、报表编号或码值"/></label>
      <label>统计日 <input aria-label="统计日" type="date" v-model="day" required min="1000-01-01" max="9999-12-31"/></label>
      <button class="primary" type="submit">检索 <ArrowRight :size="16"/></button>
    </form>
    <p v-if="prompt" role="alert">{{prompt}}</p>
    <section class="browse" v-if="!query" aria-label="按业务目的浏览">
      <button v-for="k in available" :key="k" @click="open(k)">
        <AssetIcon :type="groups[k].icon"/><span><b>{{groups[k].label}}</b>{{groups[k].hint}}</span>
        <ChevronRight :size="16"/></button>
    </section>
    <template v-else>
      <div class="results-meta" role="status">
        <b>“{{query}}” · {{period}}</b>
        <span v-if="pending">正在检索…</span>
        <span v-else>{{matches.length?'按类型展示前 4 项，点击各组标题查看全部。':'已返回的类型中未找到匹配项。'}}</span>
        <span v-if="day!==period || draft.trim()!==query">筛选已修改，重新检索后生效。</span>
      </div>
      <div class="facets" aria-label="各类型检索情况">
        <button v-for="k in available" :key="k" :disabled="!results[k] || (!results[k]?.failed && !results[k]?.total && !results[k]?.official?.total)"
          @click="results[k]?.failed ? refresh() : open(k)">{{groups[k].label}}
          <b>{{results[k]?.failed?'暂不可用 · 重试':results[k]?.total??'…'}}<template v-if="results[k]?.official?.total"> 引用 / {{results[k]?.official?.total}} 正式</template></b></button>
      </div>
      <div class="columns">
        <section v-for="k in matches" :key="k" class="dc-card block" :aria-label="groups[k].label">
          <button class="group" @click="open(k)"><AssetIcon :type="groups[k].icon" :size="17"/>
            <h2>{{groups[k].label}}</h2><span v-if="results[k]?.official?.total">{{results[k]?.total?'查看引用 '+results[k]?.total:'查看正式版本'}}</span>
            <span v-else>查看全部 {{results[k]?.total}}</span><ArrowRight :size="15"/></button>
          <div v-if="results[k]?.official?.total" class="formal">
            <button @click="formal(k)">正式版本 · 共 {{results[k]?.official?.total}} 项 <ArrowRight :size="14"/></button>
            <button v-for="v in results[k]?.official?.data" :key="v.id" @click="formal(k,v)">{{v.name}} · {{v.code}} v{{v.version}} · {{v.department}}</button>
          </div>
          <article v-for="r in results[k]?.rows" :key="r.id">
            <button class="entry" @click="open(k,r.target)">
              <span><b>{{r.name}}</b>{{r.description}}</span><ChevronRight :size="16"/></button>
            <div class="fields" v-if="r.fields?.length">
              <button v-for="f in r.fields" :key="f.assetId" @click="open('assets',{...r.target,fieldId:f.assetId,detailTab:'columns'})">
                <Columns3 :size="13"/>{{f.cnName}} <code>{{f.columnName}}</code>
              </button>
            </div>
          </article>
        </section>
      </div>
    </template>
  </div>
</template>
<style scoped>
.discovery{padding-bottom:44px}
button,label,form,.facets,.results-meta,.fields{display:flex;align-items:center;gap:9px}
button{font:inherit;cursor:pointer;color:inherit;text-align:left;background:none;border:0;padding:0}
button:disabled{cursor:default;color:var(--dc-text-3)}
form{background:white;border:1px solid #cfdef4;border-radius:13px;padding:8px 10px;box-shadow:0 4px 12px #163b7610;flex-wrap:wrap}
label{font-size:14px;color:var(--dc-text-2);padding:0 10px}
label:first-child{flex:1 1 270px}
input{font:inherit;min-width:0;border:0;background:transparent;color:var(--dc-text);padding:9px 0}
input[type=search]{flex:1;font-size:16px}
.primary{background:var(--dc-primary);color:white;padding:11px 22px;border-radius:9px;font-weight:650}
.results-meta{flex-wrap:wrap;font-size:13px;color:var(--dc-text-2);margin:22px 0 12px;overflow-wrap:anywhere}
.facets,.fields{flex-wrap:wrap}
.facets button,.fields button{font-size:13px;padding:6px 11px;border-radius:7px;background:white;border:1px solid var(--dc-border)}
.facets b,.group,.fields button{color:var(--dc-primary-strong)}
.facets button:disabled b{color:inherit}
.browse,.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-top:18px;align-items:start}
.browse button{background:#fff;border:1px solid var(--dc-border);padding:19px;border-radius:12px;gap:17px}
.block{min-width:0;padding:14px 20px 8px}
.group,.entry{width:100%}
.group{font-size:13px;padding:0 0 12px}
.group span{margin-left:auto}
.group h2{font-size:17px;margin:0;color:var(--dc-text)}
article{border-top:1px solid var(--dc-border)}
.entry{padding:12px 0}
.browse button>span:nth-child(2),.entry span{display:grid;flex:1;font-size:13px;color:var(--dc-text-2);gap:4px;overflow-wrap:anywhere}
.browse b,.entry b{font-size:15px;color:var(--dc-text)}
.fields{margin:-4px 0 12px}
.fields button{font-size:12px;background:#f2f7ff;padding:4px 7px;flex-wrap:wrap;overflow-wrap:anywhere}
button:not(:disabled):hover b,.group:hover h2,.browse button:hover b{color:var(--dc-primary)}
.fields button:hover,.facets button:not(:disabled):hover,.browse button:hover{border-color:var(--dc-primary)}
svg{flex-shrink:0}
@media(max-width:900px){.columns,.browse{grid-template-columns:1fr}form label:first-child{flex-basis:100%}}
.formal{display:grid;gap:7px;background:#f4f8ff;border-radius:8px;padding:12px 14px;margin-bottom:8px}
.formal button{font-size:13px;color:var(--dc-primary-strong);overflow-wrap:anywhere}
.formal button:first-child{font-weight:600}
</style>
