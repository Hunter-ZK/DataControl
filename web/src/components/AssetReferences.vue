<template>
  <div class="dc-page dc-container references" :class="mode">
    <header class="dc-page-head">
      <div>
        <span class="dc-eyebrow">{{ labels.section }}</span>
        <h1 class="dc-title">{{ labels.title }}</h1>
        <p class="dc-subtitle">{{ labels.hint }}</p>
      </div>
      <div class="versions" role="group" aria-label="查阅范围">
        <button type="button" :aria-pressed="!initial.registry" @click="switchScope(false)">{{policies?'报送引用':'字段引用'}}</button>
        <button type="button" :aria-pressed="!!initial.registry" @click="switchScope(true)">正式版本库</button>
      </div>
    </header>
    <RegistryBrowser v-if="initial.registry" :kind="mode" :initial="initial"
      @navigate="(page,target)=>emit('navigate',page,target)" @remember="value=>emit('remember',value)"/>
    <template v-else>
    <form class="dc-card filter" role="search" :aria-label="labels.title" @submit.prevent="search">
      <label v-if="policies" class="date">统计日期<input type="date" v-model="period" required></label>
      <label class="keyword">{{ labels.query }}
        <span><Search :size="17"/><input v-model="term" type="search" :placeholder="labels.placeholder" maxlength="128"></span>
      </label>
      <el-button type="primary" native-type="submit" :loading="busy">检索</el-button>
      <el-button @click="reset">重置</el-button>
      <div class="directory-options" role="group" aria-label="目录筛选">
        <label v-if="!policies">使用业务
          <select v-model="domain" @change="load(0)">
            <option value="">全部业务</option>
            <option v-for="d in catalog?.domains" :key="d.code" :value="d.code">{{d.name}}</option>
          </select>
        </label>
        <label v-if="mode==='standards'">字段特征
          <select v-model="feature" @change="load(0)">
            <option value="">全部特征</option>
            <option value="measured">登记了计量单位</option>
            <option value="coded">绑定了码表</option>
            <option value="temporal">日期与时间类型</option>
          </select>
        </label>
        <label>目录排序
          <select v-model="sort" @change="load(0)">
            <option value="default">默认排序</option>
            <option value="bindings">引用量从高到低</option>
            <option value="coverage">{{ policies ? '覆盖报表最多' : '覆盖数据表最多' }}</option>
          </select>
        </label>
        <label><input type="checkbox" v-model="reusedOnly" @change="load(0)">{{ policies ? '仅看多张报表引用' : '仅看多表复用' }}</label>
        <label v-if="mode==='standards'"><input type="checkbox" v-model="differencesOnly" @change="load(0)">仅看存在差异的标准</label>
      </div>
      <p v-if="!policies" class="basis">业务分类取自引用字段所在表的业务目录。同一编号可跨业务使用，详情保留该部门所有可见引用。</p>
      <div v-if="policies" class="history">
        <label><input type="checkbox" v-model="history"> 按当时已知的资料回看</label>
        <label v-if="history">记录截止时间<input v-model="recorded" type="datetime-local" required></label>
        <span>依据统计日生效且有权查看的已发布表项归集</span>
      </div>
    </form>
    <TemporaryCodebook v-if="mode==='codes'" :book="fields ? selected : undefined"
      :verifying="busy || (!!selected && loading)"/>
    <div v-if="error" class="dc-card message" role="alert">{{ error }} <el-button link type="primary" @click="search">重新检索</el-button></div>
    <div v-else-if="busy" class="dc-card dc-empty" role="status">正在读取{{ labels.title }}…</div>
    <div v-else-if="!catalog?.data.length" class="dc-card dc-empty">
      <component :is="labels.icon" :size="30"/>
      <p v-if="reusedOnly || differencesOnly || domain || feature">当前范围内未找到符合筛选条件的{{ labels.title }}。请调整目录筛选或关键词。</p>
      <p v-else>当前可见范围内未找到{{ labels.title }}。{{ policies?'请核对统计日期或关键词。':'请核对已授权字段是否登记了相应编号。' }}</p>
      <el-button @click="reset">重置检索</el-button>
    </div>
    <div v-else class="workspace">
      <section class="dc-card directory" :aria-label="labels.directory">
        <header><h2>{{ labels.directory }}</h2><span>{{ catalog.total }} 项</span></header>
        <div class="entries">
          <button v-for="row in catalog.data" :key="row.departmentId+'|'+row.key" :aria-pressed="same(row)"
            :class="{chosen:same(row)}" @click="open(row)">
            <component :is="labels.icon" :size="17"/>
            <span>
              <template v-if="policies">
                <b>{{ row.key }}</b>
                <span v-if="row.topics">{{ row.topicName || row.topics+' 个专题' }}</span>
                <span>{{ row.clauses }} 条摘录 · {{ row.reports }} 张报表 · {{ row.bindings }} 个表项</span>
              </template>
              <template v-else>
                <b>{{ row.name || row.key }}</b>
                <span>{{ row.name ? row.key : row.names+' 种字段名称' }}</span>
                <span v-if="mode==='codes'">{{row.valueCount ? row.valueCount+' 个码值':'暂无码值明细'}} · {{row.bindings}} 个引用字段</span>
                <span v-else>{{ row.domainName || (row.domains ? row.domains+' 个业务目录' : row.tables+' 张表') }} · {{row.bindings}} 个引用字段</span>
                <small v-if="mode==='codes' && row.valueMatches" class="matched">{{row.valueMatches}} 个码值或含义匹配</small>
                <small v-if="mode==='standards' && differences(row).length" class="difference">
                  {{ differences(row).join('、') }}差异
                </small>
              </template>
              <small>{{ row.department }}</small>
            </span>
            <ChevronRight :size="15"/>
          </button>
        </div>
        <footer v-if="offset || catalog.nextOffset!==null" class="pager">
          <button :disabled="!offset" @click="load(Math.max(0,offset-30))">上一页</button>
          <span>{{ offset + 1 }}–{{ offset+catalog.data.length }}</span>
          <button :disabled="catalog.nextOffset===null" @click="catalog.nextOffset !== null && load(catalog.nextOffset)">下一页</button>
        </footer>
      </section>
      <section v-if="selected" class="dc-card detail" ref="detail" tabindex="-1" :aria-label="labels.title+'详情'">
        <div class="caption">
          <span class="dc-chip"><component :is="labels.icon" :size="15"/>{{ labels.kind }}</span>
          <span>{{ selected.department }}</span>
          <button class="link" @click="lookupOfficial">{{policies?'查正式制度与条款':mode==='codes'?'查正式码值与版本差异':'查正式标准与落标情况'}} <ArrowUpRight :size="14"/></button>
          <CorrectionForm v-if="!policies && !applied.asOf" :name="selected.key"
            :target="{kind:mode==='standards'?'standard':'code',targetId:selected.key,departmentId:selected.departmentId}"/>
          <span v-if="policies">统计日 {{ applied.period }}</span>
          <span v-if="policies && applied.asOf" class="warning">截至 {{ new Date(applied.asOf).toLocaleString('zh-CN') }} · 历史回看</span>
        </div>
        <h2>{{ selected.key }}</h2>
        <p v-if="policies" class="summary">{{ selected.clauses }} 条摘录 · <template v-if="selected.topics">{{selected.topics}} 个报送专题 · </template>{{ selected.reports }} 张报表 · {{ selected.bindings }} 个表项</p>
        <p v-else class="summary">
          {{ selected.name?'绑定字段名为「'+selected.name+'」':selected.names+' 种绑定字段名称' }}
          <template v-if="selected.domains"> · {{ selected.domainName || selected.domains+' 个业务目录' }}</template>
          · {{ selected.tables }} 张表 · {{ selected.bindings }} 个引用字段
        </p>

        <PolicyMap v-if="mode==='definitions'" :page="clauses" :layout="layout" @change="changeLayout"
          @open="openReport" @topic="openTopic"/>
        <template v-else>
          <CodeLookup v-if="mode==='codes' && fields" :key="selected.departmentId+'|'+selected.key" :items="fields.values" :query="valueTerm" :official="fields.officialValues" @update="valueTerm=$event"/>
          <div v-if="mode==='standards' && differences(selected).length" class="warning">
            <TriangleAlert :size="16"/>同一编号下的{{ differences(selected).join('、') }}存在差异，请核对适用范围。
          </div>
          <FieldProfile v-if="fields?.profile" :profile="fields.profile" :kind="mode" :focus="focus" @choose="filterVariant"/>
          <form class="lookup" @submit.prevent="filterFields">
            <h3>引用字段 <small v-if="fields">· {{fields.total}} 项</small></h3>
            <input v-model="bindingDraft" type="search" aria-label="筛选绑定字段" placeholder="表名、字段名、关联编号" maxlength="128">
            <el-button native-type="submit" :disabled="loading">筛选</el-button>
            <el-button v-if="bindingTerm" link type="primary" @click="bindingDraft='';filterFields()">清除</el-button>
          </form>
          <div v-if="fields?.data.length" class="field-list">
            <article v-for="item in fields.data" :key="item.columnId">
              <div>
                <button class="link field" @click="openField(item)">
                  <b>{{ item.cnName || item.columnName }}</b>
                  <code v-if="item.cnName">{{ item.columnName }}</code>
                  <ArrowUpRight :size="15"/>
                </button>
                <span class="type">{{ item.dataType }}{{ item.unit?' · '+item.unit:'' }}</span>
              </div>
              <p>{{ item.description || '该字段暂无说明。' }}</p>
              <div class="source">
                <span v-if="item.domainName">{{item.domainName}}</span>
                <button class="table-link" @click="openTable(item)"><Database :size="14"/>{{ item.bizName }} · {{ item.tableName }}</button>
                <button v-if="mode==='standards' && item.codeTableNo" class="link" @click="cross('codes',item.codeTableNo)">码表 {{ item.codeTableNo }} <ArrowUpRight :size="13"/></button>
                <button v-if="mode==='codes' && item.standardNo" class="link" @click="cross('standards',item.standardNo)">标准 {{ item.standardNo }} <ArrowUpRight :size="13"/></button>
              </div>
            </article>
          </div>
          <p v-else-if="fields" class="dc-empty">没有匹配的绑定字段，请调整筛选。</p>
        </template>
        <p v-if="loading" class="dc-empty" role="status">正在核对{{ policies?'引用条款':'绑定字段' }}…</p>
        <footer v-if="page && (detailOffset || page.nextOffset!==null)" class="pager">
          <button :disabled="!detailOffset" @click="loadDetail(Math.max(0,detailOffset-25),true)">上一页</button>
          <span>第 {{ detailOffset+1 }}–{{ detailOffset+page.data.length }} 项 · 共 {{ page.total }} 项</span>
          <button :disabled="page.nextOffset===null" @click="page.nextOffset !== null && loadDetail(page.nextOffset,true)">下一页</button>
        </footer>
      </section>
    </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import CorrectionForm from '@/components/CorrectionForm.vue'
import RegistryBrowser from './references/RegistryBrowser.vue'
import type {RegistryRequest} from '@/api/referenceRegistry'
import CodeLookup from './references/CodeLookup.vue'
import TemporaryCodebook from './references/TemporaryCodebook.vue'
import FieldProfile from './references/FieldProfile.vue'
import PolicyMap from './references/PolicyMap.vue'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowUpRight, BookOpenCheck, ChevronRight, Database, ListTree, Search, ShieldCheck, TriangleAlert } from 'lucide-vue-next'
import { assetReferences, type BindingPage, type DictionaryMode, type FieldBinding, type PolicyItem, type PolicyView, type Feature, type Focus, type Directory,
  type ReferenceMode, type ReferencePage, type ReferenceSort, type ReferenceSummary } from '@/api/assetReferences'
import type { Section } from '@/api/portalNavigation'
import { isUnavailable, reportError, today } from '@/api/scopedReports'

type Request = RegistryRequest & {
  referenceFeature?: Feature
  referenceDomain?: string
  referenceFocus?: Focus
  referenceLayout?: PolicyView
  bindingFilter?: string
  codeFilter?: string
  referenceOffset?: number
  referenceSort?: ReferenceSort
  referenceReused?: boolean
  referenceDifferences?: boolean
}
const props = defineProps<{mode: ReferenceMode; initial: Request}>()
const emit = defineEmits<{navigate:[page:Section,context:Request];remember:[context:Request]}>()
const policies = computed(()=>props.mode==='definitions')
const labels = computed(()=>({
  standards:{section:'DATA STANDARDS',title:'数据标准',kind:'标准编号',icon:ShieldCheck,
    hint:'核对同一标准编号在不同业务中的定义、类型、单位和取值范围。',query:'查找标准',placeholder:'标准编号、中文字段名、表名',directory:'标准目录'},
  codes:{section:'CODE TABLES',title:'码表',kind:'码表编号',icon:ListTree,
    hint:'输入编码查含义，或从含义反查编码，再核对哪些字段共用同一码表。',query:'查找码表',placeholder:'码值、含义、码表编号、字段或表名',directory:'码表目录'},
  definitions:{section:'STATISTICAL POLICIES',title:'统计制度',kind:'制度依据',icon:BookOpenCheck,
    hint:'从制度依据追踪报送专题、报表和具体表项，按统计日期查证适用条款。',query:'查找制度',placeholder:'制度名称、条款、专题、报表或表项',directory:'制度目录'},
})[props.mode])

const term=ref(props.initial.q || ''), period=ref(props.initial.period || today())
const history=ref(Boolean(props.initial.asOf))
const domain=ref(props.initial.referenceDomain || '')
const feature=ref<Feature|''>(props.initial.referenceFeature || '')
const layout=ref<PolicyView>(props.initial.referenceLayout || 'clause')
const focus=ref<Focus>()
const sort=ref<ReferenceSort>(props.initial.referenceSort || 'default')
const reusedOnly=ref(Boolean(props.initial.referenceReused))
const differencesOnly=ref(props.mode==='standards' && Boolean(props.initial.referenceDifferences))
function differences(row:ReferenceSummary){
  return [(row.names||0)>1 && '字段名称', (row.types||0)>1 && '数据类型',
    (row.units||0)>1 && '计量单位', (row.codeTables||0)>1 && '绑定码表'].filter(Boolean)
}
function localDate(input?:string){
  if(!input)return ''
  const d=new Date(input)
  return Number.isFinite(+d) ? new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,16) : ''
}
const recorded=ref(localDate(props.initial.asOf))
const applied=ref({q:term.value,period:period.value,asOf:props.initial.asOf,departmentId:props.initial.withinDept})
const catalog=ref<Directory>(), selected=ref<ReferenceSummary>()
const clauses=ref<ReferencePage<PolicyItem>>(), fields=ref<BindingPage>()
const page=computed(()=>policies.value ? clauses.value : fields.value)
const busy=ref(false), loading=ref(false), error=ref('')
const offset=ref(0), detailOffset=ref(0)
const detail=ref<HTMLElement>()
const valueTerm=ref(''), bindingDraft=ref(''), bindingTerm=ref('')
let indexRequest:AbortController|undefined, detailRequest:AbortController|undefined
function switchScope(official:boolean){
  if(official===!!props.initial.registry)return
  if(!props.initial.registry)emit('remember',state())
  const from=props.initial.registry?props.initial:applied.value
  emit('navigate',props.mode,{registry:official,q:from.q,period:from.period,asOf:from.asOf})
}
function lookupOfficial(){
  if(selected.value)go(props.mode,{registry:true,q:selected.value.key.slice(0,128),period:applied.value.period,
    withinDept:selected.value.departmentId,asOf:applied.value.asOf})
}
function same(row:ReferenceSummary){return selected.value?.key===row.key && selected.value?.departmentId===row.departmentId}
function clearSelection(){
  selected.value=undefined
  clauses.value=undefined
  fields.value=undefined
  focus.value=undefined
  bindingDraft.value=bindingTerm.value=valueTerm.value=''
}
function fail(cause:unknown){
  clearSelection()
  catalog.value=undefined
  error.value=isUnavailable(cause)?'访问权限或登记信息已变化，请重新检索。':reportError(cause)
}
function search(){
  if(policies.value && (!period.value || (history.value && !Number.isFinite(Date.parse(recorded.value))))){
    error.value='请先填写完整的统计日期和记录截止时间。'
    return
  }
  const asOf=policies.value && history.value && recorded.value ? new Date(recorded.value).toISOString() : undefined
  applied.value={q:term.value.trim(),period:period.value,asOf,departmentId:undefined}
  void load(0)
}
function reset(){
  term.value=recorded.value=''
  period.value=today()
  history.value=false
  sort.value='default'
  domain.value=feature.value=''
  layout.value='clause'
  reusedOnly.value=differencesOnly.value=false
  search()
}
async function load(start:number,restore?:Request){
  indexRequest?.abort()
  detailRequest?.abort()
  const request=indexRequest=new AbortController()
  const now=applied.value
  clearSelection()
  error.value=''
  busy.value=true
  offset.value=start
  try{
    const result=await assetReferences.index(props.mode,now.q,start,{period:now.period,asOf:now.asOf},now.departmentId,request.signal,
      {sort:sort.value,reusedOnly:reusedOnly.value,differencesOnly:differencesOnly.value,
        facets:!policies.value,domain:domain.value||undefined,feature:feature.value||undefined})
    if(request.signal.aborted)return
    if(!result.data.length && start){void load(0,restore);return}
    catalog.value=result
    const choice=restore?.referenceKey
      ? result.data.find(r=>r.key===restore.referenceKey && r.departmentId===restore.referenceDept)
      : result.data[0]
    if(choice)open(choice,false,restore)
    else if(restore?.referenceKey)error.value='原有记录已变化，请重新检索。'
  }catch(cause){
    if(!request.signal.aborted)fail(cause)
  }finally{if(!request.signal.aborted)busy.value=false}
}
function open(row:ReferenceSummary,scroll=true,restore?:Request){
  clearSelection()
  selected.value=row
  valueTerm.value=restore?.codeFilter ?? (row.valueMatches ? applied.value.q : '')
  bindingDraft.value=bindingTerm.value=restore?.bindingFilter || ''
  focus.value=restore?.referenceFocus
  void loadDetail(restore?.referenceOffset || 0,scroll)
}
function filterVariant(value?:Focus){
  focus.value=value
  bindingTerm.value=bindingDraft.value=''
  void loadDetail(0)
}
function changeLayout(view:PolicyView){
  if(view===layout.value || loading.value)return
  layout.value=view
  void loadDetail(0)
}
function filterFields(){
  bindingTerm.value=bindingDraft.value.trim()
  void loadDetail(0)
}
async function loadDetail(start:number,scroll=false){
  const row=selected.value
  if(!row)return
  detailRequest?.abort()
  const request=detailRequest=new AbortController()
  fields.value=undefined
  clauses.value=undefined
  loading.value=true
  detailOffset.value=start
  try{
    if(props.mode==='definitions'){
      const {period,asOf}=applied.value
      const result=await assetReferences.clauses(row,{period,asOf},start,request.signal,layout.value)
      if(!request.signal.aborted)clauses.value=result
    }else{
      const result=await assetReferences.bindings(props.mode,row,bindingTerm.value,start,request.signal,focus.value)
      if(!request.signal.aborted)fields.value=result
    }
  }catch(cause){
    if(!request.signal.aborted)fail(cause)
  }finally{
    if(!request.signal.aborted){
      loading.value=false
      if(scroll){
        await nextTick()
        const node=detail.value
        const top=node?.getBoundingClientRect().top ?? 0
        if(node && (top<0 || top>window.innerHeight*.5)){
          node.scrollIntoView({block:'start'})
          node.focus({preventScroll:true})
        }
      }
    }
  }
}
function state():Request{
  const {q,period,asOf,departmentId}=applied.value
  return {q,period,asOf,withinDept:departmentId,resumeOffset:offset.value,
    referenceLayout:layout.value,referenceDomain:domain.value,referenceFeature:feature.value||undefined,referenceFocus:focus.value,
    referenceSort:sort.value,referenceReused:reusedOnly.value,referenceDifferences:differencesOnly.value,
    referenceOffset:detailOffset.value,bindingFilter:bindingTerm.value,codeFilter:valueTerm.value,
    referenceKey:selected.value?.key,referenceDept:selected.value?.departmentId}
}
function go(section:Section,context:Request){
  emit('remember',state())
  emit('navigate',section,context)
}
function openField(row:FieldBinding){go('assets',{assetId:row.datasetId,fieldId:row.columnId,returnTo:props.mode==='codes'?'codes':'standards'})}
function openTable(row:FieldBinding){go('assets',{assetId:row.datasetId,detailTab:'columns',returnTo:props.mode==='codes'?'codes':'standards'})}
function cross(kind:DictionaryMode,key:string){
  const dept=selected.value?.departmentId
  go(kind,{q:key,withinDept:dept,referenceDept:dept,referenceKey:key})
}
function openTopic(topic:string){
  const {period,asOf}=applied.value
  go('reports',{topic,period,asOf})
}
function openReport(item:PolicyItem){
  const {period,asOf}=applied.value
  go('reports',{itemId:item.itemId,period,asOf,originItemId:item.itemId,
    originVersionId:item.versionId,originDatasetId:item.datasetId})
}
onMounted(()=>{if(!props.initial.registry)void load(props.initial.resumeOffset||0,props.initial)})
usePageRecheck(()=>{if(!busy.value && selected.value)return load(offset.value,state())})
onBeforeUnmount(()=>{indexRequest?.abort();detailRequest?.abort()})
</script>

<style scoped>
.references{overflow-wrap:anywhere}
h2,h3,p{margin:0}
h2{font-size:17px}
h3{font-size:15px}
.filter,.lookup,.history,.caption,.source,.field-list article>div,.field,.pager,.directory header{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.filter{padding:18px 20px;align-items:flex-end;gap:12px}
.filter>label{display:grid;gap:5px;font-size:13px;font-weight:600;color:var(--dc-text-2)}
.basis{flex-basis:100%;font-size:12px;color:var(--dc-text-3)}
.filter .el-button,.lookup .el-button{margin:0;height:36px}
.keyword{flex:1 1 260px}
.keyword>span{position:relative;display:flex;align-items:center}
.keyword svg{position:absolute;left:11px;pointer-events:none;color:var(--dc-text-3)}
input{min-width:0;max-width:100%;height:36px;border:1px solid var(--dc-border-strong);border-radius:7px;background:#fff;padding:6px 10px;color:var(--dc-text);font-size:14px;font-weight:400}
.keyword input{padding-left:35px;width:100%}
.directory-options{display:flex;flex-wrap:wrap;align-items:center;gap:10px 22px;flex-basis:100%;border-top:1px solid var(--dc-border);padding-top:12px}
.directory-options select{font:inherit;color:var(--dc-text);background:var(--dc-surface);padding:6px 8px;border-radius:6px;border:1px solid var(--dc-border-strong);cursor:pointer}
.directory-options label{cursor:pointer}
.directory-options,.history{font-size:13px;color:var(--dc-text-2);flex-basis:100%}
.directory-options label,.history label{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.directory-options input,.history input[type=checkbox]{margin:0;height:16px;width:16px;accent-color:var(--dc-primary)}
.workspace{display:grid;grid-template-columns:minmax(235px,27%) minmax(0,1fr);gap:16px;align-items:start;margin-top:16px}
.directory,.detail,.keyword,.entries button>span{min-width:0}
.directory{overflow:hidden}
.directory header,.pager{justify-content:space-between}
.directory header,.pager{padding:15px 17px;color:var(--dc-text-2);font-size:13px}
.directory h2,.detail h2{color:var(--dc-text)}
.entries{max-height:65dvh;overflow:auto;scrollbar-width:thin}
button:where(:not(.el-button)){border:0;background:transparent;color:inherit;padding:0;cursor:pointer;overflow-wrap:anywhere;text-align:left}
button:disabled{cursor:default;opacity:.45}
button:focus-visible{outline-offset:-2px}
.entries button{display:grid;width:100%;grid-template-columns:auto minmax(0,1fr) auto;align-items:baseline;gap:9px;padding:13px 14px;border-top:1px solid #edf2f9;color:var(--dc-text-2)}
.entries button:hover{background:#f6f9ff}
.entries button.chosen{background:#eff5ff;box-shadow:inset 3px 0 var(--dc-primary);color:var(--dc-primary-strong)}
.entries button>span{display:grid;gap:3px;font-size:13px}
.entries button b{font-size:14px;color:var(--dc-text)}
.entries button.chosen b{color:var(--dc-primary-strong)}
.entries small{display:block;color:var(--dc-text-3);font-size:12px}
.entries .matched{color:var(--dc-primary-strong)}
.entries .difference{color:#825a09}
.pager{border-top:1px solid var(--dc-border);font-size:13px;padding:13px 10px}
.pager button,.link,.table-link:hover{color:var(--dc-primary-strong)}
.message,.references>.dc-empty{margin-top:16px}
.message{padding:16px;color:var(--dc-danger)}
.detail{padding:20px 22px;scroll-margin-top:72px}
.caption,.summary{color:var(--dc-text-2);font-size:13px}
.detail h2{margin:10px 0 4px;font-size:21px}
.detail h3{display:flex;align-items:center;gap:8px}
.summary{padding-bottom:16px;border-bottom:1px solid var(--dc-border)}
.detail>.warning{margin-top:14px}
.warning{background:#fff7dc;color:#825a09;border-radius:7px;padding:7px 10px;font-size:13px;display:flex;align-items:center;gap:6px}
.lookup{margin:16px 0}
.lookup small{font-weight:400;color:var(--dc-text-2)}
.lookup h3{margin-right:auto}
.lookup input{width:228px}
.field-list article{padding:14px;border-top:1px solid var(--dc-border)}
.field-list article:nth-child(odd){background:#f8faff}
.field-list article>div{gap:8px;justify-content:space-between}
.field-list .field{gap:8px}
.field code,.type,.source{font-size:12px}
.field-list p{font-size:13px;color:var(--dc-text-2);margin:6px 0 9px;white-space:pre-wrap}
.source,.table-link{color:#57708f}
.link,.table-link{display:inline-flex;align-items:center;gap:5px}
.link:hover,.table-link:hover{text-decoration:underline}
.link svg,.table-link svg{flex-shrink:0}
.type{background:#eaf0f8;color:#475e7b;padding:2px 8px;border-radius:5px}
@media(min-width:981px){
  .codes .workspace{grid-template-columns:1fr}
  .codes .entries{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));max-height:220px;align-items:stretch}
  .codes .entries button{border-right:1px solid var(--dc-border)}
  .codes .entries button.chosen{box-shadow:inset 0 -3px var(--dc-primary)}
}
@media(max-width:980px){.workspace{grid-template-columns:minmax(0,1fr)}.entries{max-height:240px}}
@media(max-width:600px){.filter,.detail{padding:14px}.filter>label{width:100%;flex-basis:100%}.lookup input{width:100%}.detail h2{font-size:18px}}
.versions{display:flex;gap:3px;padding:4px;border:1px solid var(--dc-border);background:white;border-radius:10px;flex-shrink:0}
.versions button{font-size:14px;font-weight:600;padding:8px 14px;color:var(--dc-text-2);border-radius:7px}
.versions button[aria-pressed=true]{background:var(--dc-primary-soft);color:var(--dc-primary-strong)}
</style>
