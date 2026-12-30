<template>
  <div class="management-layout">
    <nav class="manage-rail" aria-label="业务知识治理">
      <div class="group">业务知识治理</div>
      <button :aria-pressed="!reportMode && !metricMode && !extraMode" :disabled="busy" title="业务规则" aria-label="业务规则" @click="setMode(false)"><BookOpen :size="19"/><span>业务规则</span></button>
      <button :aria-pressed="reportMode" :disabled="busy" title="报送口径" aria-label="报送口径" @click="setMode(true)"><Table2 :size="19"/><span>报送口径</span></button>
      <button v-if="metricsEnabled" :aria-pressed="metricMode" :disabled="busy" title="指标治理" aria-label="指标治理" @click="setMode(false,true)"><ChartNoAxesCombined :size="19"/><span>指标治理</span></button>
      <button :aria-pressed="extraMode==='registry'" :disabled="busy" title="码表与制度治理" aria-label="码表与制度治理" @click="setMode(false,false,'registry')"><BookOpen :size="19"/><span>码表与制度治理</span></button>
      <button v-if="can('review') && metricsEnabled" :aria-pressed="extraMode==='cases'" :disabled="busy" title="复用案例审核" aria-label="复用案例审核" @click="setMode(false,false,'cases')"><ShieldCheck :size="19"/><span>复用案例审核</span></button>
      <p>编制、审核和发布需由不同账户完成。</p>
    </nav>
  <main class="knowledge manage-main">
    <header class="head"><div><h1>部门业务知识治理</h1><p>仅可使用当前部门已授权的资产。</p></div>
      <div class="toolbar scope">
        <el-select v-model="department" aria-label="选择部门" :disabled="busy" placeholder="选择部门" @change="changeDepartment">
          <el-option v-for="d in departments" :key="d.id" :label="d.name" :value="d.id"/>
        </el-select>
        <span v-if="duties.length" class="dc-chip"><ShieldCheck :size="15"/>{{duties.join(' · ')}}</span>
        <el-button @click="refresh" :loading="busy"><RefreshCw :size="15"/>刷新</el-button>
      </div>
    </header>
    <el-alert v-if="error" :title="error" type="error" :closable="false"/>
    <section class="dc-card panel">
      <p v-if="!department && !busy && !error" class="dc-muted">当前没有可管理的部门，请核对岗位授权。</p>
      <div v-if="!reportMode && !metricMode && !extraMode" class="head">
        <h2>业务规则</h2>
        <el-button v-if="can('author')" type="primary" @click="newDraft()">新增规则</el-button>
      </div>
      <template v-if="!reportMode && !metricMode && !extraMode">
      <el-table :data="rules" v-loading="busy" empty-text="暂无规则">
        <el-table-column prop="code" label="编号" min-width="135"/><el-table-column prop="name" label="规则名称" min-width="160"/><el-table-column prop="datasetId" label="资产标识" min-width="150"/>
        <el-table-column prop="version" label="版本" width="75"/><el-table-column label="状态" min-width="100"><template #default="{row}"><el-tag :type="row.status==='PUBLISHED'?'success':row.status==='PENDING_REVIEW'?'warning':'info'">{{statuses[row.status]||row.status}}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="190"><template #default="{row}"><el-button link type="primary" @click="inspect(row)">查看</el-button><el-button v-if="row.status==='DRAFT'&&row.authorId===userId&&can('author')" link @click="editDraft(row)">编辑</el-button><el-button v-if="['PUBLISHED','REJECTED'].includes(row.status)&&can('author')" link @click="newDraft(row)">新版本</el-button></template></el-table-column>
      </el-table>
      <el-button :disabled="offset===0||busy" @click="page(-50)">上一页</el-button><el-button :disabled="rules.length<50||busy" @click="page(50)">下一页</el-button>
      </template>
      <ReferenceGovernance v-else-if="extraMode==='registry' && department && !busy" :key="department" :department="department" :actions="actions" :user-id="userId" @unavailable="clearAccess"/>
      <MetricCaseReview v-else-if="extraMode==='cases' && can('review') && metricsEnabled && department && !busy" :key="department" :department="department" :actions="actions" :user-id="userId" @unavailable="clearAccess"/>
      <MetricGovernance v-else-if="metricMode && department && !busy" :key="department" :department="department" :actions="actions" :user-id="userId" @unavailable="clearAccess"/>
      <ReportsPanel v-else-if="reportMode && department && !busy" :key="department" :department="department" :actions="actions" :user-id="userId" @unavailable="clearAccess" />
    </section>
    <section v-if="!reportMode && !metricMode && !extraMode && selected" class="dc-card panel">
      <div class="head"><h2>{{selected.name}} · v{{selected.version}}</h2><el-tag>{{statuses[selected.status]||selected.status}}</el-tag></div>
      <p>编制人 {{selected.authorId}} · 审核人 {{selected.reviewerId??'—'}} · 发布人 {{selected.publisherId??'—'}}</p>
      <pre>{{selected.content}}</pre><p v-if="selected.reviewNote">审核意见：{{selected.reviewNote}}</p>
      <el-input v-if="selected.status==='PENDING_REVIEW'&&can('review')&&selected.authorId!==userId" v-model="note" type="textarea" :maxlength="2000" placeholder="审核意见（至少10字符）"/>
      <div class="toolbar">
        <el-button v-if="selected.status==='DRAFT'&&selected.authorId===userId&&can('author')" type="primary" :disabled="busy" @click="transition('submit')">送审</el-button>
        <template v-if="selected.status==='PENDING_REVIEW'&&selected.authorId!==userId&&can('review')"><el-button type="primary" :disabled="busy||note.trim().length<10" @click="transition('approve')">审核通过</el-button><el-button :disabled="busy||note.trim().length<10" @click="transition('reject')">退回</el-button></template>
        <el-button v-if="selected.status==='APPROVED'&&selected.authorId!==userId&&selected.reviewerId!==userId&&can('publish')" type="primary" :disabled="busy" @click="transition('publish')">发布</el-button>
      </div>
    </section>
    <el-dialog v-model="dialog" :title="editing?'编辑草稿':'新增规则版本'" width="min(680px,95vw)" :close-on-click-modal="false">
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item label="资产"><div v-if="!editing&&!fixedAsset" class="toolbar"><el-input v-model="assetQuery" placeholder="检索本部门资产" @keyup.enter.prevent="searchAssets"/><el-button @click="searchAssets">检索</el-button></div>
          <el-select v-if="!editing&&!fixedAsset" v-model="form.datasetId" placeholder="选择已授权资产" style="width:100%"><el-option v-for="a in assets" :key="a.id" :label="a.name+' · '+a.tableName" :value="a.id"/></el-select><span v-else>{{form.datasetId}}</span>
          <div v-if="!editing&&!fixedAsset"><el-button :disabled="assetOffset===0" @click="assetPage(-50)">上一页</el-button><el-button :disabled="assets.length<50" @click="assetPage(50)">下一页</el-button></div></el-form-item>
        <el-form-item label="规则编号"><el-input v-model="form.code" :disabled="!!editing||fixedAsset" placeholder="RULE_CODE"/></el-form-item>
        <el-form-item label="规则名称"><el-input v-model="form.name" :maxlength="200"/></el-form-item>
        <el-form-item label="业务规则（仅合成示例）"><el-input v-model="form.content" type="textarea" :rows="8" :maxlength="20000"/></el-form-item>
        <el-alert v-if="dialogError" :title="dialogError" type="error" :closable="false"/><el-button type="primary" native-type="submit" :loading="busy">保存草稿</el-button>
      </el-form>
    </el-dialog>
  </main>
  </div>
</template>
<script setup lang="ts">
import {computed,defineAsyncComponent,onMounted,ref,watchEffect} from 'vue'
import {BookOpen, Table2, ChartNoAxesCombined, RefreshCw, ShieldCheck} from 'lucide-vue-next'
const ReportsPanel=defineAsyncComponent(()=>import('../components/ReportsPanel.vue'))
const ReferenceGovernance=defineAsyncComponent(()=>import('../components/ReferenceGovernance.vue'))
const MetricCaseReview=defineAsyncComponent(()=>import('../components/MetricCaseReview.vue'))
const extraMode=ref<''|'registry'|'cases'>('')
const MetricGovernance=defineAsyncComponent(()=>import('../components/MetricGovernance.vue'))
const reportMode=ref(false),metricMode=ref(false),metricsEnabled=ref(false)
import {ElMessageBox} from 'element-plus'
import axios from 'axios'
import {scopedKnowledgeApi as api,type ScopedKnowledgeRule,type ScopedKnowledgeDepartment} from '@/api/client'
const statuses:Record<string,string>={DRAFT:'草稿',PENDING_REVIEW:'待审核',APPROVED:'已审核',REJECTED:'已退回',PUBLISHED:'已发布',SUPERSEDED:'已替代'}
const departments=ref<ScopedKnowledgeDepartment[]>([]),department=ref(''),userId=ref(0),rules=ref<ScopedKnowledgeRule[]>([]),selected=ref<ScopedKnowledgeRule|null>(null),offset=ref(0),busy=ref(false),error=ref(''),note=ref('')
const dialog=ref(false),dialogError=ref(''),editing=ref<ScopedKnowledgeRule|null>(null),fixedAsset=ref(false),form=ref({datasetId:'',code:'',name:'',content:''}),assets=ref<{id:string;name:string;tableName:string}[]>([]),assetQuery=ref(''),assetOffset=ref(0)
const actions=computed(()=>departments.value.find(d=>d.id===department.value)?.actions||[])
const can=(action:string)=>actions.value.includes(action)
const duties=computed(()=>[can('author')?'编制员':'',can('review')?'审核员':'',can('publish')?'发布员':''].filter(Boolean))
const emit=defineEmits<{section:[label:string]}>()
watchEffect(()=>emit('section',extraMode.value==='registry'?'码表与制度治理':extraMode.value==='cases'?'复用案例审核':metricMode.value?'指标治理':reportMode.value?'报送口径':'业务规则'))
function msg(e:unknown){const detail=axios.isAxiosError(e)?e.response?.data?.detail:undefined;return typeof detail==='string'?detail:'操作失败，请刷新后重试'}
let epoch=0,assetEpoch=0
async function load(){const id=department.value,token=++epoch;selected.value=null;rules.value=[];error.value='';if(extraMode.value==='cases'&&(!can('review')||!metricsEnabled.value))extraMode.value='';if(!id||reportMode.value||metricMode.value||extraMode.value){busy.value=false;return}busy.value=true;try{const list=await api.rules(id,offset.value);if(token===epoch)rules.value=list}catch(e){if(token===epoch)error.value=msg(e)}finally{if(token===epoch)busy.value=false}}
function clearAccess() {
  ++epoch
  ++assetEpoch
  busy.value = dialog.value = false
  departments.value = []
  department.value = ''
  selected.value = null
  rules.value = []
  assets.value = []
  error.value = '当前授权或数据状态已变化，请刷新后重新选择部门。'
}
function setMode(reports:boolean,metrics=false,extra:''|'registry'|'cases'='') {
  if ((reportMode.value === reports && metricMode.value===metrics && extraMode.value===extra) || busy.value) return
  extraMode.value=extra
  metricMode.value=metrics
  reportMode.value = reports
  changeDepartment()
}
async function refresh(){++epoch;++assetEpoch;dialog.value=false;busy.value=true;try{const ctx=await api.context();metricsEnabled.value=ctx.metricsEnabled===true;if(!metricsEnabled.value)metricMode.value=false;departments.value=ctx.departments;userId.value=ctx.userId;if(!ctx.departments.some(d=>d.id===department.value)){department.value=ctx.departments[0]?.id||'';offset.value=0}await load()}catch(e){clearAccess();error.value=msg(e)}finally{busy.value=false}}
function changeDepartment(){++assetEpoch;dialog.value=false;offset.value=0;void load()}
function page(delta:number){offset.value=Math.max(0,offset.value+delta);void load()}
function inspect(row:ScopedKnowledgeRule){selected.value=row;note.value=''}
async function loadAssets(){const token=++assetEpoch;try{const rows=await api.assets(department.value,assetQuery.value,assetOffset.value);if(token===assetEpoch)assets.value=rows}catch(e){if(token===assetEpoch)dialogError.value=msg(e)}}
function searchAssets(){assetOffset.value=0;void loadAssets()}
function assetPage(delta:number){assetOffset.value=Math.max(0,assetOffset.value+delta);void loadAssets()}
function newDraft(row?:ScopedKnowledgeRule){editing.value=null;fixedAsset.value=!!row;form.value=row?{datasetId:row.datasetId,code:row.code,name:row.name,content:row.content}:{datasetId:'',code:'',name:'',content:''};dialogError.value='';assetQuery.value='';assetOffset.value=0;assets.value=[];dialog.value=true;if(!row)void loadAssets()}
function editDraft(row:ScopedKnowledgeRule){newDraft(row);editing.value=row}
async function save(){if(busy.value)return;busy.value=true;dialogError.value='';try{if(editing.value)await api.edit(editing.value.id,{revision:editing.value.revision,name:form.value.name,content:form.value.content});else await api.create({departmentId:department.value,...form.value});dialog.value=false;await load()}catch(e){dialogError.value=msg(e)}finally{busy.value=false}}
async function transition(action:string){const row=selected.value;if(!row||busy.value)return;try{await ElMessageBox.confirm('确认执行该状态变更？','知识治理')}catch{return}busy.value=true;try{await api.transition(row.id,row.revision,action,note.value);await load()}catch(e){error.value=msg(e)}finally{busy.value=false}}
onMounted(refresh)
</script>
<style scoped>
.head, .toolbar { display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap }
.head h1, .head h2 { margin:0; font-size:24px }
.head h2 { font-size:19px }
.head p { color:var(--dc-text-2); font-size:14px; margin:3px 0 0 }
.panel { min-width:0; padding:clamp(18px,1.5vw,26px); margin-top:18px }
.toolbar { justify-content:flex-start; margin:12px 0 }
.toolbar .el-select, .toolbar .el-input { width:min(260px,100%) }
.scope { margin:0 }
.scope .el-select { width:min(218px,100%) }
.scope .el-button svg { margin-right:6px }
.el-table { margin:16px 0 }
pre { white-space:pre-wrap; overflow-wrap:anywhere; font-family:inherit; line-height:1.7 }
.knowledge>.el-alert { margin-top:14px }
@media(max-width:720px){ .panel{padding:14px}.head h1{font-size:21px}.scope{gap:8px}.scope .el-select{width:min(170px,100%)} }
</style>
