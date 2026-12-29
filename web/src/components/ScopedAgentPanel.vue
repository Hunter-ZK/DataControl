<template>
  <section class="dc-page agent-screen" :class="{'metric-screen': checkingMetric || examining}" aria-label="报送指引">
    <div class="dc-container agent-page">
      <header class="agent-head">
        <h1>Data Agent <span>元数据核对与取数指引</span></h1>
        <nav v-if="!cutoff && ((status.work && WorkPanel) || canCheck || canInspect)" aria-label="工作区">
          <button v-if="status.available" :disabled="busy" :aria-pressed="!work && !checkingMetric && !examining" @click="examining=checkingMetric=work=false"><MessagesSquare :size="16"/>口径问答</button>
          <button v-if="canCheck" :disabled="busy" :aria-pressed="checkingMetric" @click="examining=work=false;checkingMetric=true"><ListChecks :size="16"/>指标复用</button>
          <button v-if="canInspect" :disabled="busy" :aria-pressed="examining" @click="checkingMetric=work=false;examining=true"><Waypoints :size="16"/>关联核对</button>
          <button v-if="status.work && WorkPanel" :disabled="busy" :aria-pressed="work && !checkingMetric" @click="examining=checkingMetric=false;work=true"><PanelsTopLeft :size="16"/>任务与成果</button>
        </nav>
      </header>
      <ExtractionSheet v-if="!cutoff && status.v2 && (status.available || status.work)" ref="sheet"
        :day="period" :can-compose="status.composePlans && allowDrafts && canInspect" :can-inspect="canInspect && !examining && !busy" :can-work="!!(status.work && WorkPanel && !work && !busy)" @carry="carry" @report="askReport"/>
      <p v-if="warning" class="warning" role="alert">{{ warning }}</p>
      <div v-if="loading" role="status" class="dc-card empty">正在确认可用能力…</div>
      <div v-else-if="!status.available && !(status.work && WorkPanel && !cutoff) && !warning" class="dc-card empty">
        <ShieldCheck :size="36"/><h2>暂未开放智能指引</h2>
        <p>当前账号或环境未开放智能指引。可到报送专题查询已发布口径。</p>
      </div>
      <ContractPanel v-else-if="canInspect && examining" :initial-period="period" :initial-profile="profile"
        :profiles="profiles" :allow-drafts="allowDrafts" :allow-compose="!!status.composePlans" :initial-asset="contractSource || binding?.datasetId || props.datasetId" @collect="collect"
        @period="setMetricDay" />
      <MetricAgent v-else-if="canCheck && checkingMetric" :initial-query="question"
        :initial-period="period" :agent-scope="status.v2" :technical="technical" @period="setMetricDay" @collect="collect"
        @navigate="(section, context)=>emit('navigate',section,context)"/>
      <component :is="WorkPanel" v-else-if="work && status.work && WorkPanel"
        :initial-work-id="pendingWorkId" :dataset-id="workBinding?.datasetId || props.datasetId" :column-name="workBinding?.columnName" :column-id="workBinding?.columnId"
        :item-id="workBinding?.itemId" :period="period" :agent-scope="status.v2" @collect="collect" />
      <div v-else-if="status.available" class="agent-workspace dc-card" :class="{ expanded: historyOpen }">
        <aside class="history-pane">
          <div class="history-head">
            <div class="history-meta">历史会话 <b>{{ recent.length }}</b>
              <button class="mobile" aria-label="关闭历史会话" @click="historyOpen=false"><X :size="17"/></button>
            </div>
            <button class="history-new" :disabled="busy" @click="reset"><Plus :size="18"/>新建对话</button>
            <label class="history-search"><Search :size="16"/>
              <input v-model.trim="search" type="search" aria-label="筛选核对记录" placeholder="搜索核对类型或日期" />
            </label>
          </div>
          <div class="history-scroll">
            <h3>24 小时内的核对</h3>
            <div v-for="r in filtered" :key="r.id" class="history-item" :class="{active:answer?.id===r.id}">
              <button class="history-select" :disabled="busy" :aria-label="r.label+' · '+r.period+' · '+clock(r.createdAt)" @click="replay(r.id)">
                <MessageSquare :size="16"/><span>{{ r.label }}<small>{{r.period}} · {{clock(r.createdAt)}}</small></span>
              </button>
              <button class="remove" title="删除记录，保留审计" aria-label="删除" :disabled="busy" @click="forget(r.id)"><Trash2 :size="15"/></button>
            </div>
            <p v-if="!filtered.length" class="muted">{{rechecking?'正在核验访问范围…':search?'没有匹配的记录':'发起核对后，可在这里继续。'}}</p>
          </div>
          <footer><ShieldCheck :size="15"/>打开时重验授权和版本</footer>
        </aside>
        <section class="chat-shell">
          <header class="chat-model-bar">
            <button class="mobile" aria-label="查看历史会话" @click="historyOpen=true"><History :size="18"/></button>
            <div v-if="status.v2 && profiles.length" class="profile-strip">
              <label><UserRound :size="16"/>岗位视角
                <select :value="profile" :disabled="busy" @change="changeProfile">
                  <option v-for="p in profiles" :key="p.key" :value="p.key">{{p.label}}</option>
                </select>
              </label>
              <span>切换视角只调整回答重点，权限不变</span>
            </div>
            <span class="mode"><i/>{{status.model?'模型仅可标出核对重点':'已发布口径检索 · 按规则匹配'}}</span>
            <button class="clear" :disabled="busy" aria-label="清空本次问答" @click="reset"><Eraser :size="15"/>清空本次问答</button>
          </header>
          <div v-if="cutoff" class="cutoff" role="note"><History :size="15"/>历史依据 · 截至 {{new Date(cutoff).toLocaleString('zh-CN')}} 的资料，仅供复核</div>
          <div class="conversation" :class="{start:landing}">
            <div v-if="landing" class="welcome">
              <div class="welcome-icon" aria-hidden="true"><Sparkles :size="29"/></div>
              <div>
                <h2>想核对哪项业务口径？</h2>
                <p>{{activeProfile?.instruction || '选择统计日期，查找适用的报表、口径和取数字段。'}}</p>
              </div>
            </div>
            <div v-else ref="messages" class="messages">
              <div v-if="submitted && !rechecking" class="user-message">{{submitted}}</div>
              <div v-if="busy" class="working" role="status"><LoaderCircle :size="18"/>{{progress}}</div>
              <div v-if="rechecking" class="answer-skeleton" aria-hidden="true"><i/><i/><i/></div>
              <article v-if="answer" class="response" aria-live="polite">
                <header><Sparkles :size="16"/>{{answer.label}} · {{answer.period}}
                  <span v-if="answer.rightPeriod!==answer.period">对照 {{answer.rightPeriod}}</span>
                </header>
                <h3 :class="{focus: answer.focus==='summary'}">{{answer.summary}}</h3>
                <GuidanceBrief v-if="status.v2" :row="answer" :disabled="busy" @revise="revise"/>
                <div v-if="answer.state==='clarify'" class="clarify">
                  <button v-for="choice in answer.choices" :key="choice.itemId" :disabled="busy || choice.underReview" @click="choose(choice.itemId)">
                    <FileText :size="17"/><span>{{choice.reportCode}} · {{choice.reportName}} · {{choice.geography}} · v{{choice.version}}
                      <small>{{choice.name}} · {{choice.position}} · {{applicable(choice)}}</small>
                      <strong v-if="choice.underReview" class="pending">核定中，暂停引用</strong>
                    </span>
                    <ArrowUpRight :size="16"/>
                  </button>
                </div>
                <template v-else>
                  <div :class="{focus: answer.focus==='notes'}"><p v-for="note in answer.notes" :key="note">{{note}}</p></div>
                  <div v-if="answer.dimensions.length" class="dc-table-wrap" :class="{focus:answer.focus==='dimensions'}">
                    <table class="dc-table">
                      <thead><tr><th>核对维度</th><th>基准</th><th>对照</th><th>结果</th></tr></thead>
                      <tbody><tr v-for="d in answer.dimensions" :key="d.key">
                        <th>{{d.label}}</th><td>{{d.left||'未说明'}}</td><td>{{d.right||'未说明'}}</td>
                        <td :class="{warn:d.status!=='same'}">{{states[d.status]}}</td></tr></tbody>
                    </table>
                  </div>
                  <div :class="{focus:answer.focus==='related'}">
                    <p v-for="r in answer.related" :key="r.itemId">{{r.reportCode}} · {{r.position}} · {{r.name}}<template v-if="technical && r.columnName"> · {{r.columnName}}</template>
                      <strong v-if="r.underReview" class="pending"> · 核定中，暂停引用</strong>
                    </p>
                  </div>
                  <div :class="{focus:answer.focus==='evidence'}">
                    <section v-for="(e,i) in answer.evidence" :key="i" class="evidence">
                      <strong><FileCheck2 :size="17"/>{{e.reportCode}} · {{e.itemCode}} · {{e.name}} · v{{e.version}}</strong>
                      <p>{{applicable(e)}}</p>
                      <p>{{e.sourceTitle}}　{{e.sourceClause}}</p>
                      <p class="mapping"><template v-if="technical && e.tableName && e.columnName">{{e.tableName}}.{{e.columnName}} · </template>{{e.geography}} · {{e.unit}}</p>
                      <small>{{e.citation}}</small>
                      <div class="actions">
                        <button :disabled="busy" @click="bind(e,i)"><MessageSquarePlus :size="15"/>继续核对这一项</button>
                        <button v-if="!cutoff && status.v2 && answer.state==='ready' && binding && !e.underReview" :disabled="busy" @click="addReport(answer,e)">
                          <Plus :size="15"/>加入需求单
                        </button>
                        <button v-if="!cutoff && status.work && WorkPanel && binding && technical && e.datasetId && e.columnName" class="primary" :disabled="busy" @click="work=true">
                          <PanelsTopLeft :size="15"/>起草字段定位草案
                        </button>
                      </div>
                    </section>
                  </div>
                  <button v-if="status.model" :disabled="busy" @click="assist">请模型标出核对重点</button>
                  <p v-if="answer.focus">已依据本次工具结果标出重点。内容以发布记录为准。</p>
                  <div class="actions receipt">
                    <small>仅核对元数据，未读取业务数据，未执行 SQL。</small>
                    <button v-if="status.v2 && answer.state==='ready'" type="button" :disabled="busy" @click="copyAnswer">
                      <Copy :size="15"/>复制核对依据
                    </button>
                    <span v-if="copyNotice" role="status">{{copyNotice}}</span>
                  </div>
                </template>
              </article>
            </div>
            <form class="composer-wrap" aria-label="核对报送依据" @submit.prevent="ask">
              <fieldset :disabled="busy">
                <div class="options">
                  <label>统计日期<input v-model="period" type="date" :disabled="!!cutoff" required @change="commitDay"/></label>
                  <label>核对内容<select v-model="intent" @change="invalidateAnswer">
                    <option value="auto">根据问题选择</option>
                    <option v-for="[key, title] in availableChoices" :key="key" :value="key">{{title}}</option>
                  </select></label>
                  <label v-if="intent==='compare' && selected">对照日期<input type="date" v-model="other" required @change="invalidateAnswer" /></label>
                  <button v-if="selected" class="linked" type="button" aria-label="取消绑定表项" @click="unbind">
                    {{selectedName||'已绑定表项'}}<X :size="14"/>
                  </button>
                </div>
                <small v-if="intent==='compare'">{{selected ? '比较当前表项在两个统计日期的依据。' : '输入同名表项，系统会核对当期两份报表。'}}</small>
                <div class="composer">
                  <textarea ref="composer" v-model="question" aria-label="问题或表项名称" maxlength="500" :required="!selected"
                    rows="2" @keydown.enter.exact="submitKey"
                    :placeholder="selected ? '已带入报送表项，可直接核对或追问依据' : '输入问题或表项名称，例如：地区贷款余额的口径是什么？'" />
                  <button type="submit" class="primary" :disabled="!selected && !question.trim()">
                    <Send :size="16"/>{{ busy ? '正在核验…' : '核对依据' }}
                  </button>
                </div>
                <div class="composer-hint"><span><ShieldCheck :size="14"/>请勿输入客户资料、真实数据或密钥。</span><span>Enter 发送 · Shift + Enter 换行</span></div>
              </fieldset>
            </form>
            <div v-if="landing" class="starters">
              <div class="prompt-heading">从这些问题开始 <small>仅使用已授权元数据</small></div>
              <div v-if="rechecking || suggesting" class="prompt-grid" role="status" aria-label="核验当期表项"><i/><i/></div>
              <div v-else-if="prompts.length" class="prompt-grid">
                <button v-for="item in prompts" :key="item.text" :disabled="busy" @click="usePrompt(item)">
                  <span class="prompt-icon"><component :is="item.icon" :size="20"/></span>
                  <span>{{item.text}}</span><ArrowUpRight :size="16"/>
                </button>
              </div>
              <p v-else class="starter-empty">当前没有推荐问题。可输入表项名称，或调整统计日期查找适用口径。</p>
              <GuidanceLookup v-if="status.v2 && !cutoff" :period="period" :disabled="busy"/>
            </div>
          </div>
        </section>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch, type Component } from 'vue'
import { isAxiosError } from 'axios'
import { ArrowUpRight, BookOpenCheck, Database, Eraser, FileCheck2, FileText, History, ListChecks, LoaderCircle,
  MessageSquare, MessageSquarePlus, MessagesSquare, PanelsTopLeft, Plus, Search, Send, ShieldCheck,
  Sparkles, Trash2, Waypoints, X, Copy, UserRound } from 'lucide-vue-next'
import { http } from '@/api/client'
import type { NavigationRequest, Section } from '@/api/portalNavigation'
import { reportApi, reportError, today, type Report, type ReportPage } from '@/api/scopedReports'
import { guidanceText, permits, profileExamples, sameEvidence, type GuidanceAnswer as Answer, type GuidanceStatus, type ProfileKey } from '@/api/guidance'
import { usePageRecheck } from '@/composables/usePageRecheck'
import ExtractionSheet from './agent/ExtractionSheet.vue'
import type { Reference, ReportBinding, SourceField } from '@/api/extractionSpec'
import GuidanceBrief from './agent/GuidanceBrief.vue'
import GuidanceLookup from './agent/GuidanceLookup.vue'
import {containsSensitiveInput,metadataWarning} from '@/utils/metadataInput'

const ContractPanel = defineAsyncComponent(()=>import('./ScopedContractPanel.vue'))
const MetricAgent = defineAsyncComponent(()=>import('./ScopedMetricAgent.vue'))
const module = Object.values(import.meta.glob<{default: Component}>('./ScopedWorkPanel.vue'))[0]
const WorkPanel = module ? defineAsyncComponent(module) : undefined
type Recent = Pick<Answer,'id'|'label'|'period'> & {createdAt:string}
const props=defineProps<{itemId?:string;itemVersionId?:string;initialPeriod?:string;asOf?:string;initialQuery?:string;runId?:string;datasetId?:string;metricsEnabled?:boolean;initialContract?:boolean;initialWork?:boolean;initialWorkId?:string}>()
const emit=defineEmits<{work:[open:boolean];period:[day:string];navigate:[section:Section, context:NavigationRequest]}>()
const root='/scoped/guidance'
const loading=ref(true), busy=ref(false), warning=ref(''), work=ref(false)
const closed=():GuidanceStatus=>({available:false,work:false,model:false})
const status=ref<GuidanceStatus>(closed())
const profile=ref<ProfileKey>('business')
const profiles=computed(()=>status.value.profiles?.filter(p=>Object.prototype.hasOwnProperty.call(profileExamples,p.key)) || [])
const activeProfile=computed(()=>profiles.value.find(p=>p.key===profile.value))
const technical=computed(()=>permits(status.value,'technical'))
const canCheck=computed(()=>!cutoff.value && status.value.available && !!props.metricsEnabled && permits(status.value,'metric'))
const progress=ref('正在核验授权与适用版本…'),copyNotice=ref('')
const profileParam=()=>status.value.v2?{profile:profile.value}:{}
const versionId=ref(props.itemVersionId)
const cutoff=ref(props.asOf)
let generation=0
let recheckTicket=0
let recheckingAnswerId:string|undefined
const checkingMetric=ref(false),examining=ref(false)
const canInspect=computed(()=>!cutoff.value && status.value.available && status.value.v2===true &&
  status.value.contracts===true && technical.value && permits(status.value,'lineage'))
const allowDrafts=computed(()=>status.value.associationPlans===true && ['draft','sql_generate','sql_validate'].every(k=>permits(status.value,k)))
watch(canInspect,allowed=>{if(!allowed)examining.value=false})
watch(canCheck, allowed=>{if(!allowed)checkingMetric.value=false})
const question=ref(props.initialQuery?.slice(0,500)||''), selected=ref(props.itemId || ''), intent=ref('auto')
const period=ref(props.initialPeriod || today()), other=ref('')
const boundDay=ref(period.value)
const answer=ref<Answer|null>(null), recent=ref<Recent[]>([])
const rechecking=ref(false), hadAnswer=ref(false), suggesting=ref(false)
const landing=computed(()=>!answer.value && (!busy.value || (rechecking.value && !hadAnswer.value)))
const states={same:'一致', different:'不同',unknown:'待核',incomparable:'不可比'}
const choices=[['lookup','查找适用表项'],['source','核对制度出处'],['compare','比较统计口径'],['mapping','核对取数字段'],
  ['join','核对关联约束'],['reconcile','核对勾稽关系'],['impact','核对同源表项'],['gaps','识别依据缺口']]
const availableChoices=computed(()=>choices.filter(([key])=>
  (!['mapping','join'].includes(key) || technical.value) && (key!=='impact' || permits(status.value,'lineage')) &&
  (key!=='gaps' || permits(status.value,'governance'))))
const binding=computed(()=>answer.value?.evidence.length===1 ? answer.value.evidence[0] : undefined)
const workBinding=ref<SourceField>()
const sheet=ref<InstanceType<typeof ExtractionSheet>>()
const contractSource=ref<string>()
function collect(entry:Reference){
  if(!cutoff.value && status.value.v2)sheet.value?.add(entry)
}
function addReport(row:Answer,item:Report){
  if(!row.perspective || row.state!=='ready' || row.evidence.length!==1 || row.rightPeriod!==row.period)return
  collect({kind:'report',id:row.id,period:row.period,revision:row.revision,itemId:item.itemId,
    versionId:item.versionId,profile:row.perspective.key,profileVersion:row.perspective.version})
}
function askReport(item:ReportBinding){
  if(busy.value || !status.value.available || cutoff.value || !status.value.v2)return
  work.value=checkingMetric.value=examining.value=false
  reset()
  selected.value=item.itemId
  versionId.value=item.versionId
  intent.value='source'
  void ask()
}
function carry(target:'work'|'contract',field:SourceField){
  if(busy.value || !technical.value || cutoff.value)return
  if(target==='work' && status.value.work && WorkPanel && !work.value){
    checkingMetric.value=examining.value=false
    work.value=true
    // Override the ordinary single-report suggestion only for this explicit hand-off.
    workBinding.value=field
  }else if(target==='contract' && canInspect.value && !examining.value){
    contractSource.value=field.datasetId
    checkingMetric.value=work.value=false
    examining.value=true
  }
}
watch(examining,open=>{if(!open)contractSource.value=undefined})
const pendingWorkId=ref(props.initialWork?props.initialWorkId:undefined)
watch(()=>props.initialWork,requested=>{
  pendingWorkId.value=requested?props.initialWorkId:undefined
  if(loading.value || cutoff.value)return
  if(requested && status.value.work && WorkPanel){
    checkingMetric.value=examining.value=false
    work.value=true
  }else if(!requested && status.value.available)work.value=false
})
// Revalidating a hidden answer must not reset the open task editor.
watch(work,open=>{
  if(!open)pendingWorkId.value=undefined
  emit('work',open)
  const row=binding.value
  workBinding.value=open && row && technical.value && row.datasetId && row.columnName?
    {datasetId:row.datasetId,columnId:row.columnId,columnName:row.columnName,itemId:row.itemId}:undefined
},{flush:'sync'})
const messages=ref<HTMLElement>(), composer=ref<HTMLTextAreaElement>()
const selectedName=ref(''), submitted=ref(''), historyOpen=ref(false), search=ref('')
const filtered=computed(()=>recent.value.filter(r=>(r.label+' '+r.period).includes(search.value)))
const clock=(at:string)=>new Date(at).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false})

// Only the short-lived guidance index is used as history. Never cache raw question text on disk.
const published = ref<string[]>([])
const suggestionRefresh=ref(0)
watch([period,()=>status.value.available,work,()=>status.value.v2,checkingMetric,cutoff,suggestionRefresh,examining],async ([day,allowed,onTask,v2,onMetric],_,cancel)=>{
  published.value=[]
  suggesting.value=false
  if(!allowed || onTask || onMetric || examining.value || !day)return
  suggesting.value=true
  let expired=false
  cancel(()=>{expired=true})
  try {
    const page=v2 ? (await http.get<ReportPage<Report>>('/scoped/agent/report-items',{params:{period:day,offset:0,limit:12,asOf:cutoff.value}})).data
      : await reportApi.items({period:day},0,12)
    if(!expired) published.value=Array.from(new Set(page.data.filter(r=>!r.underReview).map(r=>r.name))).filter(name=>name.length<=120)
  } catch { /* A suggestion failure must not block a direct question. */ }
  finally {if(!expired)suggesting.value=false}
},{immediate:true})
const prompts=computed(()=>{
  const names=published.value
  if(status.value.v2) {
    if(!names.length)return []
    const examples=profile.value==='developer' && !technical.value?profileExamples.business:profileExamples[profile.value]
    return examples.map((text,i)=>({icon:i?BookOpenCheck:FileText,intent:'auto',text:names[i%names.length]+text}))
  }
  if(!names.length)return []
  return [
    {icon:Database,intent:'mapping',text:names[0]+'的取数字段是什么？'},
    {icon:BookOpenCheck,intent:'lookup',text:names[1%names.length]+'的口径是什么？'},
    {icon:FileText,intent:'source',text:names[2%names.length]+'的依据是什么？'},
    {icon:Waypoints,intent:'reconcile',text:names[3%names.length]+'如何勾稽？'},
  ]
})
function usePrompt(item:{intent:string;text:string}){
  intent.value=item.intent
  question.value=item.text
  composer.value?.focus()
}
function submitKey(event:KeyboardEvent){
  if(event.isComposing)return
  event.preventDefault()
  composer.value?.form?.requestSubmit()
}
function unbind(){
  versionId.value=undefined
  selected.value=selectedName.value=other.value=''
  invalidateAnswer()
}
function reset(){unbind();question.value='';warning.value='';intent.value='auto';historyOpen.value=false}
function bind(row:Report,i:number){
  period.value=(i ? answer.value?.rightPeriod : answer.value?.period) || period.value
  selected.value=row.itemId;versionId.value=row.versionId;boundDay.value=period.value
  selectedName.value=row.name;question.value='';intent.value='source';warning.value=''
  emit('period',period.value)
  if(status.value.v2)invalidateAnswer()
  composer.value?.focus()
}
function invalidateAnswer() {
  answer.value=null
  copyNotice.value=''
  submitted.value=''
}
function commitDay() {
  if(period.value!==boundDay.value) {
    // The stable item can be revisited on another day. Do not reuse its old version.
    versionId.value=undefined
    selectedName.value=''
    boundDay.value=period.value
    invalidateAnswer()
  }
  if(period.value)emit('period',period.value)
}
function setMetricDay(day:string) {
  period.value=day
  commitDay()
}
function revise(){
  const previous=answer.value
  if(!previous)return
  const original=submitted.value || previous.evidence[0]?.name || ''
  unbind()
  question.value=original
  intent.value='auto'
  copyNotice.value=''
  warning.value='已清除原判断。请调整统计日、表项或核对内容，再次核对。'
  composer.value?.focus()
}
function revoke() {
  reset()
  recent.value=[]
  published.value=[]
  status.value=closed()
  work.value=checkingMetric.value=false
}
function failure(cause:unknown) {
  const code=isAxiosError(cause)?cause.response?.status:0
  invalidateAnswer()
  if(code===401 || code===403)revoke()
  if(code===404 || code===410 || code===409)unbind()
  warning.value=reportError(cause)
}
async function update(run:()=>Promise<Answer|null>,label='正在核验授权与适用版本…'){
  if(busy.value)return
  const ticket=++generation
  busy.value=true
  warning.value=copyNotice.value=''
  progress.value=label
  try {
    const result=await run()
    if(ticket!==generation)return
    if(result?.perspective && result.perspective.key!==profile.value)throw Error('Profile changed')
    answer.value=result
    if(result) {
      const asOf=result.assumptions?.find(item=>item.label==='资料截止日')?.value
      if(asOf)cutoff.value=asOf
      period.value=boundDay.value=result.period
      emit('period',result.period)
    }
    progress.value='正在刷新核对记录…'
    const rows=(await http.get<{data:Recent[]}>(root)).data.data
    if(ticket===generation)recent.value=rows
  } catch(e) {
    if(ticket===generation)failure(e)
  } finally {
    if(ticket===generation) {
      busy.value=false
      await nextTick()
      if(messages.value)messages.value.scrollTop=0
    }
  }
}
async function ask(){
  if(busy.value || !period.value || !status.value.available)return
  if(containsSensitiveInput(question.value)){warning.value=metadataWarning;return}
  commitDay()
  invalidateAnswer()
  submitted.value=question.value.trim()
  const input={requestKey:crypto.randomUUID(),period:period.value,question:question.value,
    intent:intent.value,itemId:selected.value||undefined,...profileParam(),
    itemVersionId:status.value.v2 && selected.value ? versionId.value : undefined,
    asOf:status.value.v2 ? cutoff.value : undefined,
    query:status.value.v2 && prompts.value.some(p=>p.text===question.value)
      ? published.value.filter(n=>question.value.startsWith(n)).sort((a,b)=>b.length-a.length)[0] : undefined,
    rightPeriod:intent.value==='compare' && selected.value ? other.value : undefined}
  await update(async()=> (await http.post<{data:Answer}>(root,input)).data.data)
  const result=answer.value
  if(!result){submitted.value='';return}
  question.value=''
  if(selected.value) {
    const match=result.evidence.find(r=>r.itemId===selected.value)
    selectedName.value=match?.name || ''
    versionId.value=match?.versionId
  }
}
function applicable(row:Report){
  return '口径适用期 ' + row.validFrom + (row.validTo ? ' 至 ' + row.validTo + ' 前' : ' 起')
}
function choose(itemId:string){
  const row=answer.value!
  const data={requestKey:crypto.randomUUID(),revision:row.revision,itemId,...profileParam()}
  const decide=async()=> (await http.post(root+'/'+encodeURIComponent(row.id)+'/decisions',data)).data.data
  answer.value=null
  return update(async()=>{
    try {return await decide()}
    catch(e){
      // The original receipt may have been lost. Same key, same revision, one retry only.
      if(!isAxiosError(e) || (e.response && ![502,503,504].includes(e.response.status))) throw e
      return decide()
    }
  },'正在重新核对所选表项…')
}
async function readAnswer(id:string) {
  const result=(await http.get<{data:Answer}>(root+'/'+encodeURIComponent(id),{params:profileParam()})).data.data
  if(result.id!==id)throw Error('Unexpected guidance receipt')
  return result
}
function replay(id:string){
  reset()
  cutoff.value=props.asOf
  return update(()=>readAnswer(id),'正在复核原统计日、授权与依据版本…')
}
async function changeProfile(e:Event) {
  const key=(e.target as HTMLSelectElement).value as ProfileKey
  if(busy.value || !profiles.value.some(p=>p.key===key) || key===profile.value)return
  profile.value=key
  const previous=answer.value
  if(!previous)return
  answer.value=null
  await update(()=>readAnswer(previous.id),'正在按新视角重新核对依据…')
}
async function copyAnswer(){
  const prior=answer.value
  if(!prior || busy.value || prior.state!=='ready')return
  const ticket=++generation
  busy.value=true
  progress.value='复制前正在复核授权、口径与版本…'
  copyNotice.value=warning.value=''
  answer.value=null
  try {
    const current=await readAnswer(prior.id)
    if(ticket!==generation)return
    if(!sameEvidence(prior,current)){
      unbind()
      warning.value='核对依据或版本已变化，未复制。请重新核对。'
      return
    }
    answer.value=current
    try {
      await navigator.clipboard.writeText(guidanceText(current))
      if(ticket===generation)copyNotice.value='已复制本次核对依据。'
    } catch {
      if(ticket===generation)copyNotice.value='未能写入剪贴板，请检查浏览器权限。'
    }
  } catch(e) {if(ticket===generation)failure(e)}
  finally {if(ticket===generation)busy.value=false}
}
function assist(){ return update(async()=> (await http.post(root+'/'+answer.value!.id+'/assist')).data.data) }
function forget(id:string){
  return update(async()=>{
    await http.delete(root+'/'+encodeURIComponent(id))
    if(answer.value?.id===id)reset()
    return answer.value
  })
}
async function readStatus(){
  const result=(await http.get<{data:GuidanceStatus}>(root+'/status')).data.data
  if(status.value.v2 && !result.v2)throw Error('Data scope changed')
  return result
}
function applyStatus(result:GuidanceStatus){
  status.value={...result,available:result.available && permits(result,'guidance'),
    work:result.work && permits(result,'technical') && permits(result,'task')}
  if(!profiles.value.some(p=>p.key===profile.value))profile.value=profiles.value[0]?.key || 'business'
  if(!status.value.available) {
    reset()
    recent.value=[]
    checkingMetric.value=false
  }
  if(!status.value.work || cutoff.value)work.value=false
  else if(!status.value.available)work.value=true
}
usePageRecheck(async()=>{
  if(loading.value || !status.value.v2)return
  const stamp=++recheckTicket
  // Focus and visibility events can arrive in separate turns. Keep only the
  // receipt id across overlapping checks, never the previously rendered answer.
  const id=answer.value?.id || recheckingAnswerId
  recheckingAnswerId=id
  hadAnswer.value=!!id
  rechecking.value=true
  const ticket=++generation
  answer.value=null
  selectedName.value=''
  recent.value=[]
  published.value=[]
  busy.value=true
  progress.value='正在重新核验访问范围…'
  try {
    const current=await readStatus()
    if(stamp!==recheckTicket || ticket!==generation)return
    applyStatus(current)
    ++suggestionRefresh.value
    if(!status.value.available)return
    busy.value=false
    await update(()=>id?readAnswer(id):Promise.resolve(null),'正在核验当前记录…')
    if(selected.value && answer.value)selectedName.value=(answer.value as Answer).evidence.find(e=>e.itemId===selected.value)?.name || ''
  } catch(e) {
    if(stamp===recheckTicket) {revoke();warning.value=reportError(e)}
  } finally {
    if(stamp===recheckTicket){rechecking.value=false;recheckingAnswerId=undefined}
    if(ticket===generation)busy.value=false
  }
})
onBeforeUnmount(()=>{++generation;++recheckTicket})
onMounted(async()=>{
  try {
    applyStatus(await readStatus())
    if(props.asOf && !status.value.v2){revoke();warning.value='此环境不支持历史依据核对。';return}
    const requestContract=props.initialContract && !!props.datasetId && !props.initialWork && !props.itemId && !cutoff.value
    if(requestContract && canInspect.value)examining.value=true
    else if(requestContract)warning.value='当前账号无法核对该表的关联，请检查技术资料与血缘权限。'
    work.value=!cutoff.value && status.value.work && !!WorkPanel && (!status.value.available || !!props.initialWork || !requestContract && !!props.datasetId && !props.itemId)
    if(status.value.available){
      if(!work.value && props.runId && /^[a-f0-9-]{36}$/i.test(props.runId))await replay(props.runId)
      else if(!work.value && selected.value)await ask()
      else if(!warning.value)await update(async()=>null)
    }
  }catch(e){warning.value=reportError(e)}finally{loading.value=false}
})
</script>
<style scoped>
.agent-screen{height:calc(100dvh - var(--dc-topbar));min-height:625px;padding:18px 0 22px}
.agent-page{height:100%;display:flex;flex-direction:column}
.agent-head,.history-meta,.chat-model-bar,.prompt-heading,.options,.composer-hint,.actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.agent-head{justify-content:space-between;padding:0 0 16px}
.agent-head h1{display:flex;align-items:center;gap:10px;font-size:24px;font-weight:760;color:var(--dc-text);margin:0}
.agent-head h1 span{font-size:17px;font-weight:550;color:var(--dc-text-2)}
button{display:inline-flex;align-items:center;justify-content:center;gap:7px;color:#31598d;cursor:pointer;background:none;border:0;border-radius:8px;padding:8px;font-size:13px;font-weight:600}
button:hover{background:#e9f2ff;color:var(--dc-primary-strong)}
button:disabled{opacity:.55;cursor:not-allowed}
.clarify button:disabled:has(.pending){opacity:1;background:#fbfbfd;color:#657690}
button svg{flex:none}
.agent-screen.metric-screen{height:auto;min-height:calc(100dvh - var(--dc-topbar))}
nav{display:flex;flex-wrap:wrap;background:#e6edf8;border:1px solid #d8e4f5;border-radius:11px;padding:4px;gap:2px}
nav button{border:1px solid transparent;padding:8px 14px;font-size:14px}
nav [aria-pressed=true]{background:white;border-color:#c4d6f3;color:var(--dc-primary);box-shadow:0 3px 9px #2157a71c}
.agent-workspace{flex:1;min-height:460px;display:grid;grid-template-columns:clamp(225px,18vw,280px) minmax(0,1fr);border:1px solid var(--dc-border);border-radius:16px;box-shadow:var(--dc-shadow-sm);overflow:hidden;position:relative}
.history-pane,.chat-shell{min-height:0;min-width:0;display:flex;flex-direction:column}
.history-pane{background:#f8faff;border-right:1px solid var(--dc-border)}
.history-head{padding:17px 14px 14px;border-bottom:1px solid #d9e5f6}
.history-meta{justify-content:space-between;color:#34547d;font-size:16px;font-weight:780;margin-bottom:10px}
.history-meta b{background:#e1edff;color:#2868d9;font-size:13px;border-radius:30px;padding:1px 9px}
.history-new,.primary{color:white;background:var(--dc-primary);box-shadow:0 3px 6px #2d68d11a;border-radius:10px;font-size:14px;font-weight:700;padding:9px 14px}
.history-new{width:100%}
.history-new:hover,.primary:hover{color:white;background:#1e60db}
.history-search{display:flex;align-items:center;gap:7px;margin-top:12px;padding:8px 10px;color:#648597;background:white;border:1px solid #cfdef3;border-radius:9px}
.history-search input{width:100%;min-width:0;border:0;outline:0;color:#26426d;font-size:13px}
.history-scroll,.messages{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}
.history-scroll{padding:12px 9px}
.history-scroll h3,.muted{font-size:12px;color:#667f9f;margin:4px 10px 8px}
.history-item{display:flex;align-items:center;gap:3px;border:1px solid transparent;border-radius:10px;margin-bottom:5px}
.history-item:hover{background:#e7f1ff;border-color:#c9dcfa}
.history-item.active{background:#dbeaff;border-color:#adcbf4;box-shadow:inset 4px 0 #3776e9}
.history-select{flex:1;justify-content:flex-start;text-align:left;color:#375476;padding:10px 5px 10px 10px}
.history-select small{display:block;font-size:12px;color:#576f8f;font-weight:500;margin-top:2px}
.remove{margin-right:5px;color:#788ea9}
.remove:hover{background:white;color:var(--dc-danger)}
.history-pane footer,.composer-hint span,.mode,.evidence strong,.response header,.working{display:flex;align-items:center;gap:7px}
.history-pane footer{border-top:1px solid #d9e7fa;justify-content:center;color:#627b9d;font-size:12px;padding:12px}
.chat-model-bar{padding:12px 20px;border-bottom:1px solid var(--dc-border);background:#fff}
.mode{color:#466984;font-size:13px;margin-left:auto}
.mode i{width:7px;height:7px;border-radius:50%;background:#149779;box-shadow:0 0 0 3px #e2f4ed}
.clear{color:#506a89}
.conversation{flex:1;display:flex;flex-direction:column;min-height:0;overflow:hidden;--content:min(100%,clamp(830px,57vw,1100px))}
.conversation.start{overflow:auto;padding:clamp(22px,4vh,60px) clamp(18px,4vw,80px);background:radial-gradient(ellipse 95% 74% at 55% -20%,#e5efff,transparent),#fff}
.welcome,.starters,.start .composer-wrap,fieldset{width:var(--content);margin-inline:auto}
.welcome{display:flex;align-items:center;gap:17px;margin-top:auto;padding-bottom:24px}
.welcome-icon{display:grid;place-items:center;flex:none;color:white;width:56px;height:56px;border-radius:17px;background:linear-gradient(135deg,#1749cc,#4e89fb 68%,#7ebbff);box-shadow:0 7px 17px #2d6bd52e,inset 0 1px 2px #ffffff71}
.welcome h2{color:var(--dc-text);font-size:clamp(24px,1.7vw,30px);line-height:1.4;letter-spacing:-.01em;font-weight:750;margin:0}
.welcome p{color:var(--dc-text-2);font-size:14px;line-height:1.65;margin:5px 0 0}
.starters{margin-bottom:auto;padding-top:26px}
.prompt-heading{justify-content:space-between;text-align:left;margin:0 1px 12px;color:#36567e;font-size:14px;font-weight:680}
.prompt-heading small{font-weight:500;color:#576f8f;font-size:12px}
.prompt-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.prompt-grid button,.prompt-grid i,.starter-empty{min-height:76px;border:1px solid var(--dc-border);border-radius:12px;background:#fff}
.prompt-grid button{--color:#3465dc;--soft:#eaf2ff;gap:12px;text-align:left;padding:14px;color:#223e64;font-size:14px;font-weight:600;line-height:1.65;overflow-wrap:anywhere}
.starter-empty{padding:14px;color:var(--dc-text-2);margin:0;display:flex;align-items:center}
.answer-skeleton,.messages>.working,.response{width:var(--content);margin-inline:auto}
.answer-skeleton i,.prompt-grid i{display:block;background:linear-gradient(100deg,#f0f5fb,#f8fafd);border-color:#edf3fa}
.answer-skeleton i{height:18px;margin-top:16px;border-radius:6px}
.answer-skeleton i:last-child{width:58%}
.messages{padding:22px clamp(16px,2.4vw,40px);overflow-wrap:anywhere}
.prompt-grid button:hover{border-color:var(--color);background:#f2f7ff;box-shadow:0 3px 8px #2664b70d}
.prompt-grid button>span:nth-child(2){flex:1}
.prompt-icon{display:grid;place-items:center;width:38px;height:38px;flex:none;border-radius:10px;background:var(--soft);color:var(--color)}
.prompt-grid button:nth-child(2){--soft:#efeaff;--color:#7d65d2}
.prompt-grid button:nth-child(3){--soft:#e3f7ff;--color:#1486b7}
.prompt-grid button:nth-child(4){--soft:#e4f7ef;--color:#0e8c6a}
.user-message{margin:0 0 18px auto;width:fit-content;max-width:88%;padding:10px 17px;background:#e9f2ff;border-radius:14px 14px 3px 14px;white-space:pre-wrap;color:#234d8c}
.messages>.working{margin-block:8px}
.response header,.working{color:#316cd7;font-size:14px;font-weight:680;flex-wrap:wrap}
.response h3{font-size:19px;line-height:1.6;margin:9px 0}
.response p,.response small{color:#4c6589;line-height:1.75;margin:6px 0}
.clarify{display:grid;gap:9px}
.clarify button{justify-content:flex-start;text-align:left}
.clarify button svg:last-child{margin-left:auto}
.clarify small{display:block;margin-top:4px;color:#526b8c;font-weight:500}
.clarify button,.actions button:not(.primary){border:1px solid #c7daf5;padding:9px 12px}
.dc-table{min-width:475px}
.dc-table td,.dc-table th{font-size:13px;padding:9px 12px}
.dc-table .warn,.warning,.pending{color:#974308}
.evidence{padding:15px 18px;border:1px solid #cedff6;background:linear-gradient(100deg,#f1f7ff,#fafcff);border-radius:13px;margin:16px 0}
.evidence strong{color:#254f90}
.evidence .mapping{font:13px/1.65 var(--dc-mono);color:#27589e}
.actions{margin-top:12px}
.focus,.history-search:focus-within{outline:2px solid #3d79ce;outline-offset:2px}
.composer-wrap{padding:14px clamp(16px,2.4vw,40px);border-top:1px solid var(--dc-border);background:white}
.start .composer-wrap{padding:0;border:0;background:transparent}
.start .composer{min-height:116px;padding:16px 16px 13px 18px;border-radius:16px;border-color:#9ebcf3;box-shadow:0 8px 26px #2a60b214}
.start .composer textarea{align-self:stretch;font-size:16px}
.start .composer-hint{margin-top:10px}
.composer .primary{flex:none;min-height:39px}

fieldset{border:0;padding:0;min-width:0}
.options{gap:8px 13px;margin-bottom:9px;font-size:13px;color:#4f6787}
.options label{display:inline-flex;align-items:center;gap:7px}
.options input,.options select,.linked{font:inherit;color:#274c7e;border:1px solid #ccdef6;border-radius:8px;padding:5px 8px;background:white;min-height:33px}
.linked{color:#1a58b8;background:#edf5ff;max-width:100%;overflow-wrap:anywhere}
fieldset>small{display:block;color:#586f92;margin:0 0 9px}
.composer{display:flex;align-items:flex-end;gap:8px;padding:9px 10px 9px 14px;border:1px solid #9cbef0;border-radius:14px;background:white;box-shadow:0 7px 25px #2b6bd31b}
.composer:focus-within{border-color:#5590ef;box-shadow:0 0 0 4px #2563eb14,0 9px 25px #2458a31a}
.composer textarea{flex:1;min-width:0;border:0;outline:0;resize:none;color:#213e68;line-height:1.6;background:transparent}
.composer textarea::placeholder{color:#627998}
.composer-hint{justify-content:space-between;color:#526e8f;font-size:12px;margin:7px 1px 0}
.warning{margin:0 0 10px;padding:9px 15px;background:#fffaea;border-radius:8px}
.empty{text-align:center;padding:65px 12px;color:#506681}
.empty h2{color:#224474;margin:10px}
.mobile{display:none}
@media(max-height:800px){
  .agent-screen{padding:10px 0 14px}.agent-head{padding-bottom:10px}
  .conversation.start{padding-block:20px}.welcome{padding-bottom:14px}.starters{padding-top:16px}
  .start .composer{min-height:90px}.prompt-grid button{min-height:64px;padding:10px}
}
@media(max-width:1160px){
  nav button{font-size:13px;padding:7px 8px}.profile-strip span{display:none}
}
@media(max-width:960px){
  .agent-workspace{grid-template-columns:minmax(0,1fr)}.history-pane{display:none}
  .expanded .history-pane{display:flex;position:absolute;inset:0 auto 0 0;width:min(290px,93%);z-index:2;box-shadow:0 6px 25px #133b7226}
  .mobile{display:grid}
}
@media(max-width:730px){
  .agent-screen{padding:10px 0;min-height:700px}.agent-head h1{font-size:20px}.agent-head h1 span{font-size:15px}
  .agent-head{padding-bottom:10px}.chat-model-bar{padding:8px;gap:5px}.messages{padding:12px}.clear{margin-left:auto}
  nav{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));width:100%}
  .conversation.start{padding:18px 14px}.welcome{gap:10px;padding-bottom:16px}
  .welcome h2{font-size:19px}.welcome p{font-size:13px}.welcome-icon{width:40px;height:40px;border-radius:12px}.welcome-icon svg{width:22px}
  .starters{padding-top:17px}.prompt-grid{gap:7px;grid-template-columns:1fr}
  .prompt-grid button{font-size:13px;padding:8px;gap:8px;min-height:52px}.prompt-icon{width:30px;height:30px}
  .mode,.composer-hint span:last-child,.prompt-heading small{display:none}
  .composer-wrap{padding:10px}.start .composer,.composer{padding:10px;flex-wrap:wrap}
  .start .composer textarea,.composer textarea{font-size:14px}.composer .primary{padding:8px 10px}
  .options{font-size:12px;gap:6px}.options label{gap:4px}.options input,.options select{max-width:130px}
}
@media(max-width:480px){
  .start .composer textarea{flex-basis:100%;height:64px}.start .composer button{margin-left:auto}
  .chat-model-bar .clear{font-size:0;gap:0}.chat-model-bar .clear svg{width:18px;height:18px}
}
.cutoff{display:flex;align-items:center;gap:7px;padding:8px 20px;color:#845307;background:#fff8e8;font-size:13px}
.profile-strip,.profile-strip label{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.profile-strip{gap:12px;color:#536c8b;font-size:12px}
.profile-strip label{color:#27486e;font-size:13px;font-weight:600}
.profile-strip select{background:#edf4ff;color:#1e55b5;font:inherit;border:1px solid #c6dcfa;border-radius:8px;min-height:33px;padding:4px 9px;cursor:pointer}
.profile-strip select:focus-visible,.response button:focus-visible,.prompt-grid button:focus-visible{outline:3px solid #5a89d9;outline-offset:2px}
.receipt{padding:12px 0;border-top:1px solid #e1eaf8;font-size:13px;color:#365a86}
.receipt button{margin-left:auto}
@media(max-width:560px){.profile-strip{gap:4px 9px}.profile-strip label{gap:5px}.profile-strip span{font-size:11px}.receipt button{margin-left:0}}
</style>
