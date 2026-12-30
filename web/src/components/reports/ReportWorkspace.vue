<template>
  <div class="workspace">
    <section v-if="sheet" class="dc-card sheet-head">
      <el-button link type="primary" @click="backToMatches">返回原筛选结果</el-button>
      <strong>{{ sheet.reportCode }} · 表样 {{ sheet.formVersion }}</strong>
      <span>统计日 {{ applied.period }} · 仅显示获授权的表项，已移除关键词、专题和来源表筛选。</span>
    </section>
    <section v-else-if="mode !== 'home'" class="dc-card filters">
      <form class="criteria" @submit.prevent="search()">
        <label>统计日期<input type="date" v-model="period" required></label>
        <label class="query">查找表项<input type="search" v-model="q" placeholder="表项、报表、制度或字段" maxlength="128"></label>
        <label>报送专题<input v-model="topic" placeholder="全部专题" maxlength="128" list="report-topics"></label>
        <datalist id="report-topics"><option v-for="t in page?.topics" :key="t.name" :value="t.name"/></datalist>
        <el-button type="primary" native-type="submit" :loading="loading">查询表项</el-button>
        <el-button @click="reset">重置</el-button>
        <el-button v-if="access.available && !applied.asOf" :disabled="loading || selected?.underReview"
          @click="emit('navigate','agent',{q:applied.q,period:applied.period,itemId:selected?.itemId,itemVersionId:selected?.versionId})">智能指引</el-button>
      </form>
      <div class="options">
        <label><input type="checkbox" :checked="historical" @change="toggleHistory"> 按当时已知的资料回看</label>
        <label v-if="historical">记录截止时间 <input type="datetime-local" v-model="recorded"></label>
        <el-button link type="primary" @click="recentMonth(0)">上月末</el-button>
        <el-button link type="primary" @click="recentMonth(1)">上季末</el-button>
        <span v-if="!historical">采用当前已发布且适用于统计日的版本</span>
        <el-button v-if="datasetId" link type="primary" @click="datasetId=''; search()">取消来源表筛选</el-button>
      </div>
      <div v-if="page?.topics?.length" class="topic-strip" role="group" aria-label="本期报送专题">
        <strong>本期专题</strong>
        <button :aria-pressed="!applied.topic" @click="chooseTopic('')">全部 <small>{{topicCount}}</small></button>
        <button v-for="t in page.topics" :key="t.name" :aria-pressed="applied.topic===t.name"
          @click="chooseTopic(t.name)">{{t.name}} <small>{{t.count}}</small></button>
      </div>
      <p class="note" v-if="applied.datasetId">影响范围仅含当前授权部门内直接引用此表的生效表项。未登记下游和外部副本不在范围内。</p>
      <details v-if="mode==='reports' && !applied.asOf" class="recheck">
        <summary>核对已有引用</summary>
        <p>粘贴原引用，按其中的统计日和版本编号重新查证。已复制到外部的文字无法远程撤销。</p>
        <el-input v-model="citation" @input="clearVerification" maxlength="6000" placeholder="粘贴带有统计日和版本编号的引用" clearable/>
        <el-button :disabled="!citation.trim()" @click="recheck">核对当前版本</el-button>
        <p role="status">{{verification}}</p>
        <el-button link type="primary" v-if="verified" @click="emit('navigate','reports',verified)">查看当前适用条款</el-button>
      </details>
    </section>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <div v-if="baseline" class="baseline dc-toolbar">
      <span>比较基准</span><strong>{{ baseline.period }} · {{ baseline.label }} · v{{ baseline.version }}</strong>
      <span v-if="baseline.asOf">按 {{ new Date(baseline.asOf).toLocaleString('zh-CN') }} 已知资料</span>
      <span>可更改统计日期或选择另一份报表。</span>
      <el-button link @click="cancelBaseline">取消基准</el-button>
    </div>
    <div class="grid" :class="{ split: !!selected || switchingCell }">
      <section v-if="mode !== 'home'" class="dc-card results" ref="results" tabindex="-1" v-loading="loading">
        <header>
          <h2><FileSpreadsheet :size="19" aria-hidden="true"/>{{ sectionTitle }}</h2>
          <small v-if="page">{{ applied.period }} · {{ page.total }} 项</small>
          <div class="views" role="group" aria-label="报表查看方式">
            <button type="button" :aria-pressed="forms" @click="forms=true">固定报表</button>
            <button type="button" :aria-pressed="!forms" @click="forms=false">表项列表</button>
          </div>
        </header>
        <p v-if="applied.asOf" class="historical">历史资料 · {{ new Date(applied.asOf).toLocaleString('zh-CN') }} 前已记录</p>
        <p v-if="page && !page.data.length" class="dc-empty">当前统计日及授权范围内无匹配表项，请更换检索词或统计日期。</p>
        <FixedForms v-else-if="page && forms" :items="page.data" :offset="offset" :total="page.total"
          :selected="selected?.versionId" :initial-item="focusItem" :whole="!!sheet" @inspect="inspect" @expand="expand"/>
        <div v-else-if="page" class="table-wrap">
          <table>
            <thead><tr>
              <th>表项与版本</th>
              <th>报表位置</th>
              <th v-if="!selected">口径与单位</th>
              <th>操作</th>
            </tr></thead>
            <tbody>
              <tr v-for="item in page.data" :key="item.versionId" :class="{ chosen: selected?.versionId === item.versionId }">
                <td>
                  <strong>{{ item.name }}</strong>
                  <small>{{ item.reportCode }} · {{ item.itemCode }} · v{{ item.version }}</small>
                  <small>{{item.reportName}} · {{item.position}} · {{item.geography}}</small>
                  <small>{{item.validFrom}} 起{{item.validTo?' 至 '+item.validTo+' 前':''}} <b v-if="item.underReview">· 争议核定中</b></small>
                  <small v-if="item.matchReason">匹配依据　{{ item.matchReason }}</small>
                </td>
                <td>{{ item.reportName }}<small>{{ item.position }} · 表样 {{ item.formVersion }}</small></td>
                <td v-if="!selected">{{ item.geography }}<small>{{ item.grain }} · {{ item.unit }}</small></td>
                <td><button type="button" class="inspect" :aria-label="'查看 ' + item.reportCode + ' · ' + item.itemCode"
                  :aria-pressed="selected?.versionId === item.versionId" @click="inspect(item, $event)">查看</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer v-if="page && (offset || page.nextOffset != null)">
          <el-button :disabled="!offset || loading" @click="load(Math.max(0,offset-pageSize))">上一页</el-button>
          <el-button :disabled="page.nextOffset == null || loading" @click="page.nextOffset != null && load(page.nextOffset)">下一页</el-button>
        </footer>
      </section>
      <section class="dc-card tickets" v-if="mode === 'home'">
        <header><h2>{{focused?'当前纠错工单':'我的纠错工单'}}</h2>
          <el-button v-if="focused" link type="primary" @click="focused=undefined;loadIssues(0)">全部工单</el-button>
          <el-button link type="primary" @click="loadIssues(0)">刷新</el-button>
        </header>
        <p v-if="ticketError" role="alert">{{ ticketError }}</p>
        <p v-else-if="!tickets" role="status">正在读取工单…</p>
        <p v-else-if="focused && !tickets.data.length" class="dc-empty">工单不可见或授权已变化，请刷新。</p>
        <p v-else-if="!tickets.data.length" class="dc-empty">暂无工单。发现差异时，可在表项详情中提交纠错。</p>
        <article v-for="ticket in tickets?.data" :key="ticket.id" :class="{target:focused===ticket.id}" tabindex="-1" ref="ticketRows">
          <header><strong>{{ ticket.name }} · {{ ticket.period }}</strong>
            <el-tag :type="ticket.status === 'OPEN' ? 'warning' : 'success'">{{ ticket.stage ? stages[ticket.stage] : ticket.status==='OPEN'?'待处理':'已解决' }}</el-tag>
          </header>
          <p>{{ ticket.reason }}</p>
          <p v-if="ticket.resolution && !ticket.events?.length">处理说明　{{ ticket.resolution }}</p>
          <section v-for="event in ticket.events" :key="event.revision" class="outcome">
            <b>{{stages[event.action]}}</b> · {{new Date(event.recordedAt).toLocaleString('zh-CN')}}
            <p>{{event.note}}</p><p v-if="event.clause">依据　{{event.clause}}</p>
            <p v-if="event.review">复核意见　{{event.review}}</p><p v-if="event.dueDate">处理期限　{{event.dueDate}}</p>
          </section>
          <details v-if="ticket.status==='RESOLVED'" class="recheck">
            <summary>对处理结果提出异议</summary>
            <el-input v-model="objections[ticket.id]" maxlength="2000" placeholder="说明仍有疑问的地方，至少 5 个字"/>
            <el-button @click="object(ticket)" :disabled="sending || (objections[ticket.id]||'').trim().length<5">提交异议</el-button>
          </details>
          <el-button link type="primary" @click="emit('navigate','reports',{ itemId: ticket.itemId, period: ticket.period })">复核当期口径</el-button>
        </article>
        <footer v-if="tickets && (ticketOffset || tickets.nextOffset != null)">
          <el-button :disabled="!ticketOffset" @click="loadIssues(Math.max(0,ticketOffset-30))">上页工单</el-button>
          <el-button :disabled="tickets.nextOffset == null" @click="tickets.nextOffset != null && loadIssues(tickets.nextOffset)">下页工单</el-button>
        </footer>
      </section>
      <aside v-if="switchingCell" class="dc-card preview" role="status">正在核验表项与授权范围…</aside>
      <aside class="dc-card preview" ref="preview" v-else-if="selected" tabindex="-1" aria-label="表项详情">
        <header>
          <h2>表项详情 <b>{{selected.position}}</b></h2><span>统计日 {{ applied.period }}</span>
          <el-button link @click="closePreview">返回表项列表</el-button>
        </header>
        <div class="source-links">
          <el-button link type="primary" @click="visitSource(selected)">查看来源表</el-button>
          <el-button v-if="selected.sourceTitle" link type="primary" @click="visitPolicy(selected)">追溯统计制度</el-button>
          <el-button link type="primary" @click="emit('navigate','reports',sourceContext(selected))">查看影响</el-button>
          <el-button link type="primary" v-if="!applied.asOf && access.available" :disabled="selected.underReview" @click="emit('navigate','agent',{ itemId: selected.itemId, itemVersionId: selected.versionId, period: applied.period })">交给 Data Agent</el-button>
          <el-button link type="primary" v-if="applied.asOf && access.v2 && access.available" :disabled="selected.underReview"
            @click="emit('navigate','agent',{itemId:selected.itemId,itemVersionId:selected.versionId,period:applied.period,asOf:applied.asOf})">核对历史依据</el-button>
        </div>
        <ReportFacts :row="selected" :show-position="false"/>
        <LinkedMetrics v-if="metricsEnabled && !applied.asOf" :report-version-id="selected.versionId"
          :period="applied.period" @open="target=>emit('navigate','metrics',target)"/>
        <p v-if="applied.asOf" class="historical">历史依据仅供复核。需先切换到当前发布资料再执行引用或纠错。</p>
        <div class="dc-toolbar">
          <el-button :disabled="acting" @click="pin">{{ baseline ? '更换比较基准' : '设为比较基准' }}</el-button>
          <el-button v-if="baseline" type="primary" :disabled="acting || same" @click="compare">比较口径</el-button>
          <el-button v-if="!applied.asOf" :disabled="acting || !selected.citation || selected.underReview" @click="cite">核验并复制引用</el-button>
          <el-button v-if="!applied.asOf" :disabled="acting" @click="feedback = !feedback">提交纠错</el-button>
        </div>
        <p v-if="notice" role="status" class="notice">{{ notice }}</p>
        <textarea v-if="copyText" aria-label="已核验引用" readonly :value="copyText" @focus="selectText"></textarea>
        <form v-if="feedback" @submit.prevent="sendFeedback">
          <label>争议项<select v-model="disputed">
            <option value="">其他或暂不分类</option>
            <option v-for="kind in ['指标定义','适用期','单位与粒度','来源字段','过滤条件','制度依据','勾稽关系']" :key="kind">{{kind}}</option>
          </select></label>
          <label>建议修改为<input type="text" v-model.trim="proposal" maxlength="300" placeholder="选填，仅描述元数据或制度依据"/></label>
          <label>纠错说明<textarea v-model.trim="reason" required minlength="5" maxlength="2000" placeholder="说明口径分歧及依据，勿填业务明细或个人信息"></textarea></label>
          <el-button native-type="submit" type="primary" :disabled="reason.length < 5 || acting">提交工单</el-button>
          <el-button @click="feedback=false">取消</el-button>
        </form>
      </aside>
    </div>
    <p role="status" v-if="acting">正在核验版本和访问权限…</p>
    <ReportComparison v-if="comparison && baseline" ref="comparePanel" :result="comparison"
      :left-period="baseline.period" :right-period="applied.period" :left-as-of="baseline.asOf" :right-as-of="applied.asOf" @close="comparison=null"/>
  </div>
</template>
<script setup lang="ts">
import {usePageRecheck} from '@/composables/usePageRecheck'
import {FileSpreadsheet} from 'lucide-vue-next'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { reportApi as api, isUnavailable, isConflict, reportError, today,
  type FormIdentity, type Lookup, type Report, type Comparison, type Issue, type ReportPage, type WorkspaceRequest } from '@/api/scopedReports'
import LinkedMetrics from '../LinkedMetrics.vue'
import ReportFacts from './ReportFacts.vue'
import ReportComparison from './ReportComparison.vue'
import FixedForms from './FixedForms.vue'

import { useCapabilities } from '@/api/portalCapabilities'
const {access}=useCapabilities()
const stages={OPEN:'待处理',ESCALATED:'已转主管核定',OBJECTED:'异议复核中',EXPLAINED:'已说明，无需修订',CORRECTED:'已发布更正'}
const objections=ref<Record<string,string>>({}),sending=ref(false)
const citation=ref(''),verification=ref(''),verified=ref<WorkspaceRequest>()
let verificationSeq=0
function clearVerification(){++verificationSeq;verification.value='';verified.value=undefined}
async function recheck(){
  clearVerification()
  const seq=verificationSeq
  const day=citation.value.match(/统计日\s*(\d{4}-\d{2}-\d{2})/)?.[1]
  const key=citation.value.match(/版本\s+([\da-f-]{36})\s*$/i)?.[1]
  if(!key||!day){verification.value='未识别到完整统计日和版本编号，请重新复制。';return}
  try{
    const result=await api.recheck(key,day)
    if(seq!==verificationSeq)return
    const row=result.current
    verification.value=day+' · '+row.reportCode+' · '+row.position+' · '+(row.underReview?'正在核定':(result.sameVersion?(citation.value.trim()===row.citation?'与当前引用一致':'版本相同，文字有差异，请核对原文'):'已变更为 v'+row.version))
    verified.value={period:day,itemId:row.itemId}
  }catch(cause){if(seq===verificationSeq){if(isUnavailable(cause))failed(cause);verification.value='引用不可用，请重新检索并核实授权。'}}
}
async function object(ticket:Issue){
  if(sending.value)return
  if(containsSensitiveInput(objections.value[ticket.id])){ticketError.value=metadataWarning;return}
  ticketError.value=''
  sending.value=true
  try{
    await api.object(ticket.id,ticket.revision,objections.value[ticket.id].trim())
    delete objections.value[ticket.id]
    await loadIssues(ticketOffset.value)
  }catch(cause){failed(cause)}finally{sending.value=false}
}
type Sheet = FormIdentity & { fromOffset:number }
type ReportRequest = WorkspaceRequest & { reportView?: 'items' | 'forms'; sheet?: Sheet }
const props = defineProps<{ metricsEnabled?: boolean; mode: 'home' | 'reports'; initial: ReportRequest }>()
const forms=ref(props.initial.reportView !== 'items')
const focusItem=ref<string>()
const sheet=ref<Sheet | undefined>(props.initial.sheet)
const pageSize=computed(()=>sheet.value ? 50 : 30)
const emit = defineEmits<{
  navigate: [page: 'reports' | 'agent' | 'metrics' | 'definitions', context: WorkspaceRequest & {metricId?:string;referenceKey?:string;referenceDept?:string;withinDept?:string}]
  asset: [id: string, context: WorkspaceRequest]
  remember: [context: ReportRequest]
  period: [value: string]
  unavailable: []
}>()
const q = ref(props.initial.q || ''), period = ref(props.initial.period || today())
const topic = ref(props.initial.topic || ''), datasetId = ref(props.initial.datasetId || '')
const cutoff = props.initial.asOf ? new Date(props.initial.asOf) : null
const historical = ref(!!cutoff)
const recorded = ref(cutoff ? new Date(+cutoff - cutoff.getTimezoneOffset()*60000).toISOString().slice(0,16) : '')
const applied = ref<Lookup>({ period: period.value, datasetId: props.initial.datasetId, asOf:props.initial.asOf, topic:topic.value||undefined, q:q.value||undefined })
function sourceContext(row: Report):WorkspaceRequest {
  return { period: applied.value.period, asOf: applied.value.asOf, originItemId: row.itemId,
    originVersionId: row.versionId, datasetId: row.datasetId }
}
function rememberItem(row: Report) {
  emit('remember', {...applied.value, itemId:row.itemId, resumeOffset:offset.value,
    reportView:forms.value ? 'forms' : 'items', sheet:sheet.value,
    originItemId:row.itemId, originVersionId:row.versionId, originDatasetId:row.datasetId})
}
function visitPolicy(row: Report) {
  rememberItem(row)
  emit('navigate','definitions',{q:row.sourceTitle.slice(0,128),period:applied.value.period,
    asOf:applied.value.asOf,referenceKey:row.sourceTitle,referenceDept:row.departmentId,withinDept:row.departmentId})
}
function visitSource(row: Report) {
  rememberItem(row)
  emit('asset', row.datasetId, sourceContext(row))
}
const page = ref<ReportPage<Report>>(), offset = ref(0)
const loading = ref(false), acting = ref(false), error = ref(''), notice = ref(''), copyText = ref('')
const feedback = ref(false), reason = ref(''), disputed=ref(''), proposal=ref('')
const focused=ref(props.initial.issueId),ticketRows=ref<HTMLElement[]>([])
const selected = ref<Report | null>(null)
const switchingCell = ref(false)
const comparison = ref<Comparison | null>(null)
const baseline = ref<{ id: string; label: string; period: string; asOf?:string; version: number; versionId: string }>()
const same = computed(() => baseline.value?.id === selected.value?.itemId && baseline.value?.period === applied.value.period && baseline.value?.asOf === applied.value.asOf)
const results = ref<HTMLElement>(), preview = ref<HTMLElement>(), comparePanel = ref<InstanceType<typeof ReportComparison>>()
const sectionTitle = computed(() => sheet.value ? '整张表样' : applied.value.datasetId ? '引用此表的已发布表项'
  : forms.value ? '当期报表' : '报送表项')
const tickets = ref<ReportPage<Issue>>(), ticketOffset = ref(0), ticketError = ref('')
let epoch = 0, ticketsEpoch = 0
let returnTo: HTMLElement | null = null

function cancelBaseline() { baseline.value = undefined; comparison.value = null }
function clearDetail() {
  clearVerification()
  switchingCell.value = false
  selected.value = null
  comparison.value = null
  acting.value = feedback.value = false
  copyText.value = reason.value = disputed.value = proposal.value = notice.value = ''
}
function failed(cause: unknown) {
  if (isConflict(cause)) {
    page.value = undefined
    clearDetail()
    cancelBaseline()
  }
  if (isUnavailable(cause)) {
    sheet.value=undefined
    ++epoch
    ++ticketsEpoch
    cancelBaseline()
    page.value = tickets.value = undefined
    ticketError.value = reportError(cause)
    clearDetail()
    loading.value = false
    emit('unavailable')
  }
  error.value = reportError(cause)
}
async function loadIssues(start: number, focus=false) {
  const id = ++ticketsEpoch
  ticketError.value = ''
  tickets.value = undefined
  try {
    const response = await api.issues(start,focused.value)
    if (id === ticketsEpoch) {
      if(focused.value && response.data.some(x=>x.id!==focused.value))throw Error('Unexpected issue')
      tickets.value = response
      ticketOffset.value = start
      if(focus && focused.value){
        await nextTick()
        if(id===ticketsEpoch)ticketRows.value[0]?.focus()
      }
    }
  } catch (cause) {
    if (id !== ticketsEpoch) return
    if (isUnavailable(cause)) failed(cause)
    else ticketError.value = reportError(cause)
  }
}
function expand(key:FormIdentity){
  sheet.value={...key,fromOffset:offset.value}
  void load(0)
}
function backToMatches(){
  const start=sheet.value?.fromOffset || 0
  sheet.value=undefined
  forms.value=true
  q.value=applied.value.q || ''
  topic.value=applied.value.topic || ''
  period.value=applied.value.period
  const at=applied.value.asOf && new Date(applied.value.asOf)
  recorded.value=at ? new Date(+at-at.getTimezoneOffset()*60000).toISOString().slice(0,16) : ''
  void load(start)
}
async function load(start: number, focusId?: string) {
  const id = ++epoch
  error.value = ''
  clearDetail()
  page.value = undefined
  offset.value = start
  loading.value = true
  try {
    const {originItemId,originVersionId}=props.initial
    const lookup=applied.value
    if (originItemId && lookup.datasetId===props.initial.datasetId && lookup.period===props.initial.period && lookup.asOf===props.initial.asOf) {
      const origin=await api.detail(originItemId,lookup.period,lookup.asOf)
      if (id!==epoch) return
      if(origin.versionId!==originVersionId || origin.datasetId!==(props.initial.originDatasetId || lookup.datasetId)) {
        error.value='来源表项已变更，请重新检索当期版本。'
        cancelBaseline()
        return
      }
    }
    const result = sheet.value
      ? await api.fixedForm(sheet.value,lookup.period,lookup.asOf,start,pageSize.value)
      : await api.items({...lookup,includeTopics:true}, start)
    if (id !== epoch) return
    focusItem.value = focusId
    page.value = result
    if (focusId) await open(focusId)
  } catch (cause) {
    if (id === epoch) failed(cause)
  } finally {
    if (id === epoch) loading.value = false
  }
}
const topicCount=computed(()=>page.value?.topics?.reduce((sum,t)=>sum+t.count,0) || 0)
function chooseTopic(name:string){
  topic.value=name
  search()
}
function reset() {
  q.value = topic.value = datasetId.value = recorded.value = ''
  historical.value = false
  period.value = today()
  cancelBaseline()
  search()
}
function toggleHistory() {
  historical.value = !historical.value
  ++epoch
  loading.value = false
  page.value = undefined
  clearDetail()
  if (!historical.value) {
    if (baseline.value?.asOf) cancelBaseline()
    search()
  }
}
function recentMonth(quarter: 0|1) {
  const day = new Date()
  day.setDate(1)
  if (quarter) day.setMonth(day.getMonth() - day.getMonth() % 3)
  day.setDate(0)
  period.value = [day.getFullYear(), String(day.getMonth()+1).padStart(2,'0'), String(day.getDate()).padStart(2,'0')].join('-')
  search()
}
function search() {
  if (!period.value || (historical.value && !recorded.value)) {
    error.value = '请选择统计日和所需的记录截止时间。'
    return
  }
  emit('period',period.value)
  applied.value = {
    period: period.value, q: q.value.trim() || undefined, datasetId: datasetId.value || undefined,
    topic: topic.value.trim() || undefined, asOf: historical.value ? new Date(recorded.value).toISOString() : undefined,
  }
  void load(0)
}
function inspect(row: Report, event: MouseEvent) {
  returnTo = event.currentTarget as HTMLElement
  void open(row.itemId, row.versionId)
}
async function open(itemId: string, expectedVersion?: string) {
  const id = ++epoch
  loading.value = false
  const keepPanel = !!selected.value || switchingCell.value
  clearDetail()
  switchingCell.value = keepPanel
  acting.value = true
  error.value = ''
  try {
    const item = await api.detail(itemId, applied.value.period, applied.value.asOf)
    if (id !== epoch) return
    if (expectedVersion && item.versionId!==expectedVersion) {
      page.value=undefined
      error.value='所选表项已换版，请重新查询并核对表样位置。'
      cancelBaseline()
      return
    }
    if (itemId===props.initial.originItemId && applied.value.period===props.initial.period &&
        applied.value.asOf===props.initial.asOf && (item.versionId!==props.initial.originVersionId ||
        item.datasetId!==(props.initial.originDatasetId || props.initial.datasetId))) {
      error.value='来源表项已变更，请重新检索当期版本。'
      cancelBaseline()
      return
    }
    switchingCell.value = false
    selected.value = item
    await nextTick()
    if (id !== epoch) return
    if (preview.value) preview.value.scrollTop = 0
    preview.value?.focus({ preventScroll: true })
    preview.value?.scrollIntoView({ block: 'nearest' })
  } catch (cause) {
    if (id === epoch) failed(cause)
  } finally {
    if (id === epoch) {
      switchingCell.value = false
      acting.value = false
    }
  }
}
function closePreview() {
  ++epoch
  clearDetail()
  const target = returnTo?.isConnected ? returnTo : results.value
  target?.focus()
}
function pin() {
  const row = selected.value
  if (!row) return
  baseline.value = { id: row.itemId, label: row.reportCode + ' · ' + row.itemCode, period: applied.value.period, asOf: applied.value.asOf, version: row.version, versionId: row.versionId }
  closePreview()
}
async function compare() {
  const base = baseline.value, other = selected.value
  if (!base || !other || acting.value) return
  const id = ++epoch
  comparison.value = null
  acting.value = true
  error.value = ''
  try {
    const result = await api.compare(base.id, other.itemId, base.period, applied.value.period, base.asOf, applied.value.asOf)
    if (id !== epoch || !baseline.value) return
    if (result.left.versionId !== base.versionId || result.right.versionId !== other.versionId) {
      cancelBaseline()
      clearDetail()
      error.value = '一侧口径已更新，请重新选择比较基准和待核表项。'
      return
    }
    comparison.value = result
    await nextTick()
    comparePanel.value?.$el.focus()
  } catch (cause) {
    if (id === epoch) failed(cause)
  } finally {
    if (id === epoch) acting.value = false
  }
}
function selectText(event: FocusEvent) { (event.target as HTMLTextAreaElement).select() }
async function cite() {
  const item = selected.value
  if (!item || acting.value) return
  const id = ++epoch
  error.value = notice.value = copyText.value = ''
  acting.value = true
  try {
    const latest = await api.detail(item.itemId, applied.value.period)
    if (id !== epoch) return
    if (latest.versionId !== item.versionId || latest.underReview || !latest.citation) {
      clearDetail()
      cancelBaseline()
      error.value = '口径已变化或缺少引用，请重新检索。'
      return
    }
    try {
      await navigator.clipboard.writeText(latest.citation)
      if (id === epoch) notice.value = '已核验当前版本并复制引用。'
    } catch {
      if (id !== epoch) return
      copyText.value = latest.citation
      notice.value = '浏览器未允许自动复制，请选中下方已核验引用后手动复制。'
    }
  } catch (cause) {
    if (id === epoch) failed(cause)
  } finally {
    if (id === epoch) acting.value = false
  }
}
async function sendFeedback() {
  if (!selected.value || reason.value.length < 5 || acting.value) return
  const id = ++epoch
  acting.value = true
  error.value = notice.value = ''
  try {
    if(containsSensitiveInput(reason.value,proposal.value)){error.value=metadataWarning;return}
    const statement=[disputed.value && '争议项　'+disputed.value,reason.value,
      proposal.value && '修改建议　'+proposal.value].filter(Boolean).join('\n')
    if(statement.length>2000){error.value='争议项、说明与建议合计不能超过 2000 字。';return}
    const issue = await api.feedback(selected.value.versionId, statement, applied.value.period)
    if (id !== epoch) return
    notice.value = '已登记纠错工单 ' + issue.id + '。可在首页跟进。'
    feedback.value = false
    reason.value = disputed.value = proposal.value = ''
  } catch (cause) {
    if (id === epoch) failed(cause)
  } finally {
    if (id === epoch) acting.value = false
  }
}
watch(()=>props.initial,context=>{
  if(props.mode!=='home')return
  focused.value=context.issueId
  void loadIssues(0,true)
})
onMounted(() => {
  if (props.mode === 'home') void loadIssues(0,true)
  else void load(props.initial.resumeOffset || 0, props.initial.itemId)
})
usePageRecheck(()=>{if(props.mode==='home')void loadIssues(ticketOffset.value)})
onBeforeUnmount(() => { ++epoch; ++ticketsEpoch })
</script>
<style scoped>
.sheet-head{display:flex;align-items:center;gap:10px 18px;flex-wrap:wrap;font-size:14px;color:var(--dc-text-2)}
.recheck,.note,.outcome{margin-top:12px;font-size:13px;color:var(--dc-text-2);line-height:1.7}
.recheck summary{color:var(--dc-primary-strong);cursor:pointer}.recheck .el-input{max-width:540px;margin:10px 10px 8px 0}
.outcome{background:#f4f8ff;padding:10px 14px;border-radius:8px}
.workspace { display: grid; grid-template-columns:minmax(0,1fr);container:report / inline-size; gap: 16px; overflow-wrap: anywhere }
.dc-card { padding: 20px; min-width: 0 }
.criteria { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px }
.criteria label { display: grid; gap: 6px; color: var(--dc-text-2); font-size: 13px; font-weight: 650 }
.query { flex: 1 1 230px }
.preview form label{display:grid;gap:5px;font-size:13px;color:var(--dc-text-2);margin:9px 0}
.preview form input,.preview form select,.criteria input, .options input[type=datetime-local], textarea { color: var(--dc-text); font: inherit; font-weight: 400; font-size: 14px; border: 1px solid var(--dc-border-strong); border-radius: 7px; padding: 8px 12px; min-width: 0; background: white }
.criteria input { width: 100%; height: 38px }
.criteria .el-button { height: 38px }
.el-button + .el-button { margin-left: 0 }
.options { display: flex; flex-wrap: wrap; gap: 8px 20px; align-items: center; margin-top: 12px; font-size: 13px; color: var(--dc-text-2) }
.options label { cursor: pointer }
.grid { display: grid; gap: 14px; grid-template-columns: minmax(0,1fr) }
.split { grid-template-columns: minmax(0,1fr) clamp(340px,32%,432px); align-items: start }
.source-links { display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap;margin-bottom:16px }
.preview { position: sticky; top: 76px; max-height:calc(100dvh - 94px); overflow:auto; scrollbar-width:thin; scroll-margin-top:76px }
.preview h2 { font-size:17px;color:var(--dc-text) }
@container report (max-width:800px) {
  .grid.split { grid-template-columns:minmax(0,1fr) }
  .grid .preview {position:static;max-height:none;overflow:visible}
}
h2 { font-size: 18px; margin: 0 }
.views { margin-left: auto; display: flex; gap: 2px; padding: 3px; border-radius: 8px; background: #eff3f9 }
.views button { cursor: pointer; padding: 6px 10px; background: transparent; color: var(--dc-text-2); border: 0; border-radius: 6px; font-size: 13px }
.views button[aria-pressed=true] { background: white; color: var(--dc-primary-strong); box-shadow: 0 1px 3px #1c4d8e25; font-weight: 650 }
header, footer { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; align-items: center }
small, .preview > header { color: var(--dc-text-2); font-size: 13px }
footer { justify-content: flex-start; margin-top: 12px }
.table-wrap { margin-top: 14px; overflow: auto; max-height: 61vh }
table { border-collapse: collapse; font-size: 14px; width: 100%; text-align: left; min-width: 395px }
table th { position: sticky; top: 0; color: #49617f; background: #edf5ff; font-size: 13px }
td, th { padding: 12px 10px; border-bottom: 1px solid #e3eefb }
td small { display: block; margin-top: 3px }
td:last-child { width: 64px }
td strong { display: block; font-size: 15px }
.inspect { padding: 6px; color: var(--dc-primary-strong); font-weight: 600; background: transparent; border: 0; cursor: pointer }
tr.chosen, tbody tr:hover { background: #f3f8ff }
.baseline { background: #e1edff; padding: 12px 16px; border-radius: 10px; color: #1a438c; font-size: 14px }
.baseline .el-button { margin-left: auto }
.tickets article, .preview > header { padding: 12px 0; border-bottom: 1px solid var(--dc-border) }
.preview > header { padding-top: 0; margin-bottom: 16px }
.tickets article.target{outline:2px solid #9dbefd;outline-offset:5px;border-radius:6px;scroll-margin:90px}
.tickets p { white-space: pre-wrap; font-size: 14px }
.preview .dc-toolbar { gap: 8px 12px; margin: 12px 0 }
textarea { display: block; min-height: 88px; width: 100%; margin: 8px 0 }
.notice { color: var(--dc-success) }
.historical { font-size: 14px; color: #914608 }
@media(max-width: 980px) { .dc-card { padding: 15px } }
</style>

<style scoped>
.topic-strip{display:flex;gap:6px;align-items:center;flex-wrap:wrap;padding-top:10px;margin-top:10px;border-top:1px solid var(--dc-border);font-size:13px}
.topic-strip strong{margin-right:6px;color:var(--dc-text-2)}
.filters{padding:17px 20px}
.criteria label{min-width:0;max-width:100%}
.criteria input:focus,.options input:focus{outline:2px solid #bad2ff;outline-offset:1px}
.filters .options label{display:flex;align-items:center;gap:6px}
.filters .options label input{margin:0;accent-color:var(--dc-primary)}
.filters .recheck{margin:10px 0 0}
.results>header h2,.preview>header h2{display:flex;gap:8px;align-items:center}
.results>header h2 svg{color:#078064}
.preview>header h2 b{font:600 13px var(--dc-mono);background:var(--dc-primary-soft);color:var(--dc-primary-strong);border-radius:6px;padding:4px 7px}
.preview{top:calc(var(--dc-topbar) + 12px);max-height:calc(100dvh - var(--dc-topbar) - 28px)}
.preview .source-links{gap:10px;padding:10px 12px;background:#f3f7ff;border-radius:8px}
.preview .source-links .el-button{font-size:13px}
.preview .dc-toolbar{display:flex;flex-wrap:wrap}
@container report (min-width:1200px){
  .grid.split{grid-template-columns:minmax(0,1fr) clamp(365px,31%,485px);gap:18px}
}
@container report (max-width:660px){
  .filters,.results,.preview{padding:14px}
  .criteria label{flex:1 1 150px}
  .criteria .query{flex-basis:100%;order:-1}
  .options label{flex-wrap:wrap}
  .views{margin-left:0}
}
.topic-strip button{display:inline-flex;gap:7px;align-items:baseline;padding:5px 9px;border:0;color:var(--dc-text-2);background:transparent;cursor:pointer;border-radius:6px;font-size:13px}
.topic-strip button:hover,.topic-strip button[aria-pressed=true]{background:var(--dc-primary-soft);color:var(--dc-primary)}
.topic-strip small{color:inherit;opacity:.82;font-variant-numeric:tabular-nums}
</style>
