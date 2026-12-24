<template>
  <section class="guide" aria-label="报送指引">
    <div v-if="loading" role="status">正在确认可用能力…</div>
    <p v-else-if="!status.available && !status.work && !warning" class="dc-card">
      当前账号或环境未开放智能指引。可到报送专题查询已发布口径。
    </p>
    <nav v-if="status.work && WorkPanel">
      <button v-if="status.available" :aria-pressed="!work" @click="work=false">口径问答</button>
      <button :aria-pressed="work" @click="work=true">任务与成果</button>
    </nav>
    <p v-if="warning" role="alert">{{ warning }}</p>
    <component :is="WorkPanel" v-if="work && status.work && WorkPanel"
      :dataset-id="binding?.datasetId" :column-name="binding?.columnName"
      :item-id="binding?.itemId" :period="binding ? answer?.period : undefined" />
    <div v-else-if="status.available" class="area">
      <div>
        <form class="dc-card" @submit.prevent="ask">
          <h2>核对报送依据</h2>
          <p>只查有权使用的已发布元数据。请勿输入客户资料、真实数据或密钥。</p>
          <fieldset :disabled="busy">
            <label>统计日期<input v-model="period" type="date" required /></label>
            <label>核对内容<select v-model="intent">
              <option value="auto">根据问题选择</option>
              <option v-for="[key, title] in choices" :key="key" :value="key">{{title}}</option>
            </select></label>
            <button v-if="selected" type="button" @click="selected='';answer=null">取消绑定表项</button>
            <label v-if="intent==='compare' && selected">对照日期<input type="date" v-model="other" required /></label>
            <label class="line">问题或表项名称
              <input v-model="question" maxlength="500" :required="!selected"
                :placeholder="selected ? '已带入报送表项，可直接核对或追问依据' : '例如，地区贷款余额的口径是什么？'" />
            </label>
            <button type="submit" class="primary">{{ busy ? '正在核验…' : '核对依据' }}</button>
            <button type="button" @click="reset">清空当前页面</button>
          </fieldset>
          <small v-if="intent==='compare'">{{selected ? '比较当前表项在两个统计日期的依据。' : '输入同名表项，系统会核对当期两份报表。'}}</small>
        </form>
        <article v-if="answer" class="dc-card" aria-live="polite">
          <header>{{answer.label}} · {{answer.period}} <span v-if="answer.rightPeriod!==answer.period">对照 {{answer.rightPeriod}}</span></header>
          <h3 :class="{focus: answer.focus==='summary'}">{{answer.summary}}</h3>
          <div v-if="answer.state==='clarify'">
            <button v-for="choice in answer.choices" :key="choice.itemId" :disabled="busy" @click="choose(choice.itemId)">
              {{choice.reportCode}} · {{choice.reportName}} · {{choice.geography}} · v{{choice.version}}
            </button>
          </div>
          <template v-else>
            <div :class="{focus: answer.focus==='notes'}"><p v-for="note in answer.notes" :key="note">{{note}}</p></div>
            <table v-if="answer.dimensions.length" :class="{focus:answer.focus==='dimensions'}">
              <thead><tr><th>核对维度</th><th>基准</th><th>对照</th><th>结果</th></tr></thead>
              <tbody><tr v-for="d in answer.dimensions" :key="d.key">
                <th>{{d.label}}</th><td>{{d.left||'未说明'}}</td><td>{{d.right||'未说明'}}</td>
                <td :class="{warn:d.status!=='same'}">{{states[d.status]}}</td></tr></tbody>
            </table>
            <div :class="{focus:answer.focus==='related'}">
              <p v-for="r in answer.related" :key="r.itemId">{{r.reportCode}} · {{r.position}} · {{r.name}} · {{r.columnName}}</p>
            </div>
            <div :class="{focus:answer.focus==='evidence'}">
              <section v-for="(e,i) in answer.evidence" :key="i" class="evidence">
                <strong>{{e.reportCode}} · {{e.itemCode}} · {{e.name}} · v{{e.version}}</strong>
                <p>{{e.sourceTitle}}　{{e.sourceClause}}</p>
                <p>{{e.tableName}}.{{e.columnName}} · {{e.geography}} · {{e.unit}}</p>
                <small>{{e.citation}}</small>
                <div><button :disabled="busy" @click="bind(e,i)">继续核对这一项</button></div>
              </section>
            </div>
            <button v-if="status.work && WorkPanel && binding" :disabled="busy" @click="work=true">起草取数方案</button>
            <button v-if="status.model" :disabled="busy" @click="assist">请模型标出核对重点</button>
            <p v-if="answer.focus">已依据本次工具结果标出重点。内容以发布记录为准。</p>
            <small>未读取业务数据，未执行 SQL。</small>
          </template>
        </article>
      </div>
      <aside class="dc-card">
        <h3>24 小时内的核对</h3>
        <p>打开时重新核验授权和版本。删除服务端记录会保留审计。</p>
        <p v-if="!recent.length">暂无记录</p>
        <div v-for="r in recent" :key="r.id" class="pair">
          <button :disabled="busy" @click="replay(r.id)">{{r.label}} · {{r.period}}<br/>{{new Date(r.createdAt).toLocaleTimeString()}}</button>
          <button :disabled="busy" @click="forget(r.id)">删除</button>
        </div>
      </aside>
    </div>
  </section>
</template>
<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, type Component } from 'vue'
import { isAxiosError } from 'axios'
import { http } from '@/api/client'
import { reportError, type Comparison, type Report } from '@/api/scopedReports'
const module = Object.values(import.meta.glob<{default: Component}>('./ScopedWorkPanel.vue'))[0]
const WorkPanel = module ? defineAsyncComponent(module) : undefined
interface Answer {
  id:string; label:string; revision:number; summary:string; state:string; period:string; rightPeriod:string
  choices:Report[]; evidence:Report[]; dimensions:Comparison['dimensions']; related:Report[]; notes:string[]; focus?:string
}
type Recent = Pick<Answer,'id'|'label'|'period'> & {createdAt:string}
const props=defineProps<{itemId?:string;asOf?:string}>()
const root='/scoped/guidance'
const loading=ref(true), busy=ref(false), warning=ref(''), work=ref(false)
const status=ref({available:false,work:false,model:false})
const question=ref(''), selected=ref(props.itemId || ''), intent=ref('auto')
const period=ref(props.asOf || new Date().toLocaleDateString('sv-SE')), other=ref('')
const answer=ref<Answer|null>(null), recent=ref<Recent[]>([])
const states={same:'一致', different:'不同',unknown:'待核',incomparable:'不可比'}
const choices=[['lookup','查找适用表项'],['source','核对制度出处'],['compare','比较统计口径'],['mapping','核对取数字段'],
  ['join','核对关联约束'],['reconcile','核对勾稽关系'],['impact','核对同源表项'],['gaps','识别依据缺口']]
const binding=computed(()=>answer.value?.evidence.length===1 ? answer.value.evidence[0] : undefined)
function reset(){question.value='';selected.value='';answer.value=null;warning.value='';intent.value='auto';other.value=''}
function bind(row:Report,i:number){
  period.value=(i ? answer.value?.rightPeriod : answer.value?.period) || period.value
  selected.value=row.itemId;question.value='';intent.value='source';warning.value=''
}
async function update(run:()=>Promise<Answer|null>){
  if(busy.value)return
  busy.value=true; warning.value=''
  try {
    answer.value=await run()
    recent.value=(await http.get(root)).data.data
  } catch(e) {
    const code=isAxiosError(e)?e.response?.status:0
    if(code!==503)answer.value=null
    if(code===401 || code===403){reset();recent.value=[];status.value={available:false,model:false,work:false}}
    const detail=isAxiosError(e)?e.response?.data?.detail:null
    warning.value=typeof detail==='string'?detail:reportError(e)
  } finally {busy.value=false}
}
function ask(){
  answer.value=null
  return update(async()=> (await http.post(root,{requestKey:crypto.randomUUID(), period:period.value, question:question.value,
    intent:intent.value, itemId:selected.value || undefined,
    rightPeriod:intent.value==='compare' && selected.value ? other.value : undefined})).data.data)
}
function choose(itemId:string){
  const row=answer.value!
  return update(async()=> (await http.post(root+'/'+row.id+'/decisions',
    {requestKey:crypto.randomUUID(),revision:row.revision,itemId})).data.data)
}
function replay(id:string){ reset();return update(async()=> (await http.get(root+'/'+id)).data.data) }
function assist(){ return update(async()=> (await http.post(root+'/'+answer.value!.id+'/assist')).data.data) }
function forget(id:string){
  return update(async()=>{await http.delete(root+'/'+id);return answer.value?.id===id?null:answer.value})
}
onMounted(async()=>{
  try {
    status.value=(await http.get(root+'/status')).data.data
    work.value=status.value.work && !status.value.available
    if(status.value.available){
      if(selected.value)await ask()
      else await update(async()=>null)
    }
  }catch(e){warning.value=reportError(e)}finally{loading.value=false}
})
</script>
<style scoped>
.guide{padding:0 0 24px;color:#193453;overflow-wrap:anywhere}
.area{display:grid;grid-template-columns:minmax(0,1fr) 282px;gap:16px;align-items:start}
.dc-card{padding:20px;margin:12px 0;background:white;border-radius:14px}
h2,h3{margin:0 0 12px;font-size:18px;line-height:1.6}
p,small{color:#506681;line-height:1.65}
fieldset,.pair,nav{display:flex;flex-wrap:wrap;align-items:end;gap:10px;border:0;padding:0;margin:0}
label{display:grid;gap:6px;font-weight:500}
input,select,button{font:inherit;border:1px solid #c8d7eb;border-radius:8px;background:white;padding:9px;color:inherit;min-width:0}
.line{flex:1 1 260px;min-width:0}
button{color:#175ba6;cursor:pointer;margin:3px 4px 3px 0}
button:hover,.focus{background:#eaf3ff}
button:disabled{opacity:.55;cursor:wait}
.primary,[aria-pressed=true]{color:white;background:#175fc1}
.pair{align-items:center;justify-content:space-between;gap:0}
.pair button{border:0;font-size:13px;text-align:left}
header{color:#1e68b1;margin-bottom:12px}
table{width:100%;border-collapse:collapse;table-layout:fixed}
td,th{text-align:left;border-bottom:1px solid #dfe7f2;padding:9px}
.warn,[role=alert]{color:#a44c0a}
.evidence{padding:16px;border-left:3px solid #4e8edc;background:#f5f9fe;margin:14px 0}
.focus{outline:2px solid #3d79ce}
@media(max-width:1020px){.area{grid-template-columns:1fr}}
</style>
