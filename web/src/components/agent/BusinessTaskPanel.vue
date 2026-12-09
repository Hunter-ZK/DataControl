<template>
  <el-dialog v-model="visible" title="业务任务" width="min(900px, 94vw)" append-to-body @closed="emit('close')">
    <div class="business-task-panel">
      <p class="task-note">独立于聊天会话保存任务。仅使用本地模型和元数据工具；由独立 Worker 领取任务（未启动时保持待领取），成果须人工确认，不执行生产 SQL。</p>
      <el-radio-group v-model="taskType" :disabled="busy" aria-label="业务任务类型">
        <el-radio-button value="extraction">数据提取专项</el-radio-button>
        <el-radio-button value="general">通用业务任务</el-radio-button>
      </el-radio-group>
      <div class="create-line">
        <el-input v-model="question" type="textarea" :rows="2" maxlength="4000" placeholder="描述需要完成的数据提取或数仓开发任务"/>
        <el-button type="primary" :loading="busy" :disabled="question.trim().length<2" @click="create">加入队列</el-button>
      </div>
      <div class="task-heading"><b>我的任务</b><el-button size="small" :loading="busy" @click="refresh">刷新</el-button></div>
      <p v-if="error" role="alert" class="task-error">{{error}}</p>
      <div class="task-list">
        <button v-for="item in rows" :key="item.id" class="task-row" :class="{active:item.id===selected?.id}" :disabled="busy" @click="open(item.id)">
          <span>{{item.question}}</span><b>{{labels[item.status] || item.status}}</b>
        </button>
        <p v-if="!rows.length&&!busy">暂无业务任务。</p>
      </div>
      <section v-if="selected" class="task-detail">
        <div class="task-heading"><b>{{labels[selected.status]}} · 尝试 {{selected.attempt}} / {{selected.maxAttempts}}</b><span>版本 {{selected.version}} · {{selected.taskType==='extraction'?'数据提取专项':'通用任务'}}</span></div>
        <p>{{selected.question}}</p>
        <p v-if="selected.error" class="task-error">{{selected.error}}</p>
        <div v-if="selected.plan" class="task-plan">
          <b>阶段计划 · 修订 {{selected.planRevision}}</b>
          <div v-for="stage in selected.plan.stages" :key="stage.id">
            <div class="task-stage"><span>{{stage.title}}</span><b>{{stage.status==='saved'?'成果已保存':'尚未完成'}}</b></div>
            <details v-if="stage.result" class="task-section"><summary>查看已保存阶段成果</summary>
              <AgentMarkdown :text="stage.result.answer || '无回答'"/>
              <details v-if="stage.result.evidence"><summary>来源证据</summary><pre>{{JSON.stringify(stage.result.evidence,null,2)}}</pre></details>
            </details>
          </div>
          <small>执行异常重试时保留已保存阶段；人工确认或修订后建立新的计划版本。</small>
        </div>
        <template v-if="artifact">
          <label>成果版本</label>
          <el-select v-model="artifactId" style="width:100%">
            <el-option v-for="a in selected.artifacts" :key="a.id" :value="a.id" :label="'第 '+a.attempt+' 次尝试 · '+a.sha256.slice(0,12)"/>
          </el-select>
          <div v-if="artifact.result.deliverable" class="task-plan">
            <b>综合交付包 · 计划修订 {{artifact.result.deliverable.planRevision}}</b>
            <details v-for="section in artifact.result.deliverable.sections" :key="section.stage" class="task-section">
              <summary>{{stageLabels[section.stage] || section.stage}} · {{section.sha256.slice(0,12)}}</summary>
              <AgentMarkdown :text="section.result.answer || '无回答'"/>
              <details v-if="section.result.evidence"><summary>来源证据</summary><pre>{{JSON.stringify(section.result.evidence,null,2)}}</pre></details>
            </details>
            <p :class="{'task-error':!artifact.result.deliverable.validation.complete}">{{artifact.result.deliverable.validation.complete?'阶段及静态校验证据齐备，待人工核对业务正确性':'交付证据不完整，不能审核完成'}}</p>
            <p v-for="issue in artifact.result.deliverable.validation.issues" :key="issue" class="task-error">{{issue}}</p>
          </div>
          <div class="task-artifact">
            <AgentMarkdown :text="artifact.result.answer || '无回答'"/>
            <p v-if="artifact.result.sql"><b>SQL 草案 · {{artifact.result.validationState || '未验证'}}</b></p>
            <pre v-if="artifact.result.sql">{{artifact.result.sql}}</pre>
            <details v-if="artifact.result.evidence"><summary>依据与校验记录</summary><pre>{{JSON.stringify(artifact.result.evidence,null,2)}}</pre></details>
          </div>
          <el-button size="small" @click="download">导出该版本 JSON</el-button>
        </template>
        <div v-if="selected.decisions?.length" class="task-decisions">
          <b>人工决策记录</b><p v-for="d in selected.decisions" :key="d.taskVersion">{{decisionLabels[d.kind]}} · {{d.note}}</p>
        </div>
        <template v-if="!terminal">
          <el-input v-model="note" type="textarea" :rows="2" maxlength="2000" placeholder="填写确认口径、审核理由、修订要求或取消原因"/>
          <div class="task-actions">
            <el-button v-if="selected.status==='waiting_input'" type="primary" :disabled="!canDecide" @click="decide('clarify')">确认口径并重新排队</el-button>
            <el-button v-if="selected.status==='waiting_review'" :disabled="!canDecide" @click="decide('revise')">退回修订</el-button>
            <el-button v-if="selected.status==='waiting_review'" type="primary" :disabled="!canDecide||!canApprove" @click="decide('approve')">人工审核通过</el-button>
            <el-button :disabled="busy||!note.trim()" @click="decide('cancel')">取消任务</el-button>
          </div>
          <small>审核通过不等于真实业务结果已经验证，也不会授权执行 SQL。</small>
        </template>
      </section>
    </div>
  </el-dialog>
</template>
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { businessTaskApi, type BusinessTask, type BusinessTaskDecision, type BusinessTaskType } from '@/api/client'
import AgentMarkdown from './AgentMarkdown.vue'
const emit=defineEmits<{close:[]}>()
const visible=ref(true), busy=ref(false), error=ref(''), question=ref(''), note=ref('')
const taskType=ref<BusinessTaskType>('extraction')
const stageLabels:Record<string,string>={scope:'需求与资产定位',design:'统计方案与字段映射',delivery:'SQL与勾稽验证'}
const rows=ref<BusinessTask[]>([]), selected=ref<BusinessTask|null>(null), artifactId=ref('')
const labels={queued:'待领取',running:'执行中',waiting_input:'待确认口径',waiting_review:'待人工审核',completed:'人工审核完成',failed:'失败',cancelled:'已取消'}
const decisionLabels={clarify:'口径确认',revise:'退回修订',approve:'人工审核',cancel:'取消'}
const artifact=computed(()=>selected.value?.artifacts?.find(a=>a.id===artifactId.value))
const terminal=computed(()=>['completed','failed','cancelled'].includes(selected.value?.status||''))
const canDecide=computed(()=>!busy.value&&!!note.value.trim()&&!!artifact.value&&artifact.value.attempt===selected.value?.attempt)
const canApprove=computed(()=>selected.value?.taskType!=='extraction'||artifact.value?.result.deliverable?.validation.complete===true)
let pendingKey='', pendingQuestion='', pendingType:BusinessTaskType='general'
function select(task:BusinessTask){
  selected.value=task
  const versions=task.artifacts||[]
  artifactId.value=versions.find(a=>a.attempt===task.attempt)?.id||versions[versions.length-1]?.id||''
  note.value=''
}
async function action(fn:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await fn()}catch(e:unknown){
    const detail=(e as {response?:{data?:{detail?:unknown}}})?.response?.data?.detail
    error.value=typeof detail==='string'?detail:'任务操作失败，请登录并确认服务状态后刷新。'
  }finally{busy.value=false}
}
async function refresh(){await action(async()=>{rows.value=await businessTaskApi.list();if(selected.value)select(await businessTaskApi.detail(selected.value.id))})}
async function open(id:string){await action(async()=>select(await businessTaskApi.detail(id)))}
async function create(){
  await action(async()=>{
    const text=question.value.trim()
    if(text!==pendingQuestion||taskType.value!==pendingType){pendingQuestion=text;pendingType=taskType.value;pendingKey=crypto.randomUUID()}
    select(await businessTaskApi.create(pendingKey,text,taskType.value));question.value='';pendingKey='';pendingQuestion=''
    rows.value=await businessTaskApi.list()
  })
}
async function decide(kind:BusinessTaskDecision){
  await action(async()=>{
    const task=selected.value
    if(!task)return
    select(await businessTaskApi.decide(task.id,task.version,kind,note.value,kind==='cancel'?undefined:artifactId.value))
    rows.value=await businessTaskApi.list()
  })
}
function download(){
  if(!artifact.value||!selected.value)return
  const url=URL.createObjectURL(new Blob([JSON.stringify({taskId:selected.value.id,...artifact.value},null,2)],{type:'application/json'}))
  const link=document.createElement('a');link.href=url;link.download='task-'+selected.value.id+'-'+artifact.value.attempt+'.json';link.click();URL.revokeObjectURL(url)
}
onMounted(refresh)
</script>
<style scoped>
.business-task-panel{display:grid;gap:12px;color:#294563}.task-note{margin:0;color:#607b9d;font-size:13px}.create-line{display:flex;gap:10px;align-items:center}.task-heading{display:flex;align-items:center;justify-content:space-between;gap:8px}.task-list{display:grid;gap:5px;max-height:190px;overflow:auto}.task-row{display:flex;justify-content:space-between;gap:12px;text-align:left;padding:10px;border:1px solid #d4e3f6;background:#f8fbff;border-radius:8px;color:#315379;cursor:pointer}.task-row span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.task-row b{white-space:nowrap;font-size:12px}.task-row.active{border-color:#4a85d8;background:#eef5ff}.task-detail{display:grid;gap:10px;border:1px solid #d4e3f6;border-radius:10px;padding:14px}.task-detail p{margin:0;white-space:pre-wrap}.task-artifact{background:#f7faff;padding:12px;border-radius:8px;max-height:280px;overflow:auto}.task-artifact pre{white-space:pre-wrap;overflow-wrap:anywhere}.task-decisions{display:grid;gap:5px}.task-actions{display:flex;gap:6px;flex-wrap:wrap}.task-error{color:#a33}.task-detail small{color:#7185a2}
 .task-plan{display:grid;gap:7px;padding:10px;border:1px solid #d4e3f6;border-radius:8px;background:#f8fbff}.task-stage{display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid #e5eefb}.task-stage b{font-size:12px}.task-section{padding:8px;background:#fff;border:1px solid #e0eaf7;border-radius:6px}.task-section pre{white-space:pre-wrap;overflow-wrap:anywhere}
</style>
