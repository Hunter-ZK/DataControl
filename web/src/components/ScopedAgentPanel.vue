<template>
  <section class="dc-page agent-screen" :class="{'metric-screen': checkingMetric || examining}" aria-label="报送指引">
    <div class="dc-container agent-page">
      <header class="agent-head">
        <div>
          <span class="dc-eyebrow">✦ DATA INTELLIGENCE COPILOT</span>
          <h1>DataAgent <span>智能工作台</span></h1>
        </div>
        <nav v-if="!cutoff && ((status.work && WorkPanel) || canCheck || canInspect)" aria-label="工作区">
          <button v-if="status.available" :disabled="busy" :aria-pressed="!work && !checkingMetric && !examining" @click="examining=checkingMetric=work=false"><MessagesSquare :size="16"/>口径问答</button>
          <button v-if="canCheck" :disabled="busy" :aria-pressed="checkingMetric" @click="examining=work=false;checkingMetric=true"><ListChecks :size="16"/>指标复用</button>
          <button v-if="canInspect" :disabled="busy" :aria-pressed="examining" @click="checkingMetric=work=false;examining=true"><Waypoints :size="16"/>关联核对</button>
          <button v-if="status.work && WorkPanel" :disabled="busy" :aria-pressed="work && !checkingMetric" @click="examining=checkingMetric=false;work=true"><PanelsTopLeft :size="16"/>任务与成果</button>
        </nav>
      </header>
      <p v-if="warning" class="warning" role="alert">{{ warning }}</p>
      <div v-if="loading" role="status" class="dc-card empty">正在确认可用能力…</div>
      <div v-else-if="!status.available && !(status.work && WorkPanel) && !warning" class="dc-card empty">
        <ShieldCheck :size="36"/><h2>暂未开放智能指引</h2>
        <p>当前账号或环境未开放智能指引。可到报送专题查询已发布口径。</p>
      </div>
      <ContractPanel v-else-if="canInspect && examining" :initial-period="period" :initial-profile="profile"
        :profiles="profiles" :allow-drafts="allowDrafts" :initial-asset="binding?.datasetId || props.datasetId"
        @period="setMetricDay" />
      <MetricAgent v-else-if="canCheck && checkingMetric" :initial-query="question"
        :initial-period="period" :agent-scope="status.v2" :technical="technical" @period="setMetricDay"
        @navigate="(section, context)=>emit('navigate',section,context)"/>
      <component :is="WorkPanel" v-else-if="work && status.work && WorkPanel"
        :dataset-id="workBinding?.datasetId || props.datasetId" :column-name="workBinding?.columnName" :column-id="workBinding?.columnId"
        :item-id="workBinding?.itemId" :period="period" :agent-scope="status.v2" />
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
            <p v-if="!filtered.length" class="muted">{{search?'没有匹配的记录':'暂无记录'}}</p>
          </div>
          <footer><ShieldCheck :size="15"/>打开时重验授权和版本</footer>
        </aside>
        <section class="chat-shell">
          <header class="chat-model-bar">
            <button class="mobile" aria-label="查看历史会话" @click="historyOpen=true"><History :size="18"/></button>
            <strong><span class="model-mark"><Sparkles :size="19"/></span>DataAgent</strong>
            <span class="mode"><i/>{{status.model?'已开放模型协助':'已发布口径检索'}}</span>
            <button class="clear" :disabled="busy" aria-label="清空当前页面" @click="reset"><Eraser :size="15"/>清空当前页面</button>
          </header>
          <div v-if="status.v2 && profiles.length" class="profile-strip">
            <label><UserRound :size="16"/>岗位视角
              <select :value="profile" :disabled="busy" @change="changeProfile">
                <option v-for="p in profiles" :key="p.key" :value="p.key">{{p.label}}</option>
              </select>
            </label>
            <span>只调整回答重点，权限不变</span>
          </div>
          <div v-if="cutoff" class="cutoff" role="note"><History :size="15"/>历史依据 · 截至 {{new Date(cutoff).toLocaleString('zh-CN')}} 的资料，仅供复核</div>
          <div ref="messages" class="messages">
            <div v-if="!answer && !busy" class="welcome">
              <div class="welcome-constellation" aria-hidden="true">
                <span class="constellation-orbit"></span><span class="constellation-orbit orbit-second"></span>
                <i class="dot-a"></i><i class="dot-b"></i><i class="dot-c"></i>
              </div>
              <div class="welcome-icon"><Sparkles :size="36"/></div>
              <span class="welcome-label">YOUR DATA COPILOT</span>
              <h2>今天，想探索什么数据？</h2>
              <p>{{activeProfile?.instruction || '选择统计日期，查找适用的报表、口径和取数字段。'}}</p>
              <template v-if="prompts.length">
                <div class="prompt-heading">从这些问题开始 <small>{{published.length?'来自当期已发布表项 · 可编辑':'问题示例 · 请补充表项名称'}}</small></div>
                <div class="prompt-grid">
                  <button v-for="item in prompts" :key="item.intent" @click="usePrompt(item)">
                    <span class="prompt-icon"><component :is="item.icon" :size="22"/></span>
                    <span>{{item.text}}</span><ArrowUpRight :size="16"/>
                  </button>
                </div>
              </template>
              <GuidanceLookup v-if="status.v2 && !cutoff" :period="period"/>
            </div>
            <div v-if="submitted" class="user-message">{{submitted}}</div>
            <div v-if="busy" class="working" role="status"><LoaderCircle :size="18"/>{{progress}}</div>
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
import GuidanceBrief from './agent/GuidanceBrief.vue'
import GuidanceLookup from './agent/GuidanceLookup.vue'
import {containsSensitiveInput,metadataWarning} from '@/utils/metadataInput'

const ContractPanel = defineAsyncComponent(()=>import('./ScopedContractPanel.vue'))
const MetricAgent = defineAsyncComponent(()=>import('./ScopedMetricAgent.vue'))
const module = Object.values(import.meta.glob<{default: Component}>('./ScopedWorkPanel.vue'))[0]
const WorkPanel = module ? defineAsyncComponent(module) : undefined
type Recent = Pick<Answer,'id'|'label'|'period'> & {createdAt:string}
const props=defineProps<{itemId?:string;itemVersionId?:string;initialPeriod?:string;asOf?:string;initialQuery?:string;runId?:string;datasetId?:string;metricsEnabled?:boolean}>()
const emit=defineEmits<{period:[day:string];navigate:[section:Section, context:NavigationRequest]}>()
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
const states={same:'一致', different:'不同',unknown:'待核',incomparable:'不可比'}
const choices=[['lookup','查找适用表项'],['source','核对制度出处'],['compare','比较统计口径'],['mapping','核对取数字段'],
  ['join','核对关联约束'],['reconcile','核对勾稽关系'],['impact','核对同源表项'],['gaps','识别依据缺口']]
const availableChoices=computed(()=>choices.filter(([key])=>
  (!['mapping','join'].includes(key) || technical.value) && (key!=='impact' || permits(status.value,'lineage')) &&
  (key!=='gaps' || permits(status.value,'governance'))))
const binding=computed(()=>answer.value?.evidence.length===1 ? answer.value.evidence[0] : undefined)
const workBinding=ref<Pick<Report,'datasetId'|'columnId'|'columnName'|'itemId'>>()
// Revalidating a hidden answer must not reset the open task editor.
watch(work,open=>{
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
  if(!allowed || onTask || onMetric || examining.value || !day)return
  let expired=false
  cancel(()=>{expired=true})
  try {
    const page=v2 ? (await http.get<ReportPage<Report>>('/scoped/agent/report-items',{params:{period:day,offset:0,limit:12,asOf:cutoff.value}})).data
      : await reportApi.items({period:day},0,12)
    if(!expired) published.value=Array.from(new Set(page.data.filter(r=>!r.underReview).map(r=>r.name))).filter(name=>name.length<=120)
  } catch { /* A suggestion failure must not block a direct question. */ }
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
  if(!status.value.work)work.value=false
  else if(!status.value.available)work.value=true
}
usePageRecheck(async()=>{
  if(loading.value || !status.value.v2)return
  const stamp=++recheckTicket
  const previous=answer.value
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
    await update(()=>previous?readAnswer(previous.id):Promise.resolve(null),'正在核验当前记录…')
    if(selected.value && answer.value)selectedName.value=(answer.value as Answer).evidence.find(e=>e.itemId===selected.value)?.name || ''
  } catch(e) {
    if(stamp===recheckTicket) {revoke();warning.value=reportError(e)}
  } finally {if(ticket===generation)busy.value=false}
})
onBeforeUnmount(()=>{++generation;++recheckTicket})
onMounted(async()=>{
  try {
    applyStatus(await readStatus())
    if(props.asOf && !status.value.v2){revoke();warning.value='此环境不支持历史依据核对。';return}
    work.value=status.value.work && (!status.value.available || !!props.datasetId && !props.itemId)
    if(status.value.available){
      if(props.runId && /^[a-f0-9-]{36}$/i.test(props.runId))await replay(props.runId)
      else if(selected.value)await ask()
      else await update(async()=>null)
    }
  }catch(e){warning.value=reportError(e)}finally{loading.value=false}
})
</script>
<style scoped>
.agent-screen{height:calc(100dvh - var(--dc-topbar));min-height:625px;padding:15px 0 17px;background:radial-gradient(ellipse 820px 550px at 89% -10%,rgba(109,169,255,.2),transparent 76%),linear-gradient(165deg,#edf4ff,#f2f6ff 60%,#edf5ff)}
.agent-page{width:min(calc(100% - 34px),1540px);height:100%;display:flex;flex-direction:column}
.agent-head,.history-meta,.chat-model-bar,.prompt-heading,.options,.composer-hint,.actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.agent-head{justify-content:space-between;padding:0 4px 13px}
.agent-head .dc-eyebrow{font-size:12px;letter-spacing:.105em;color:#4b7fd2}
.agent-head h1{font-size:28px;letter-spacing:-.03em;line-height:1.3;font-weight:790;color:#1a3969;margin:2px 0}
.agent-head h1 span{color:#396ed1}
button{display:inline-flex;align-items:center;justify-content:center;gap:7px;color:#31598d;cursor:pointer;background:none;border:0;border-radius:8px;padding:8px;font-size:13px;font-weight:600}
button:hover{background:#e9f2ff;color:var(--dc-primary-strong)}
button:disabled{opacity:.55;cursor:not-allowed}
.clarify button:disabled:has(.pending){opacity:1;background:#fbfbfd;color:#657690}
button svg,.model-mark{flex:none}
.agent-screen.metric-screen{height:auto;min-height:calc(100dvh - var(--dc-topbar))}
nav{display:flex;flex-wrap:wrap;background:#e2edff;border:1px solid #c9dcf8;border-radius:11px;padding:4px;gap:2px}
nav button{border:1px solid transparent;padding:7px 13px}
nav [aria-pressed=true]{background:white;border-color:#c4d6f3;color:var(--dc-primary);box-shadow:0 3px 9px #2157a71c}
.agent-workspace{flex:1;min-height:0;display:grid;grid-template-columns:clamp(215px,19vw,248px) minmax(0,1fr);border:1px solid #b7ceee;border-radius:16px;box-shadow:0 15px 42px #1b478f1f,0 2px 12px #1e60c612;overflow:hidden;position:relative}
.history-pane,.chat-shell{min-height:0;min-width:0;display:flex;flex-direction:column}
.history-pane{background:linear-gradient(160deg,#f5f9ff,#ecf4ff);border-right:1px solid #d0e0f5}
.history-head{padding:17px 14px 14px;border-bottom:1px solid #d9e5f6}
.history-meta{justify-content:space-between;color:#34547d;font-size:16px;font-weight:780;margin-bottom:10px}
.history-meta b{background:#e1edff;color:#2868d9;font-size:13px;border-radius:30px;padding:1px 9px}
.history-new,.primary{color:white;background:linear-gradient(105deg,#2b68e5,#4a90f8);box-shadow:0 6px 15px #2d68d129;border-radius:10px;font-size:14px;font-weight:700;padding:9px 14px}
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
.history-select small{display:block;font-size:11px;color:#627f9f;font-weight:500;margin-top:2px}
.remove{margin-right:5px;color:#788ea9}
.remove:hover{background:white;color:var(--dc-danger)}
.history-pane footer,.composer-hint span,.mode,.chat-model-bar strong,.evidence strong,.response header,.working{display:flex;align-items:center;gap:7px}
.history-pane footer{border-top:1px solid #d9e7fa;justify-content:center;color:#627b9d;font-size:12px;padding:12px}
.chat-model-bar{padding:11px 19px;background:linear-gradient(110deg,#f0f6ff,#fff);border-bottom:1px solid #cfe0f5}
.chat-model-bar strong{color:#2b63d1;font-size:16px}
.model-mark{display:grid;place-items:center;width:32px;height:32px;border-radius:10px;background:linear-gradient(135deg,#2e6ce4,#7ca9ff);color:white;box-shadow:0 5px 16px #2659d62c}
.mode{color:#537499;font-size:12px;margin-left:5px}
.mode i{width:7px;height:7px;border-radius:50%;background:#2eaa87;box-shadow:0 0 0 3px #e2f4ed}
.clear{margin-left:auto;color:#587398}
.messages{container-type:size;background:radial-gradient(ellipse 600px 430px at 52% 0,#f5f9ff 0%,#fff 80%);padding:20px clamp(16px,2.4vw,40px);overflow-wrap:anywhere}
.welcome{position:relative;isolation:isolate;max-width:820px;margin:clamp(0px,calc(6vh - 44px),34px) auto 0;padding:8px 0 12px;text-align:center}
.welcome:before{content:'';position:absolute;z-index:-1;left:10%;right:10%;top:-18px;height:210px;background:radial-gradient(ellipse at 50% 48%,#4a86e62b,transparent 75%);pointer-events:none}
.welcome-constellation{position:absolute;z-index:-1;pointer-events:none;width:300px;height:155px;top:-10px;left:calc(50% - 150px)}
.constellation-orbit{position:absolute;border:1px dashed #387be32e;border-radius:50%;inset:3px 12px}
.orbit-second{inset:18px 51px;border-style:solid;border-color:#4b8ee826}
.welcome-constellation i{position:absolute;width:9px;height:9px;border:2px solid #f6faff;border-radius:50%;background:#68a7ed;box-shadow:0 0 0 5px #dceaff}
.dot-a{left:14px;top:74px}.dot-b{right:25px;top:31px}.dot-c{right:58px;bottom:12px;background:#8c83e9}
.welcome-icon{display:grid;place-items:center;margin:0 auto 14px;color:white;width:74px;height:74px;border-radius:23px;background:linear-gradient(135deg,#205bd7 0%,#4a85f4 57%,#80c7fd 100%);box-shadow:0 16px 40px #2d6bd54a,inset 0 1px 3px #ffffff91;transform:rotate(-3deg)}
.welcome-label{letter-spacing:.14em;color:#477bd2;font-size:12px;font-weight:800}
.welcome h2{color:#183967;font-size:30px;letter-spacing:-.025em;font-weight:800;margin:3px 0}
.welcome>p{color:#607b9e;margin:5px 0 18px}
.prompt-heading{justify-content:space-between;text-align:left;margin:11px 1px;color:#36567e;font-size:14px;font-weight:770}
.prompt-heading small{font-weight:500;color:#6884a7}
.prompt-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.prompt-grid button{--color:#3477e2;--soft:#e6f0ff;position:relative;min-height:76px;gap:12px;text-align:left;padding:15px;border-radius:13px;background:linear-gradient(145deg,#fff,#f7faff);border:1px solid #c7daf5;box-shadow:0 7px 23px #215db418;overflow:hidden;color:#304f76;font-size:14px;font-weight:660}
.prompt-grid button:before{content:'';position:absolute;inset:0 0 auto;height:3px;background:linear-gradient(90deg,var(--color),var(--soft));opacity:.7}
.prompt-grid button:hover{border-color:var(--color);background:#f2f7ff;box-shadow:0 10px 22px #2664b722}
.prompt-grid button>span:nth-child(2){flex:1}
.prompt-icon{display:grid;place-items:center;width:42px;height:42px;flex:none;border-radius:12px;background:var(--soft);color:var(--color)}
.prompt-grid button:nth-child(2){--soft:#efeaff;--color:#7d65d2}
.prompt-grid button:nth-child(3){--soft:#e3f7ff;--color:#1486b7}
.prompt-grid button:nth-child(4){--soft:#e4f7ef;--color:#0e8c6a}
.user-message{margin:0 0 18px auto;width:fit-content;max-width:88%;padding:10px 17px;background:#e9f2ff;border-radius:14px 14px 3px 14px;white-space:pre-wrap;color:#234d8c}
.response,.working{margin:auto;max-width:930px}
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
.composer-wrap{padding:11px 21px 10px;border-top:1px solid #dce7f8;background:linear-gradient(180deg,#fff,#f9fbff)}
fieldset{border:0;margin:0;padding:0;min-width:0}
.options{gap:8px 13px;margin-bottom:9px;font-size:13px;color:#4f6787}
.options label{display:inline-flex;align-items:center;gap:7px}
.options input,.options select,.linked{font:inherit;color:#274c7e;border:1px solid #ccdef6;border-radius:8px;padding:5px 8px;background:white;min-height:33px}
.linked{color:#1a58b8;background:#edf5ff;max-width:100%;overflow-wrap:anywhere}
fieldset>small{display:block;color:#586f92;margin:0 0 9px}
.composer{display:flex;align-items:flex-end;gap:8px;padding:9px 10px 9px 14px;border:1px solid #9cbef0;border-radius:14px;background:white;box-shadow:0 7px 25px #2b6bd31b}
.composer:focus-within{border-color:#5590ef;box-shadow:0 0 0 4px #2563eb14,0 9px 25px #2458a31a}
.composer textarea{flex:1;min-width:0;border:0;outline:0;resize:none;color:#213e68;line-height:1.6;background:transparent}
.composer textarea::placeholder{color:#8094b0}
.composer-hint{justify-content:space-between;color:#647e9f;font-size:12px;margin:7px 1px 0}
.warning{margin:0 0 10px;padding:9px 15px;background:#fffaea;border-radius:8px}
.empty{text-align:center;padding:65px 12px;color:#506681}
.empty h2{color:#224474;margin:10px}
.mobile{display:none}
@media(max-height:815px){
  .messages{padding-top:13px}.welcome{padding-top:4px}.welcome-icon{width:58px;height:58px;border-radius:18px;margin-bottom:9px}
  .welcome h2{font-size:25px}.welcome>p{font-size:14px;margin-bottom:14px}.welcome-constellation{height:123px}
  .prompt-grid button{min-height:65px;padding:10px}.prompt-icon{width:35px;height:35px}
}
@media(max-width:920px){
  .agent-workspace{grid-template-columns:1fr}.history-pane{display:none}
  .expanded .history-pane{display:flex;position:absolute;inset:0 auto 0 0;width:min(290px,93%);z-index:2;box-shadow:0 6px 25px #133b7226}
  nav button{font-size:13px;padding:7px 8px}
  nav:has(button:nth-child(4)){display:grid;grid-template-columns:repeat(2,1fr);max-width:100%}
  .mobile{display:grid}.agent-head .dc-eyebrow,.mode{display:none}
}
@media(max-width:675px){
  .agent-screen{padding:8px 0;min-height:675px}.agent-page{width:calc(100% - 16px)}.agent-head h1{font-size:20px}
  .agent-head{padding-bottom:9px}.chat-model-bar{padding:7px;gap:4px}.messages{padding:11px}
  .prompt-grid{gap:8px}.prompt-grid button{flex-direction:column;align-items:flex-start;font-size:12px;padding:10px;gap:6px}
  .prompt-grid button>svg,.composer-hint span:last-child,.prompt-heading small{display:none}
  .welcome h2{font-size:22px}.welcome-icon{width:55px;height:55px;margin-bottom:9px;border-radius:16px}
  .composer-wrap{padding:9px}.composer textarea{font-size:14px}.composer .primary{padding:8px 10px}
  .options{font-size:12px}.options label{gap:4px}.options input,.options select{max-width:130px}
}
@container (max-height:440px){
  .welcome{margin-top:0;padding:4px 0}.welcome-icon{width:51px;height:51px;border-radius:15px;margin-bottom:6px}
  .welcome-constellation{height:107px}.welcome h2{font-size:22px;margin:2px 0}
  .welcome>p{font-size:13px;margin:3px 0 10px}.prompt-heading{margin:8px 1px}
  .prompt-grid{gap:8px}.prompt-grid button{padding:9px;min-height:57px}.prompt-icon{width:32px;height:32px;border-radius:9px}
}
@container (max-height:320px){
  .welcome-label,.welcome>p{display:none}.welcome-constellation{height:85px}
  .welcome-icon{width:45px;height:45px}.welcome-icon>svg{width:29px}
  .prompt-heading{margin:8px 1px}.prompt-grid button{min-height:54px;padding:8px}
}
.cutoff{display:flex;align-items:center;gap:7px;padding:8px 20px;color:#845307;background:#fff8e8;font-size:13px}
.profile-strip,.profile-strip label{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.profile-strip{padding:9px 20px;border-bottom:1px solid #e1eafa;gap:12px;color:#536f94;background:#fbfdff;font-size:12px}
.profile-strip label{color:#27486e;font-size:13px;font-weight:600}
.profile-strip select{background:#edf4ff;color:#1e55b5;font:inherit;border:1px solid #c6dcfa;border-radius:8px;min-height:33px;padding:4px 9px;cursor:pointer}
.profile-strip select:focus-visible,.response button:focus-visible,.prompt-grid button:focus-visible{outline:3px solid #5a89d9;outline-offset:2px}
.receipt{padding:12px 0;border-top:1px solid #e1eaf8;font-size:13px;color:#365a86}
.receipt button{margin-left:auto}
@media(max-width:560px){.profile-strip{padding:6px 10px;gap:4px 9px}.profile-strip label{gap:5px}.profile-strip span{font-size:11px}.receipt button{margin-left:0}}
</style>
