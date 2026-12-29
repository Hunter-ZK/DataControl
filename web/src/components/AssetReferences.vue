<template>
  <div class="dc-page dc-container references">
    <header class="dc-page-head">
      <div>
        <span class="dc-eyebrow">{{ labels.section }}</span>
        <h1 class="dc-title">{{ labels.title }}</h1>
        <p class="dc-subtitle">{{ labels.hint }}</p>
      </div>
    </header>
    <form class="dc-card filter" role="search" :aria-label="labels.title" @submit.prevent="search">
      <label v-if="policies" class="date">统计日期<input type="date" v-model="period" required></label>
      <label class="keyword">{{ labels.query }}
        <span><Search :size="17"/><input v-model="term" type="search" :placeholder="labels.placeholder" maxlength="128"></span>
      </label>
      <el-button type="primary" native-type="submit" :loading="busy">检索</el-button>
      <el-button @click="reset">重置</el-button>
      <div class="directory-options" role="group" aria-label="目录筛选">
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
      <div v-if="policies" class="history">
        <label><input type="checkbox" v-model="history"> 按当时已知的资料回看</label>
        <label v-if="history">记录截止时间<input v-model="recorded" type="datetime-local" required></label>
        <span>依据统计日生效且有权查看的已发布表项归集</span>
      </div>
    </form>
    <div v-if="error" class="dc-card message" role="alert">{{ error }} <el-button link type="primary" @click="search">重新检索</el-button></div>
    <div v-else-if="busy" class="dc-card dc-empty" role="status">正在读取{{ labels.title }}…</div>
    <div v-else-if="!catalog?.data.length" class="dc-card dc-empty">
      <component :is="labels.icon" :size="30"/>
      <p v-if="reusedOnly || differencesOnly">当前范围内未找到符合筛选条件的{{ labels.title }}。请调整目录筛选或关键词。</p>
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
              <b>{{ row.key }}</b>
              <span v-if="policies">{{ row.bindings }} 个引用表项 · {{ row.reports }} 张报表 · {{ row.clauses }} 条依据</span>
              <template v-else>
                <span>{{ row.name || row.names+' 种字段名称' }}</span>
                <span>{{ row.bindings }} 个绑定字段 · {{ row.tables }} 张表</span>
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
          <CorrectionForm v-if="!policies && !applied.asOf" :name="selected.key"
            :target="{kind:mode==='standards'?'standard':'code',targetId:selected.key,departmentId:selected.departmentId}"/>
          <span v-if="policies">统计日 {{ applied.period }}</span>
          <span v-if="policies && applied.asOf" class="warning">截至 {{ new Date(applied.asOf).toLocaleString('zh-CN') }} · 历史回看</span>
        </div>
        <h2>{{ selected.key }}</h2>
        <p v-if="policies" class="summary">{{ selected.clauses }} 条不同依据 · {{ selected.reports }} 张报表 · {{ selected.bindings }} 个引用表项</p>
        <p v-else class="summary">
          {{ selected.name?'绑定字段名为「'+selected.name+'」':selected.names+' 种绑定字段名称' }}
          · {{ selected.tables }} 张表 · {{ selected.bindings }} 个绑定字段
        </p>

        <template v-if="policies">
          <p class="note">以下为已发布表项登记的制度摘录。点击表项可核对表样版本、统计口径和取数依据。</p>
          <div v-for="group in groups" :key="group.clause" class="clause">
            <h3><BookOpen :size="16"/>条款摘录</h3>
            <p>{{ group.clause }}</p>
            <div class="clause-items">
              <button v-for="item in group.items" :key="item.versionId" @click="openReport(item)">
                <span><b>{{ item.reportCode }} · {{ item.reportName }}</b> {{ item.position }}　{{ item.name }}
                  <small>{{ item.itemCode }} · 表样 {{ item.formVersion }} · 表项 v{{ item.version }}
                    · {{ item.validFrom }} 起{{ item.validTo?'，至 '+item.validTo+' 前':'' }}</small>
                  <small v-if="item.underReview" class="warning">正在核定，暂停引用</small>
                </span>
                <span class="link">查看表项<ArrowUpRight :size="14"/></span>
              </button>
            </div>
          </div>
        </template>

        <template v-else>
          <div v-if="mode==='codes'" class="values">
            <header><h3>码值与含义</h3>
              <input v-if="fields?.values.length" v-model="valueTerm" type="search" aria-label="筛选码值" placeholder="输入代码或名称">
            </header>
            <div class="value-list" v-if="values.length">
              <div v-for="item in values" :key="item.value"><code>{{ item.value }}</code><span>{{ item.name }}</span></div>
            </div>
            <p v-else-if="fields?.values.length">未找到匹配的码值。</p>
            <p v-else-if="fields && !bindingTerm">仅登记了码表编号，当前授权范围内暂无可展示的码值。</p>
            <p v-else-if="fields">当前筛选下无可展示的码值。</p>
          </div>
          <div v-else class="quality">
            <p class="note">下列类型、单位和说明来自各表的实际登记，可按标准编号核对字段差异。</p>
            <div v-if="differences(selected).length" class="warning">
              <TriangleAlert :size="16"/>同一标准存在{{ differences(selected).join('、') }}差异，请核对。
            </div>
          </div>
          <form class="lookup" @submit.prevent="filterFields">
            <h3>绑定字段</h3>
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
  </div>
</template>

<script setup lang="ts">
import CorrectionForm from '@/components/CorrectionForm.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowUpRight, BookOpen, BookOpenCheck, ChevronRight, Database, ListTree, Search, ShieldCheck, TriangleAlert } from 'lucide-vue-next'
import { assetReferences, type BindingPage, type DictionaryMode, type FieldBinding, type PolicyItem,
  type ReferenceMode, type ReferencePage, type ReferenceSort, type ReferenceSummary } from '@/api/assetReferences'
import type { Section, NavigationRequest } from '@/api/portalNavigation'
import { isUnavailable, reportError, today } from '@/api/scopedReports'

type Request = NavigationRequest & {
  referenceKey?: string
  referenceDept?: string
  withinDept?: string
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
    hint:'按标准编号核对各表中的字段类型、计量单位和码表绑定。',query:'查找标准',placeholder:'标准编号、中文字段名、表名',directory:'标准目录'},
  codes:{section:'CODE TABLES',title:'码表',kind:'码表编号',icon:ListTree,
    hint:'查阅代码含义，反查哪些字段使用了同一码表。',query:'查找码表',placeholder:'码表编号、绑定字段、表名',directory:'码表目录'},
  definitions:{section:'STATISTICAL POLICIES',title:'统计制度',kind:'制度依据',icon:BookOpenCheck,
    hint:'按统计日期查看适用的制度条款，追踪引用条款的报表和表项。',query:'查找制度',placeholder:'制度名称、条款、报表编号或表项',directory:'制度目录'},
})[props.mode])

const term=ref(props.initial.q || ''), period=ref(props.initial.period || today())
const history=ref(Boolean(props.initial.asOf))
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
const catalog=ref<ReferencePage<ReferenceSummary>>(), selected=ref<ReferenceSummary>()
const clauses=ref<ReferencePage<PolicyItem>>(), fields=ref<BindingPage>()
const page=computed(()=>policies.value ? clauses.value : fields.value)
const busy=ref(false), loading=ref(false), error=ref('')
const offset=ref(0), detailOffset=ref(0)
const detail=ref<HTMLElement>()
const valueTerm=ref(''), bindingDraft=ref(''), bindingTerm=ref('')
const groups=computed(()=>{
  const byClause=new Map<string,PolicyItem[]>()
  for(const row of clauses.value?.data || []){
    const list=byClause.get(row.clause) || []
    list.push(row)
    byClause.set(row.clause,list)
  }
  return Array.from(byClause, ([clause,items])=>({clause,items}))
})
const values=computed(()=>{
  const q=valueTerm.value.trim().toLowerCase()
  return fields.value?.values.filter(row=>(row.value+' '+row.name).toLowerCase().includes(q)) || []
})

let indexRequest:AbortController|undefined, detailRequest:AbortController|undefined
function same(row:ReferenceSummary){return selected.value?.key===row.key && selected.value?.departmentId===row.departmentId}
function clearSelection(){
  selected.value=undefined
  clauses.value=undefined
  fields.value=undefined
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
  reusedOnly.value=differencesOnly.value=false
  search()
}
async function load(start:number,restore=false){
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
      {sort:sort.value,reusedOnly:reusedOnly.value,differencesOnly:differencesOnly.value})
    if(request.signal.aborted)return
    if(!result.data.length && start){void load(0);return}
    catalog.value=result
    const choice=restore && props.initial.referenceKey
      ? result.data.find(r=>r.key===props.initial.referenceKey && r.departmentId===props.initial.referenceDept)
      : result.data[0]
    if(choice)open(choice,false,restore)
    else if(restore && props.initial.referenceKey)error.value='原有记录已变化，请重新检索。'
  }catch(cause){
    if(!request.signal.aborted)fail(cause)
  }finally{if(!request.signal.aborted)busy.value=false}
}
function open(row:ReferenceSummary,scroll=true,restore=false){
  clearSelection()
  selected.value=row
  if(restore){
    valueTerm.value=props.initial.codeFilter || ''
    bindingDraft.value=bindingTerm.value=props.initial.bindingFilter || ''
  }
  void loadDetail(restore ? props.initial.referenceOffset || 0 : 0,scroll)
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
      const result=await assetReferences.clauses(row,{period,asOf},start,request.signal)
      if(!request.signal.aborted)clauses.value=result
    }else{
      const result=await assetReferences.bindings(props.mode,row,bindingTerm.value,start,request.signal)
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
function go(section:Section,context:Request){
  const {q,period,asOf,departmentId}=applied.value
  emit('remember',{q,period,asOf,withinDept:departmentId,resumeOffset:offset.value,
    referenceSort:sort.value,referenceReused:reusedOnly.value,referenceDifferences:differencesOnly.value,
    referenceOffset:detailOffset.value,bindingFilter:bindingTerm.value,codeFilter:valueTerm.value,
    referenceKey:selected.value?.key,referenceDept:selected.value?.departmentId})
  emit('navigate',section,context)
}
function openField(row:FieldBinding){go('assets',{assetId:row.datasetId,fieldId:row.columnId})}
function openTable(row:FieldBinding){go('assets',{assetId:row.datasetId,detailTab:'columns'})}
function cross(kind:DictionaryMode,key:string){
  const dept=selected.value?.departmentId
  go(kind,{q:key,withinDept:dept,referenceDept:dept,referenceKey:key})
}
function openReport(item:PolicyItem){
  const {period,asOf}=applied.value
  go('reports',{itemId:item.itemId,period,asOf,originItemId:item.itemId,
    originVersionId:item.versionId,originDatasetId:item.datasetId})
}
onMounted(()=>void load(props.initial.resumeOffset||0,true))
onBeforeUnmount(()=>{indexRequest?.abort();detailRequest?.abort()})
</script>

<style scoped>
.references{overflow-wrap:anywhere}
h2,h3,p{margin:0}
h2{font-size:17px}
h3{font-size:15px}
.filter,.lookup,.values header,.history,.caption,.source,.field-list article>div,.field,.pager,.directory header,.clause-items button{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.filter{padding:18px 20px;align-items:flex-end;gap:12px}
.filter>label{display:grid;gap:5px;font-size:13px;font-weight:600;color:var(--dc-text-2)}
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
.directory,.detail,.keyword,.entries button>span,.clause-items button>span{min-width:0}
.directory{overflow:hidden}
.directory header,.pager,.values header,.clause-items button{justify-content:space-between}
.directory header,.pager{padding:15px 17px;color:var(--dc-text-2);font-size:13px}
.directory h2,.detail h2{color:var(--dc-text)}
.entries{max-height:65dvh;overflow:auto;scrollbar-width:thin}
button:where(:not(.el-button)){border:0;background:transparent;color:inherit;padding:0;cursor:pointer;overflow-wrap:anywhere;text-align:left}
button:disabled{cursor:default;opacity:.45}
button:focus-visible{outline-offset:-2px}
.entries button{display:grid;width:100%;grid-template-columns:auto minmax(0,1fr) auto;align-items:baseline;gap:9px;padding:13px 14px;border-top:1px solid #edf2f9;color:var(--dc-text-2)}
.entries button:hover,.clause-items button:hover{background:#f6f9ff}
.entries button.chosen{background:#eff5ff;box-shadow:inset 3px 0 var(--dc-primary);color:var(--dc-primary-strong)}
.entries button>span{display:grid;gap:3px;font-size:13px}
.entries button b{font-size:14px;color:var(--dc-text)}
.entries button.chosen b{color:var(--dc-primary-strong)}
.entries small,.clause-items small{display:block;color:var(--dc-text-3);font-size:12px}
.entries .difference{color:#825a09}
.pager{border-top:1px solid var(--dc-border);font-size:13px;padding:13px 10px}
.pager button,.link,.table-link:hover{color:var(--dc-primary-strong)}
.message,.references>.dc-empty{margin-top:16px}
.message{padding:16px;color:var(--dc-danger)}
.detail{padding:20px 22px;scroll-margin-top:72px}
.caption,.summary,.note,.values p,.clause-items small{color:var(--dc-text-2);font-size:13px}
.detail h2{margin:10px 0 4px;font-size:21px}
.detail h3{display:flex;align-items:center;gap:8px}
.summary{padding-bottom:16px;border-bottom:1px solid var(--dc-border)}
.note{margin:14px 0}
.warning{background:#fff7dc;color:#825a09;border-radius:7px;padding:7px 10px;font-size:13px;display:flex;align-items:center;gap:6px}
.lookup,.values{margin:16px 0}
.lookup h3{margin-right:auto}
.lookup input{width:228px}
.value-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(178px,100%),1fr));gap:8px;margin-top:12px}
.value-list>div{display:flex;gap:10px;align-items:center;padding:9px 12px;border-radius:7px;background:#f1f6ff;color:#274671;font-size:14px}
.value-list code{font-weight:700;color:var(--dc-primary-strong)}
.values p{margin-top:12px}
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
.clause{border:1px solid var(--dc-border);border-radius:10px;overflow:hidden;margin-top:12px}
.clause h3{color:#2859ad;padding:12px 15px 0}
.clause p{margin:7px 15px 14px;white-space:pre-wrap;font-size:14px;line-height:1.8}
.clause-items button{width:100%;padding:12px 15px;border-top:1px solid var(--dc-border);gap:8px}
.clause-items .warning{display:inline-flex;margin-top:7px;color:#825a09}
@media(max-width:980px){.workspace{grid-template-columns:minmax(0,1fr)}.entries{max-height:240px}}
@media(max-width:600px){.filter,.detail{padding:14px}.filter>label{width:100%;flex-basis:100%}.lookup input,.values input{width:100%}.detail h2{font-size:18px}}
</style>
