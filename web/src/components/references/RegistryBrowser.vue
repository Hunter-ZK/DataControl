<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {ArrowUpRight, CalendarDays, Files, ScrollText} from 'lucide-vue-next'
import {registryApi,pageSize,codeChanges,names,type RegistryRequest,type RegistryPage,
  type RecordDetail,type RegistryVersion} from '@/api/referenceRegistry'
import type {ReferenceMode} from '@/api/assetReferences'
import type {Section} from '@/api/portalNavigation'
import {today,reportError} from '@/api/scopedReports'
import {usePageRecheck} from '@/composables/usePageRecheck'
import CodeLookup from './CodeLookup.vue'

const props=defineProps<{kind:ReferenceMode;initial:RegistryRequest}>()
const emit=defineEmits<{navigate:[page:Section,request:RegistryRequest];remember:[request:RegistryRequest]}>()
const init=props.initial
const applied=ref({q:init.q||'',period:init.period||today(),asOf:init.asOf,kind:props.kind,
  domain:init.registryDomain||'',archive:!!init.registryArchive,departmentId:init.withinDept})
const draft=ref({...applied.value})
const list=ref<RegistryPage>(),row=ref<RecordDetail>()
const offset=ref(init.resumeOffset||0),fieldOffset=ref(init.registryFieldOffset||0)
const diffOnly=ref(!!init.registryMismatches)
const codeFilter=ref(''), busy=ref(false),error=ref('')
const changes=computed(()=>row.value?codeChanges(row.value.previousValues||[],row.value.spec.values):[])
const count=computed(()=>diffOnly.value?row.value?.bindings?.different:row.value?.bindings?.total)
let controller:AbortController|undefined
function state():RegistryRequest{
  const {q,period,asOf,departmentId,domain,archive}=applied.value
  return {q,period,asOf,withinDept:departmentId,registry:true,registryId:row.value?.id,registryDomain:domain,
    registryArchive:archive,resumeOffset:offset.value,registryMismatches:diffOnly.value,registryFieldOffset:fieldOffset.value}
}
function go(page:Section,request:RegistryRequest){
  emit('remember',state())
  emit('navigate',page,request)
}
function label(v:RegistryVersion){
  if(v.retirement)return '废止公告'
  if(v.active)return '当期有效'
  return v.validFrom>applied.value.period?'尚未生效':'其他版本'
}
async function load(start=0,id?:string,from=0,filter=false,refresh=true){
  controller?.abort()
  const signal=(controller=new AbortController()).signal
  row.value=undefined
  if(refresh)list.value=undefined
  codeFilter.value=''
  busy.value=true
  error.value=''
  try{
    const params={...applied.value}
    if(refresh){
      const page=await registryApi.list(params,start,signal)
      if(signal.aborted)return
      if(start&&!page.data.length)return void load(0,id,from,filter)
      list.value=page
      offset.value=start
    }
    const key=id||list.value?.data[0]?.id
    if(!key)return
    const result=await registryApi.detail(key,params,filter,from,signal)
    if(signal.aborted)return
    if(from && !result.bindings?.fields.length)return void load(start,key,0,filter,false)
    row.value=result
    diffOnly.value=filter
    fieldOffset.value=from
  }catch(cause){
    if(!signal.aborted){
      list.value=undefined
      error.value=reportError(cause)
    }
  }finally{if(!signal.aborted)busy.value=false}
}
function search(){
  applied.value={...draft.value,q:draft.value.q.trim()}
  void load()
}
function reset(){
  draft.value={...draft.value,q:'',departmentId:undefined,domain:'',archive:false,period:today(),asOf:undefined}
  search()
}
function recheck(){void load(offset.value,row.value?.id,fieldOffset.value,diffOnly.value)}
onMounted(()=>void load(offset.value,init.registryId,fieldOffset.value,diffOnly.value))
usePageRecheck(recheck)
onBeforeUnmount(()=>controller?.abort())
</script>

<template>
  <section class="registry-browser" :aria-label="names[kind]+'正式版本库'">
    <form class="dc-card query" @submit.prevent="search">
      <label><CalendarDays :size="15"/>适用日<input type="date" required v-model="draft.period"></label>
      <label class="wide">查找正式{{names[kind]}}
        <input type="search" v-model="draft.q" maxlength="128"
          :placeholder="kind==='codes'?'编号、名称、编码或含义':kind==='standards'?'编号、定义、类型或单位':'文号、标题、条号或条文'">
      </label>
      <label>业务分类<select v-model="draft.domain">
        <option value="">全部业务</option>
        <option v-for="domain in list?.domains" :key="domain">{{domain}}</option>
      </select></label>
      <label><input type="checkbox" v-model="draft.archive">包含旧版、待生效及废止记录</label>
      <button class="primary" :disabled="busy">查询版本</button>
      <button type="button" @click="reset">清除条件</button>
    </form>
    <p class="note">已发布版本按 {{applied.period}} 匹配，失效日当天起不可用。新版或废止公告生效后，旧版不再适用。
      <span v-if="applied.departmentId">当前限来源部门，清除条件可查看全部授权部门。</span>
      <span v-if="applied.asOf">历史回看截至 {{new Date(applied.asOf).toLocaleString('zh-CN')}}，仅供核对。</span>
    </p>
    <p v-if="error" role="alert">{{error}} <button @click="search">重新查询</button></p>
    <p v-if="busy" role="status">正在核对授权与正式版本…</p>
    <div v-else-if="list && (row||list.total)" class="layout">
      <aside class="dc-card">
        <header><b>正式{{names[kind]}}</b><span>共 {{list.total}} {{applied.archive?'个版本':'项'}}</span></header>
        <button v-for="v in list.data" :key="v.id" class="record" :aria-pressed="row?.id===v.id"
          @click="load(offset,v.id,0,false,false)">
          <b>{{v.name}}</b><span>{{v.code}} · v{{v.version}} · {{label(v)}}</span>
          <small>{{v.department}} · {{v.domain}}</small>
        </button>
        <footer v-if="offset || list.total>pageSize">
          <button :disabled="!offset" @click="load(offset-pageSize)">上一页</button>
          <button :disabled="offset+pageSize>=list.total" @click="load(offset+pageSize)">下一页</button>
        </footer>
      </aside>
      <article v-if="row" class="dc-card" aria-label="正式版本详情">
        <header><div><small>{{row.department}} · {{row.domain}}</small>
          <h2>{{row.name}} <small>{{row.code}} · v{{row.version}}</small></h2></div>
          <span :class="row.active?'tag':'warn'">{{label(row)}}</span>
        </header>
        <p class="definition">{{row.spec.definition}}</p>
        <dl>
          <dt>文件依据</dt><dd>{{row.spec.source}}</dd>
          <dt>适用范围</dt><dd>{{row.spec.scope}}</dd>
          <dt>{{row.retirement?'废止日':'生效日'}}</dt><dd>{{row.validFrom}}
            <template v-if="row.validTo"> 至 {{row.validTo}} 前</template> · 发布于 {{new Date(row.publishedAt).toLocaleString('zh-CN')}}</dd>
          <template v-if="row.spec.reason"><dt>变更说明</dt><dd>{{row.spec.reason}}</dd></template>
        </dl>
        <details class="history">
          <summary>版本沿革（{{row.versions.length}}）</summary>
          <button v-for="v in row.versions" :key="v.id" :aria-pressed="v.id===row.id" @click="load(offset,v.id,0,false,false)">
            v{{v.version}} · {{v.validFrom}} · {{label(v)}}
          </button>
        </details>
        <p v-if="!row.active" class="warn">此版本在所选适用日不可直接引用。历史对照不代表当期规则。</p>
        <template v-if="!row.retirement">
          <section v-if="kind==='standards'">
            <h3><ScrollText :size="17"/>字段要求</h3>
            <dl>
              <dt>字段类型</dt><dd>{{row.spec.dataType}}</dd>
              <dt>计量单位</dt><dd>{{row.spec.unit||'未规定'}}</dd>
              <dt>取值码表</dt><dd>
                <button v-if="row.dictionaryId" @click="go('codes',{registry:true,registryId:row.dictionaryId,
                  q:row.spec.codeTable,period:applied.period,asOf:applied.asOf,withinDept:row.departmentId})">
                  {{row.spec.codeTable}} · 查当期版本 <ArrowUpRight :size="14"/></button>
                <span v-else-if="row.spec.codeTable" class="warn">{{row.spec.codeTable}} 当期没有可见的有效版本</span>
                <span v-else>未规定</span>
              </dd>
            </dl>
          </section>
          <section v-if="kind==='codes'">
            <CodeLookup :items="row.spec.values" :query="codeFilter" official @update="codeFilter=$event"/>
            <details v-if="row.previousVersion" class="history" open>
              <summary>与 v{{row.previousVersion}} 对比 · {{changes.length}} 项变化</summary>
              <p v-for="c in changes" :key="c.value"><b>{{c.action}} · {{c.value}}</b>　{{c.from||'—'}} → {{c.to||'—'}}</p>
            </details>
          </section>
          <section v-if="kind==='definitions'">
            <h3><Files :size="17"/>条款与报送表项</h3>
            <p class="note">按已登记的报表和表项编号定位，仅展示本部门当期可见版本。条文有变动时请重新核对。</p>
            <div v-for="clause in row.spec.clauses" :key="clause.number" class="clause">
              <b>{{clause.number}}</b>　{{clause.text}}
              <button v-for="item in row.reports?.filter(i=>i.number===clause.number)" :key="item.itemId"
                @click="go('reports',{period:applied.period,asOf:applied.asOf,itemId:item.itemId,itemVersionId:item.versionId,
                  originVersionId:item.versionId,originItemId:item.itemId,originDatasetId:item.datasetId})">
                {{item.topic}} · {{item.reportCode}} / {{item.itemCode}} · {{item.position}} · {{item.name}} v{{item.version}}
                <span :class="{'warn':!item.citationMatches||item.underReview}">{{item.underReview?'正在核定':item.citationMatches?'摘录一致':'来源或摘录有差异'}}</span>
                <ArrowUpRight :size="15"/>
              </button>
            </div>
            <p v-if="!row.reports?.length" class="note">本版本暂无当期可查看的关联表项。</p>
          </section>
          <section v-if="row.bindings" aria-label="标准应用与码表引用">
            <h3>{{kind==='standards'?'落标核对':'引用范围'}} · {{row.bindings.total}} 个当前字段</h3>
            <template v-if="kind==='standards'">
              <p class="note">按同部门、同标准编号核对当前字段的类型、单位和码表编号。仅检查明确规定的属性，未检验实际取值和业务语义。</p>
              <label><input type="checkbox" :checked="diffOnly" @change="load(offset,row.id,0,!diffOnly,false)">
                仅看登记不符（{{row.bindings.different}}）</label>
            </template>
            <div v-for="f in row.bindings.fields" :key="f.columnId" class="field">
              <button @click="go('assets',{assetId:f.datasetId,fieldId:f.columnId,detailTab:'columns',period:applied.period,asOf:applied.asOf})">
                {{f.bizName}} · {{f.cnName||f.columnName}} <ArrowUpRight :size="15"/></button>
              <small>{{f.tableName}}.{{f.columnName}} · {{[f.dataType,f.unit,f.codeTable].filter(Boolean).join(' · ')}}</small>
              <span v-for="d in f.differences" :key="d.attribute" class="warn">{{d.attribute}}要求 {{d.expected}}，登记为 {{d.actual||'未填写'}}</span>
            </div>
            <footer v-if="fieldOffset || (count||0)>pageSize">
              <button :disabled="!fieldOffset" @click="load(offset,row.id,fieldOffset-pageSize,diffOnly,false)">前一页字段</button>
              <button :disabled="fieldOffset+pageSize>=(count||0)" @click="load(offset,row.id,fieldOffset+pageSize,diffOnly,false)">后一页字段</button>
            </footer>
          </section>
        </template>
      </article>
    </div>
    <p v-else-if="list" class="dc-card empty">未查到对应正式版本。可切换到历史记录、调整适用日或查看现有引用。</p>
  </section>
</template>
<style scoped>
.registry-browser{color:var(--dc-text-2);font-size:14px;overflow-wrap:anywhere;line-height:1.65}
.query,label,header,footer,button,h3{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.query{padding:16px;gap:14px}
.wide{flex:1 1 300px}.wide input{flex:1;min-width:140px}
input,select{max-width:100%;padding:7px 9px;border:1px solid var(--dc-border-strong);border-radius:7px;color:inherit;background:white;font:inherit}
input[type=checkbox]{accent-color:var(--dc-primary)}
button,summary{font:inherit;font-weight:600;color:var(--dc-primary-strong);cursor:pointer;background:none;border:0;text-align:left;padding:3px 0}
button:disabled{opacity:.5;cursor:default}
.primary{background:var(--dc-primary);color:white;padding:7px 16px;border-radius:8px}
.note,small{font-size:13px;color:var(--dc-text-3);font-weight:400}
[role=alert],.warn{color:#945000}
.layout{display:grid;grid-template-columns:minmax(220px,28%) minmax(0,1fr);gap:16px;align-items:start}
aside{max-height:68vh;overflow:auto}
article,aside,.empty{padding:18px 20px}
header,footer{justify-content:space-between}
.record,.field{border-top:1px solid var(--dc-border);display:grid;gap:2px;padding:11px 7px;width:100%}
.record{font-weight:400;color:inherit;font-size:13px}
.record b{font-size:15px;color:var(--dc-text)}
.record:first-of-type{margin-top:12px}
.record:hover,button[aria-pressed=true],.definition{background:#eff5ff;color:var(--dc-primary-strong)}
.tag{color:#126354;background:#e6f7f1;padding:4px 10px;border-radius:7px}
h2,h3{color:var(--dc-text);margin:0;font-size:18px}
h3{font-size:16px;margin:15px 0 6px}
.definition,.history{padding:12px;border-radius:8px;white-space:pre-wrap}
.history{background:#f7f9fc;margin:9px 0;max-height:300px;overflow:auto}
.history button{padding:6px;width:100%}
.clause{border-top:1px solid var(--dc-border);padding:12px 0;white-space:pre-wrap}
dl{display:grid;grid-template-columns:80px 1fr;gap:5px 12px}
dd{margin:0;color:var(--dc-text);white-space:pre-wrap}
footer{padding-top:12px}
@media(max-width:800px){.layout{grid-template-columns:1fr}aside{max-height:300px}}
</style>
