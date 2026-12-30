<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { http } from '@/api/client'
import { isUnavailable } from '@/api/scopedReports'
import { casePageSize, caseError, statusLabels, eventLabels, targetLabel, type CaseDetails, type CasePage, type CaseStatus } from '@/api/metricCases'
import MetricCaseEvidence from '@/components/MetricCaseEvidence.vue'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'

const props=defineProps<{department:string;actions:string[];userId:number}>()
const emit=defineEmits<{unavailable:[]}>()
const enabled=computed(()=>!!props.department&&props.actions.includes('review'))
const path='/admin/organization/metric-cases'
const page=ref<CasePage>(), selected=ref<CaseDetails>()
const status=ref<CaseStatus>('PENDING'),query=ref(''),q=ref(''),offset=ref(0)
const busy=ref(false), note=ref(''), error=ref(''), message=ref(''), confirmRetire=ref(false)
const canDecide=computed(()=>enabled.value&&!busy.value&&selected.value&&!selected.value.mine&&note.value.trim().length>=6)
let active:AbortController|undefined
function reset(){
  active?.abort()
  note.value=error.value=''
  confirmRetire.value=false
  selected.value=undefined
  busy.value=false
}
function fail(cause:unknown){
  reset()
  page.value=undefined
  message.value=''
  error.value=caseError(cause)
  if(isUnavailable(cause))emit('unavailable')
}
function begin(){
  reset()
  active=new AbortController()
  busy.value=true
  return {params:{departmentId:props.department},signal:active.signal}
}
async function inspect(id:string){
  if(!enabled.value)return
  const request=begin()
  try{
    const {data}=await http.get<{data:CaseDetails}>(path+'/'+encodeURIComponent(id),request)
    if(request.signal.aborted)return
    if(data.data.id!==id || data.data.departmentId!==props.department)throw Error('部门或案例已变化')
    selected.value=data.data
    if(page.value)page.value.data=page.value.data.map(c=>c.id===id?data.data:c)
  }catch(e){
    if(!request.signal.aborted)fail(e)
  }finally{if(!request.signal.aborted)busy.value=false}
}
async function load(start=0, focus?:string){
  if(!enabled.value)return
  const request=begin()
  page.value=undefined
  try{
    const {data}=await http.get<CasePage>(path,{signal:request.signal,params:{...request.params,
      offset:start,limit:casePageSize,status:status.value,q:q.value}})
    if(request.signal.aborted)return
    if(!data.data.length&&start)return void load()
    page.value=data
    offset.value=start
    const first=data.data.find(c=>c.id===focus)||data.data[0]
    if(first)await inspect(first.id)
  }catch(e){if(!request.signal.aborted)fail(e)}
  finally{if(!request.signal.aborted)busy.value=false}
}
async function decide(action:'approve'|'return'|'retire'){
  const row=selected.value
  if(!row||!canDecide.value)return
  if(action==='retire'?row.status!=='APPROVED'||!confirmRetire.value:row.status!=='PENDING')return
  if(action==='approve'&&row.flags.length)return
  if(containsSensitiveInput(note.value)){error.value=metadataWarning;return}
  const signal=active!.signal
  busy.value=true
  try{
    await http.post(path+'/'+encodeURIComponent(row.id)+'/decision',
      {revision:row.revision,action,note:note.value.trim()},{signal,params:{departmentId:props.department}})
    if(signal.aborted)return
    void load(offset.value)
    message.value='已'+eventLabels[action]+'「'+row.title+'」。'
  }catch(e){
    if(!signal.aborted)fail(e)
  }
}
function find(){message.value='';q.value=query.value.trim();void load()}
watch([enabled,()=>props.department,()=>props.userId],()=>{
  reset()
  page.value=undefined
  message.value=''
  status.value='PENDING'
  query.value=q.value=''
  if(enabled.value)find()
},{immediate:true,flush:'sync'})
usePageRecheck(()=>{if(enabled.value&&!busy.value)void load(offset.value,selected.value?.id)})
onBeforeUnmount(()=>active?.abort())
</script>

<template>
  <section aria-label="指标复用案例审核" class="review">
    <h2>复用案例审核</h2>
    <p v-if="!enabled">本部门的案例需由有审核权限的人员处理。</p>
    <template v-else>
      <p>按送审统计日复核指标版本、固定报表坐标和汇总办法。核准后，部门内有权查看指标的用户可以检索复用。</p>
      <form @submit.prevent="find" aria-label="筛选复用案例">
        <select v-model="status" aria-label="案例状态" @change="find" :disabled="busy">
          <option v-for="(name,key) in statusLabels" :key="key" :value="key">{{name}}</option>
        </select>
        <input type="search" aria-label="检索案例" v-model="query" maxlength="120" placeholder="需求名称、指标、编码或业务体系"/>
        <button type="submit" :disabled="busy">查询</button>
      </form>
      <p v-if="message" role="status">{{message}}</p>
      <p v-if="error" role="alert">{{error}} <button @click="load(offset)">刷新列表</button></p>
      <p v-if="busy&&!page" role="status">正在核对部门与版本…</p>
      <p v-else-if="page&&!page.data.length">当前条件下无{{statusLabels[status]}}案例。</p>
      <div v-else-if="page" class="panes">
        <aside>
          <button v-for="row in page.data" :key="row.id" :disabled="busy" :aria-pressed="selected?.id===row.id"
              @click="inspect(row.id)">
            <small>{{row.period}} · {{statusLabels[row.status]}}{{row.mine?' · 本人提交':''}}</small>
            <b>{{row.title}}</b>
            <span>{{targetLabel(row.target)}}</span>
            <strong v-if="row.flags.length">依据已变化，需重核</strong>
          </button>
          <footer v-if="offset||page.nextOffset!==null">
            <button :disabled="busy||!offset" @click="load(offset-casePageSize)">上一页</button>
            <button :disabled="busy||page.nextOffset===null" @click="page.nextOffset!==null&&load(page.nextOffset)">下一页</button>
          </footer>
        </aside>
        <article v-if="selected">
          <MetricCaseEvidence :row="selected"/>
          <p v-if="selected.mine">本人提交的案例需由其他审核人处理。</p>
          <fieldset v-else-if="selected.status==='PENDING'||selected.status==='APPROVED'" :disabled="busy">
            <legend>审核意见</legend>
            <textarea v-model="note" aria-label="审核意见" placeholder="至少 6 字，说明口径适用范围、复核依据或需补充的内容" rows="3" maxlength="800"/>
            <footer v-if="selected.status==='PENDING'">
              <button @click="decide('approve')" :disabled="!canDecide||!!selected.flags.length" class="primary">核准共享</button>
              <button @click="decide('return')" :disabled="!canDecide">退回补充</button>
            </footer>
            <footer v-else>
              <label><input type="checkbox" v-model="confirmRetire"/> 确认停止部门共享，保留审核记录</label>
              <button @click="decide('retire')" :disabled="!canDecide||!confirmRetire">停用案例</button>
            </footer>
          </fieldset>
        </article>
      </div>
    </template>
  </section>
</template>
<style scoped>
.review{color:#3e5067;font-size:14px;line-height:1.6}
h2{font-size:18px;margin:12px 0 4px}
form,footer{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:12px 0}
button,select,input[type=search],textarea{font:inherit;border-radius:6px;background:white;border:1px solid #ccd4df;color:inherit;padding:6px 10px}
input[type=search]{width:min(320px,100%)}
button{cursor:pointer}
button:disabled{cursor:default;opacity:.6}
button:enabled:hover,button[aria-pressed=true]{background:#eef6ff;color:#185aa8;border-color:#88b4f0}
button.primary:enabled{background:#1c60af;color:white}
.panes{display:grid;grid-template-columns:minmax(240px,32%) minmax(0,1fr);gap:16px;align-items:start}
aside>button{display:grid;gap:5px;width:100%;text-align:left;margin-bottom:8px;padding:12px;overflow-wrap:anywhere}
article{border:1px solid #dbe2ea;border-radius:8px;padding:18px}
small{color:#62738b}
strong,[role=alert]{color:#97420c}
fieldset{border:0;padding:10px 0 0;margin-top:20px;min-width:0}
legend{font-weight:600}
textarea{width:100%;resize:vertical;box-sizing:border-box}
@media(max-width:880px){.panes{grid-template-columns:minmax(0,1fr)}}
</style>
