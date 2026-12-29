<template>
  <div class="management-layout">
    <nav class="manage-rail" aria-label="资产纠错筛选">
      <div class="group">资产纠错</div>
      <button v-for="item in filters" :key="item.key" type="button"
        :aria-pressed="filter===item.key" :aria-label="item.label" :title="item.label"
        :disabled="saving" @click="switchFilter(item.key)">
        <component :is="item.icon" :size="19"/><span>{{item.label}}</span>
      </button>
      <p>仅显示你有读取和维护权限的部门。本人提交的纠错需由其他维护员答复。</p>
    </nav>
    <main class="manage-main corrections">
      <header>
        <div><h1>资产纠错</h1><p>核对问题与修改建议，向提交人说明处理结果。答复不会直接更改元数据。</p></div>
        <button type="button" class="control" :disabled="saving||loading" @click="load(offset,active?.id)">
          <RefreshCw :size="15"/>刷新
        </button>
      </header>
      <p v-if="notice" role="status" class="notice">{{notice}}</p>
      <div v-if="error && !active" role="alert" class="dc-card empty">
        {{error}} <button type="button" class="control" @click="load(offset)">重新加载</button>
      </div>
      <div v-else-if="loading" class="dc-card empty" role="status">正在核对纠错记录和部门权限…</div>
      <div v-else-if="!rows.length" class="dc-card empty" role="status">
        {{filter==='OPEN'?'当前没有待答复的纠错。':'当前筛选条件下没有纠错记录。'}}
      </div>
      <div v-else class="split">
        <section class="dc-card inbox" aria-label="纠错列表">
          <header><h2>{{labels[filter]}}</h2><span>本页 {{rows.length}} 条</span></header>
          <div class="entries">
            <button v-for="row in rows" :key="row.id" type="button" class="entry" :disabled="saving"
              :aria-pressed="active?.id===row.id" @click="select(row)">
              <span><small>{{kinds[row.kind]}}<template v-if="row.departmentName"> · {{row.departmentName}}</template></small><time :datetime="row.updatedAt">{{when(row.updatedAt)}}</time></span>
              <strong>{{row.label}}</strong>
              <span class="summary">{{row.description}}</span>
              <span v-if="filter==='ALL'" class="status" :class="row.status">{{labels[row.status]}}</span>
            </button>
          </div>
          <footer>
            <button class="control" type="button" :disabled="!offset || saving" @click="prev">上一页</button>
            <span>第 {{previous.length+1}} 页</span>
            <button class="control" type="button" :disabled="nextOffset===null || saving" @click="next">下一页</button>
          </footer>
        </section>
        <article v-if="active" class="dc-card detail" aria-label="纠错详情">
          <header><h2>{{active.label}}</h2><span class="status" :class="active.status">{{labels[active.status]}}</span></header>
          <p class="meta">{{kinds[active.kind]}} · {{active.targetId}} · <span :title="active.departmentId">{{active.departmentName || "部门 "+active.departmentId}}</span></p>
          <h3>问题描述 <small v-if="active.attribute">{{active.attribute}}</small></h3>
          <p class="content">{{active.description}}</p>
          <template v-if="active.proposal"><h3>修改建议</h3><p class="content">{{active.proposal}}</p></template>
          <section v-if="active.events.length" class="history" aria-label="处理记录">
            <h3>处理记录</h3>
            <ol>
              <li v-for="(event,index) in active.events" :key="index">
                <b>{{actions[event.action]}}</b> <time :datetime="event.at">{{when(event.at)}}</time>
                <p v-if="event.note && event.note!==active.description" class="content">{{event.note}}</p>
              </li>
            </ol>
          </section>
          <form v-if="canReply" @submit.prevent="send">
            <label for="correction-note">答复提交人</label>
            <textarea id="correction-note" v-model="note" :disabled="saving" maxlength="1000" rows="4"
              placeholder="说明核实结果、变更依据或需要补充的信息。请勿填写业务明细。"/>
            <p v-if="error" role="alert" class="warning">{{error}}</p>
            <footer>
              <span>{{note.length}} / 1000</span>
              <button class="control primary" type="submit" :disabled="saving||!note.trim()">{{saving?'正在提交…':'提交答复'}}</button>
            </footer>
          </form>
          <p v-else-if="active.status==='OPEN'" class="meta">该记录需由其他有权限的维护员答复。</p>
        </article>
      </div>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { CheckCircle2, Inbox, List, MessageSquareText, RefreshCw } from 'lucide-vue-next'
import axios from 'axios'
import { listCorrections, replyTo, type Filter, type Ticket } from '../corrections'

const labels={OPEN:'待答复',ANSWERED:'已答复',CLOSED:'已关闭',ALL:'全部记录'}
const kinds={table:'数据表',field:'字段',metric:'指标',lineage:'血缘关系',standard:'数据标准',code:'码表'}
const actions={submit:'提交纠错',reply:'维护员答复',reopen:'重新打开',close:'确认关闭'}
const icons={OPEN:Inbox,ANSWERED:MessageSquareText,CLOSED:CheckCircle2,ALL:List}
const filters=(Object.keys(labels) as Filter[]).map(key=>({ key,label:labels[key],icon:icons[key] }))
const filter=ref<Filter>('OPEN'), rows=ref<Ticket[]>([]), active=ref<Ticket>()
const offset=ref(0), nextOffset=ref<number|null>(null), previous=ref<number[]>([])
const loading=ref(true), saving=ref(false), notice=ref(''), error=ref(''), note=ref('')
const canReply=computed(()=>active.value?.status==='OPEN' && active.value.canReply===true)
const drafts=new Map<string,string>()
let version=0
const draftKey=(row:Ticket)=>row.id+'/'+row.revision
function when(value:string){
  const date=new Date(value)
  return Number.isNaN(date.getTime())?value:date.toLocaleString('zh-CN',{hour12:false})
}
function select(row?:Ticket) {
  if(active.value && canReply.value){
    if(note.value) drafts.set(draftKey(active.value),note.value)
    else drafts.delete(draftKey(active.value))
  }
  active.value=row
  note.value=row && canReply.value ? drafts.get(draftKey(row)) || '' : ''
  error.value=''
}
function switchFilter(value:Filter){
  if(filter.value===value||saving.value)return
  filter.value=value
  void load(0)
}
function next(){
  if(nextOffset.value===null || loading.value || saving.value)return
  previous.value.push(offset.value)
  void load(nextOffset.value)
}
function prev(){
  if(loading.value || saving.value)return
  void load(previous.value.pop() ?? 0)
}
function statusOf(e:unknown){return axios.isAxiosError(e)?e.response?.status:undefined}
function clearAccess(){
  select()
  notice.value=''
  drafts.clear()
  rows.value=[]
  nextOffset.value=null
  error.value='登录状态、权限或记录已变化，请重新核对。'
}
async function load(start:number, preferred?:string, message=''){
  const request=++version
  loading.value=true
  notice.value=message
  select()
  rows.value=[]
  if(start===0)previous.value=[]
  offset.value=start
  nextOffset.value=null
  try{
    const page=await listCorrections(filter.value,start)
    if(request!==version)return
    if(!page.data.length && start>0 && page.nextOffset===null){await load(0,undefined,message);return}
    rows.value=page.data
    nextOffset.value=page.nextOffset
    select(rows.value.find(row=>row.id===preferred) || rows.value[0])
  }catch(e){
    if(request!==version)return
    if([401,403,404].includes(statusOf(e) || 0))clearAccess()
    else error.value='纠错记录加载失败，请检查连接后重试。'
  }finally{if(request===version)loading.value=false}
}
async function send(){
  const row=active.value
  if(!row || !canReply.value || saving.value || !note.value.trim() || note.value.length>1000)return
  saving.value=true
  notice.value=error.value=''
  const request=version
  try{
    await replyTo(row,note.value)
    if(request!==version)return
    note.value=''
    drafts.delete(draftKey(row))
    await load(offset.value,row.id,'答复已提交，提交人可以查看处理结果。')
  }catch(e){
    if(request!==version)return
    const status=statusOf(e)
    if(status===409){
      note.value=''
      drafts.delete(draftKey(row))
      await load(offset.value,row.id,'这条记录已更新，本次答复未提交。请核对最新记录。')
    }else if([401,403,404].includes(status||0))clearAccess()
    else if(status===422)error.value='答复内容不符合要求，请检查后重新提交。'
    else error.value='提交结果未确认。请刷新核对处理记录，再决定是否重试。'
  }finally{saving.value=false}
}
onMounted(()=>load(0))
onUnmounted(()=>{++version;drafts.clear()})
</script>

<style scoped>
header,footer,.control,.entry>span:first-child{display:flex;align-items:center;justify-content:space-between;gap:10px}
h1,h2,h3,p,ol{margin:0}
h1{font-size:24px}
h2{font-size:18px}
h3,label{display:block;font-size:15px;font-weight:650;margin:20px 0 7px}
h3 small{font-weight:400;margin-left:6px;color:var(--dc-text-2)}
header p,.meta,.empty,time,.inbox header span,footer span{font-size:13px;color:var(--dc-text-2)}
header p,.meta{margin-top:6px}
button,textarea{font:inherit;color:inherit}
button{cursor:pointer}
button:disabled{cursor:default;opacity:.5}
.control{white-space:nowrap;font-size:14px;justify-content:center;background:white;border:1px solid var(--dc-border-strong);padding:7px 13px;border-radius:8px}
.control:not(:disabled):hover{border-color:var(--dc-primary);color:var(--dc-primary)}
.control.primary{color:#fff;background:var(--dc-primary);border-color:var(--dc-primary)}
.control.primary:not(:disabled):hover{background:var(--dc-primary-strong);color:#fff}
.split,.empty{margin-top:18px}
.split{display:grid;grid-template-columns:minmax(300px,34%) minmax(0,1fr);gap:16px;align-items:start}
.empty{padding:48px 20px;text-align:center}
.empty .control{margin:15px auto 0}
.inbox{overflow:hidden;min-width:0}
.inbox header,.inbox footer{padding:15px 17px}
.entries{max-height:calc(100dvh - 325px);min-height:120px;overflow:auto;border-block:1px solid var(--dc-border)}
.entry{display:block;background:white;width:100%;text-align:left;border:none;border-bottom:1px solid var(--dc-border);padding:14px 17px}
.entry:last-child{border-bottom:0}
.entry:hover{background:var(--dc-surface-soft)}
.entry[aria-pressed=true]{box-shadow:inset 3px 0 var(--dc-primary);background:var(--dc-primary-soft)}
.entry small{color:var(--dc-primary);font-size:13px;overflow-wrap:anywhere}
.entry time{flex:none}
.entry strong,.summary{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin-top:5px}
.summary{color:var(--dc-text-2);font-size:14px}
.detail{padding:clamp(16px,2vw,28px);overflow-wrap:anywhere}
.status{flex:none;display:inline-block;background:#edf2f8;color:var(--dc-text-2);border-radius:6px;padding:3px 8px;font-size:13px}
.entry .status{margin-top:6px}
.OPEN{background:#fff5df;color:#98520c}
.ANSWERED{background:#e5f7ee;color:var(--dc-success)}
.content{font-size:14px;line-height:1.75;white-space:pre-wrap}
.history,form{border-top:1px solid var(--dc-border);margin-top:20px}
ol{list-style:none;padding:0}
li{font-size:14px;border-left:2px solid #c3d8fa;padding:5px 0 5px 12px;margin-top:9px}
li time{margin-left:8px}
textarea{display:block;resize:vertical;min-height:85px;width:100%;font-size:14px;line-height:1.7;padding:10px 12px;border-radius:8px;border:1px solid var(--dc-border-strong)}
form footer,.notice,.warning{margin-top:12px}
.notice,.warning{font-size:14px;color:var(--dc-primary)}
.warning{color:var(--dc-danger)}
@media(max-width:1040px){.split{grid-template-columns:1fr}.entries{max-height:290px}}
@media(max-width:540px){.inbox header,.inbox footer{padding:12px}.control{padding:7px 9px}.entry{padding:10px 13px}h1{font-size:21px}}
</style>
