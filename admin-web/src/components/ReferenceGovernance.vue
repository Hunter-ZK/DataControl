<template>
  <div class="reference-management">
    <header class="row">
      <div>
        <h2>{{names[kind]}}版本</h2>
        <small>仅管理当前部门。编制、复核与发布分别由三名获授权人员完成。后续版本生效时替代前版。</small>
      </div>
      <el-button v-if="current || editor" :disabled="busy" @click="close">{{editor?'取消编辑':'返回列表'}}</el-button>
      <el-button v-else-if="can('author')" type="primary" :disabled="busy" @click="editor={}">新增{{names[kind]}}</el-button>
    </header>
    <el-alert v-if="message" type="success" :title="message" @close="message=''"/>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <ReferenceEditor v-if="editor" :department="department" @unavailable="emit('unavailable')" :kind="kind" v-bind="editor" :busy="busy" @save="save" @cancel="close"/>
    <template v-else-if="!current">
      <div class="modes" aria-label="版本类别">
        <button v-for="(name,key) in {codes:names.codes,definitions:names.definitions}" :key="key" :disabled="busy" :aria-pressed="kind===key" @click="reset(key)">{{name}}</button>
      </div>
      <form class="row" aria-label="筛选正式版本" @submit.prevent="load(0)">
        <el-input v-model="q" clearable maxlength="128" aria-label="版本关键词" :placeholder="hints[kind]"/>
        <select v-model="status" aria-label="正式版本状态"><option value="">全部状态</option>
          <option v-for="(name,key) in statuses" :key="key" :value="key">{{name}}</option>
        </select>
        <el-button type="primary" plain native-type="submit" :disabled="busy">筛选</el-button>
        <el-button :disabled="busy" @click="reset(kind)">重置</el-button>
      </form>
      <el-table v-loading="busy" :data="rows" row-key="id" max-height="500" empty-text="本部门无匹配版本">
        <el-table-column label="名称 / 编号" min-width="190">
          <template #default="{row}"><strong>{{row.spec.name}}</strong><small>{{row.spec.code}} · v{{row.version}}</small></template>
        </el-table-column>
        <el-table-column label="业务分类 / 来源" min-width="160">
          <template #default="{row}">{{row.spec.domain}}<small>{{row.spec.source}}</small></template>
        </el-table-column>
        <el-table-column :label="kind==='standards'?'落标约束':kind==='codes'?'码值数量':'条款与表项'" min-width="120">
          <template #default="{row}">{{describe(row.spec)}}</template>
        </el-table-column>
        <el-table-column label="生效日" min-width="120">
          <template #default="{row}">{{row.spec.validFrom}}<small v-if="row.spec.retirement">废止</small></template>
        </el-table-column>
        <el-table-column label="状态" min-width="95">
          <template #default="{row}"><el-tag :type="row.status==='PUBLISHED'?'success':row.status==='REJECTED'?'warning':'info'">{{statusName(row)}}</el-tag></template>
        </el-table-column>
        <el-table-column label="操作" width="112">
          <template #default="{row}"><el-button text type="primary" :disabled="busy" @click="open(row)">查看与处理</el-button></template>
        </el-table-column>
      </el-table>
      <footer class="row">
        <span>共 {{total}} 版</span>
        <el-button :disabled="busy || !offset" @click="load(offset-limit)">上一页</el-button>
        <el-button :disabled="busy || offset+limit>=total" @click="load(offset+limit)">下一页</el-button>
      </footer>
    </template>
    <article v-else v-loading="busy">
      <h3>{{current.spec.name}} · {{current.spec.code}} · v{{current.version}} <el-tag>{{statusName(current)}}</el-tag></h3>
      <p v-if="current.spec.reason" class="notice">{{current.spec.retirement?'废止':'修订'}}原因　{{current.spec.reason}}</p>
      <p v-if="current.reviewNote" class="notice">复核意见　{{current.reviewNote}}</p>
      <div class="table-wrap">
        <table aria-label="版本定义比较">
          <thead><tr><th>属性</th><th v-if="previous">上版 v{{previous.version}}</th><th>本版 v{{current.version}}</th></tr></thead>
          <tbody>
            <tr v-for="field in details" :key="field.label" :class="{changed:previous && field.from!==field.to}">
              <th>{{field.label}}</th><td v-if="previous">{{field.from||'—'}}</td><td>{{field.to||'—'}}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <template v-if="kind==='codes' && !current.spec.retirement">
        <h3>码值清单 · {{current.spec.values.length}} 项</h3>
        <label v-if="previous"><input v-model="onlyChanges" type="checkbox"/>仅看与前版的差异（{{changes.length}}）</label>
        <div class="table-wrap">
          <table aria-label="正式码值比较">
            <thead><tr><th>码值</th><th v-if="previous">上版含义</th><th>本版含义</th><th v-if="previous">变化</th></tr></thead>
            <tbody><tr v-for="v in codes" :key="v.value" :class="{changed:previous && v.from!==v.to}">
              <th>{{v.value}}</th><td v-if="previous">{{v.from||'—'}}</td><td>{{v.to||'—'}}</td><td v-if="previous">{{v.action}}</td>
            </tr></tbody>
          </table>
          <p v-if="!codes.length">码值及含义无变化。</p>
        </div>
      </template>
      <details>
        <summary>处理记录（{{current.events.length}}）</summary>
        <p v-for="event in current.events" :key="event.revision">{{new Date(event.at).toLocaleString()}} · 用户 {{event.actor}} · {{actions[event.action]}}　{{event.note}}</p>
      </details>
      <div v-if="reviewable">
        <label>复核意见（至少 10 字）
          <el-input v-model.trim="note" type="textarea" :rows="2" maxlength="1000" placeholder="请说明发布依据、适用范围、版本差异与核对结论"/>
        </label>
      </div>
      <footer v-if="!error || previous || current.version===1" class="row">
        <template v-if="current.latest && current.status==='PUBLISHED' && can('author')">
          <el-button type="primary" :disabled="busy" @click="editor={base:current}">{{current.spec.retirement?'重新启用':'修订新版本'}}</el-button>
          <el-button v-if="!current.spec.retirement" :disabled="busy" type="danger" plain @click="editor={base:current,retirement:true}">起草废止通知</el-button>
        </template>
        <template v-if="can('author') && current.authorId===userId && ['REJECTED','DRAFT'].includes(current.status)">
          <el-button :disabled="busy" @click="editor={existing:current,base:previous||undefined}">编辑草稿</el-button>
          <el-button v-if="current.status==='DRAFT'" :disabled="busy" type="primary" @click="transition('submit')">送审</el-button>
        </template>
        <template v-if="reviewable">
          <el-button v-if="current.status==='PENDING_REVIEW'" type="primary" :disabled="busy || note.trim().length<10" @click="transition('approve')">复核通过</el-button>
          <el-button :disabled="busy || note.trim().length<10" @click="transition('reject')">退回</el-button>
        </template>
        <el-button v-if="can('publish') && current.status==='APPROVED' && ![current.authorId,current.reviewerId].includes(userId)"
            type="primary" :disabled="busy" @click="transition('publish')">发布</el-button>
      </footer>
    </article>
  </div>
</template>

<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref} from 'vue'
import {ElMessageBox} from 'element-plus'
import {codeChanges, names, type ReferenceSpec} from '@/api/referenceRegistry'
import type {ReferenceMode} from '@/api/assetReferences'
import {isUnavailable} from '@/api/scopedReports'
import {api, facts, limit, statuses, steps, type Step, type Version} from '../referenceGovernance'
import {errorText} from '../metricGovernance'
import ReferenceEditor from './ReferenceEditor.vue'

const props=defineProps<{department:string;actions:string[];userId:number}>()
const emit=defineEmits<{unavailable:[]}>()
const can=(action:string)=>props.actions.includes(action)
const hints={codes:'按编号、码值或含义检索',standards:'按编号、业务定义或码表检索',definitions:'按制度文号、条号或正文检索'}
const actions={create:'创建草稿',edit:'编辑草稿',...steps}
const statusName=(row:Version)=>statuses[row.status]
function describe(s:ReferenceSpec){
  if(s.retirement)return '废止通知'
  if(s.kind==='standards')return [s.dataType,s.unit,s.codeTable].filter(Boolean).join(' · ')
  if(s.kind==='codes')return s.values.length+' 个码值'
  return s.clauses.length+' 条 · '+s.clauses.reduce((n,c)=>n+(c.items?.length||0),0)+' 处关联'
}
const kind=ref<ReferenceMode>('codes')
const rows=ref<Version[]>([]), current=ref<Version>(), previous=ref<Version|null>(null)
const editor=ref<{existing?:Version;base?:Version;retirement?:boolean}>()
const status=ref(''), q=ref(''), total=ref(0), offset=ref(0), busy=ref(false)
const message=ref(''), error=ref(''), note=ref(''), onlyChanges=ref(false)
const reviewable=computed(()=>current.value && can('review') && current.value.authorId!==props.userId &&
  ['PENDING_REVIEW','APPROVED'].includes(current.value.status))
const details=computed(()=>{
  const before=previous.value?facts(previous.value.spec):{}
  const after=current.value?facts(current.value.spec):{}
  return [...new Set([...Object.keys(before),...Object.keys(after)])].map(label=>({label,from:before[label],to:after[label]}))
})
const changes=computed(()=>codeChanges(previous.value?.spec.values||[],current.value?.spec.values||[]))
const codes=computed(()=>{
  if(previous.value && onlyChanges.value)return changes.value
  const changed=new Map(changes.value.map(v=>[v.value,v]))
  const all=(current.value?.spec.values||[]).map(v=>changed.get(v.value)??{value:v.value,from:v.name,to:v.name,action:'不变'})
  return [...all,...changes.value.filter(v=>!v.to)]
})

const controller=new AbortController()
const signal=controller.signal
onBeforeUnmount(()=>controller.abort())
onMounted(()=>load(0))
async function run(fn:()=>Promise<void>){
  if(busy.value || signal.aborted)return
  busy.value=true
  message.value=error.value=''
  try{await fn()}catch(cause){
    if(signal.aborted)return
    if(isUnavailable(cause)){
      rows.value=[]
      current.value=editor.value=undefined
      previous.value=null
      emit('unavailable')
    }else error.value=errorText(cause)
  }finally{busy.value=false}
}
function load(start:number){
  return run(async()=>{
    rows.value=[]
    const page=await api.list({departmentId:props.department,kind:kind.value,q:q.value.trim(),status:status.value,offset:start},signal)
    total.value=page.total
    offset.value=start
    rows.value=page.data
  })
}
function reset(next:ReferenceMode){
  kind.value=next
  q.value=status.value=''
  load(0)
}
function close(){
  if(editor.value){editor.value=undefined;message.value=error.value='';return}
  current.value=undefined
  previous.value=null
  load(offset.value)
}
function open(row:Version){
  run(async()=>{
    previous.value=row.version>1?await api.previous(row,signal):null
    current.value=row
    onlyChanges.value=!!previous.value
    note.value=''
  })
}
function save(spec:ReferenceSpec){
  const target=editor.value
  if(!target)return
  run(async()=>{
    const saved=target.existing?await api.edit(target.existing,spec):await api.create(props.department,spec,target.base?.id)
    editor.value=undefined
    current.value=saved
    previous.value=target.base??null
    onlyChanges.value=!!target.base
    message.value='草稿已保存，请核对内容并送审。'
  })
}
async function transition(action:Step){
  const row=current.value
  if(!row)return
  if(action==='publish'){
    try{await ElMessageBox.confirm('确认发布 '+row.spec.name+' v'+row.version+'？自 '+row.spec.validFrom+
      (row.spec.retirement?' 起废止。':' 起生效。')+'发布后仅可修订新版本。','发布确认',{confirmButtonText:'确认发布',cancelButtonText:'取消'})}
    catch{return}
  }
  run(async()=>{
    current.value=await api.act(row,action,action==='approve'||action==='reject'?note.value.trim():'')
    note.value=''
    message.value=steps[action]+'成功。'
  })
}
</script>

<style scoped>
.reference-management{background:white;padding:20px;border:1px solid #dbe4ef;border-radius:10px;min-width:0;color:#24384d}
h2,h3{margin:0 0 8px}h2{font-size:18px}h3{font-size:16px}
.row,.modes{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:16px}
header,.row:first-child{justify-content:space-between}
small{display:block;color:#62738b;line-height:1.5}
.modes button,select{padding:7px 14px;border:1px solid #d8e2ef;background:#fff;border-radius:6px;color:#344c6c;cursor:pointer}
.modes button[aria-pressed=true]{color:#115ac2;background:#e9f2ff;border-color:#a8c7fe;font-weight:600}
form .el-input{flex:1;min-width:min(100%,200px)}
article,footer,.table-wrap,details,.el-alert{margin:16px 0}
.table-wrap{max-height:440px;overflow:auto}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:14px;line-height:1.6;text-align:left}
th,td{vertical-align:top;padding:8px 10px;border-bottom:1px solid #dce5f1;white-space:pre-line;overflow-wrap:anywhere}
th:first-child{min-width:90px;width:16%}
thead th{color:#516986;background:#f0f5fb;position:sticky;top:0}
.changed{background:#fff8e6}
.notice{color:#4c5f75;padding:10px;background:#f6f9fc;border-radius:6px}
summary{color:#1264bb;cursor:pointer}p{overflow-wrap:anywhere}
</style>
