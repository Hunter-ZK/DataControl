<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError } from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowRight, CheckCheck, Database, GitCompareArrows, RefreshCw } from 'lucide-vue-next'
import type { OrganizationDetail } from '@/api/client'
import { cardinalities, contractFields, cycles, fieldLabel, partitions, stateNames, tableTypes, term,
  type ContractAsset, type GrainContract, type GrainDraft, type JoinCandidate, type JoinDraft } from '@/api/metadataContracts'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'
import { formatsFor } from '@/utils/scopedSqlDraft'
import InventoryForm from './InventoryForm.vue'
import { displayKind, kindLabels } from '@/utils/fieldUsage'
import { registry, type Choice, type Register } from '../metadataContracts'

const props=defineProps<{unit:OrganizationDetail}>()
const department=ref(props.unit.departments.find(d=>d.name==='统计部')?.id||props.unit.departments[0]?.id||'')
const api=computed(()=>registry(props.unit.id,department.value))
const state=ref<Register>(),source=computed(()=>state.value?.asset),current=computed(()=>state.value?.contract)
const history=computed(()=>state.value?.history||[])
const tab=ref<'grain'|'join'|'review'>('grain')
const categories=Object.entries(kindLabels).filter(([key])=>key!=='unknown')
const fieldFilter=ref('')
type EditingGrain=GrainDraft & {fieldKinds:Record<string,string>;dateFormats:Record<string,string>}
const draft=ref<EditingGrain>(),join=ref<JoinDraft>(),target=ref<ContractAsset>(),right=ref<GrainContract|null>()
const busy=ref(false),error=ref(''),selected=ref<string[]>([]),joinVersion=ref(0)
const fields=computed(()=>source.value?.fields||[])
const matchingFields=computed(()=>fields.value.filter(f=>(f.name+' '+(f.label||'')).toLowerCase().includes(fieldFilter.value.toLowerCase())))
const isDateKey=(id:string)=>draft.value?.businessDate===id || draft.value?.partitionKeys.includes(id)
function availableFormats(id:string,type:string){
  const choices:string[]=formatsFor({dataType:type})
  return draft.value?.businessDate===id ? choices.filter(f=>!['YYYY','MM','DD'].includes(f)) : [...choices,'manual']
}
function usageText(version:GrainContract,id:string){
  const fmt=version.dateFormats?.[id]
  const kind=version.fieldKinds?.[id] || (version.businessDate===id?'time':version.snapshotMeasures.includes(id)?'measure':'unknown')
  return [version.businessDate===id||version.partitionKeys.includes(id)?'技术':kindLabels[displayKind(kind as import('@/api/client').FieldKind)], fmt==='manual'?'非日期分区':fmt].filter(Boolean).join(' · ')
}
const approved=computed(()=>state.value?.relations.filter(r=>r.status==='approved')||[])
const pending=computed(()=>history.value.filter(r=>(r.storedStatus||r.status)==='pending'))
const pendingDataset=computed(()=>pending.value.some(r=>r.kind==='dataset'))
const permitted=computed(()=>pending.value.filter(r=>r.status==='pending'&&r.authorId!==state.value?.actorId))
const batchKind=computed(()=>permitted.value.find(r=>selected.value.includes(r.id))?.kind)
const alternatives=computed(()=>state.value?.assets.filter(a=>a.datasetId!==source.value?.datasetId&&a.hasContract)||[])
const isPending=(id:string)=>history.value.some(r=>r.kind==='join'&&r.targetId===id&&r.storedStatus==='pending')
const names=computed(()=>new Map(props.unit.users.map(u=>[u.id,u.displayName])))
const actor=(id:number|null)=>id===null?'待复核':names.value.get(id)||'单位外审批人'
const targetLabel=(id:string)=>state.value?.assets.find(a=>a.datasetId===id)?.bizName||'待重新核对'
const ordered=computed(()=>draft.value?.partitionState==='ordered')
const snapshots=computed(()=>draft.value?.tableType==='snapshot')
const needsRole=(id:string)=>!!draft.value&&[...draft.value.keys,...draft.value.distinctKeys,...draft.value.snapshotMeasures].includes(id)
const asTemplate=ref(false),manualMode=ref(false)
const fixed=computed(()=>!!join.value?.templateId)
const actionName={approve:'批准发布',reject:'驳回',revoke:'撤回'}
let token=0
function reset(){
  draft.value=join.value=target.value=right.value=undefined
  asTemplate.value=manualMode.value=false
  error.value=''
}
function failure(e:unknown){
  const code=isAxiosError(e)?e.response?.status:0
  const detail=isAxiosError(e)?e.response?.data?.detail:undefined
  if([401,403,404].includes(code||0)){state.value=undefined;reset()}
  error.value=typeof detail==='string'&&[409,422].includes(code||0)?detail:
    code===422?'请检查字段、角色、有效时间和必填条件。':'无法核对当前授权或版本，请重新读取。'
}
async function read(id=''){
  const currentToken=++token
  busy.value=true
  state.value=undefined
  selected.value=[]
  reset()
  try{
    if(!department.value)return
    const result=await api.value.read(id)
    if(token===currentToken){
      if(result.enabled)state.value=result
      else error.value='当前环境未开放粒度与关联治理。'
    }
  }catch(e){if(currentToken===token)failure(e)}
  finally{if(currentToken===token)busy.value=false}
}
function toTab(t:typeof tab.value){
  reset()
  selected.value=[]
  tab.value=t
}
async function write(fn:()=>Promise<unknown>,label:string){
  if(busy.value)return
  const stamp=++token
  const key=source.value?.datasetId
  busy.value=true
  error.value=''
  try{
    await fn()
    if(stamp!==token)return
    ElMessage.success(label)
    tab.value='review'
    await read(key)
  }catch(e){if(stamp===token)failure(e)}
  finally{if(stamp===token)busy.value=false}
}
function edit(){
  if(!source.value)return
  // A stale definition can contain retired field identifiers. Require an explicit re-declaration.
  const v=current.value?.status==='stale'?undefined:current.value
  fieldFilter.value=''
  draft.value={inventory:{...v?.inventory},fieldInfo:JSON.parse(JSON.stringify(v?.fieldInfo||{})),
    fieldKinds:Object.fromEntries(Object.entries(v?.fieldKinds||{}).map(([k,s])=>[k,displayKind(s as import('@/api/client').FieldKind)])),dateFormats:{...v?.dateFormats},partitionDayOffset:v?.partitionDayOffset||0,
    datasetId:source.value.datasetId,grain:v?.grain||'',source:v?.source||'',
    tableType:v?.tableType||'unknown',keys:[...(v?.keys||[])],unique:v?.unique||false,
    validFrom:v?.validFrom||'',validTo:v?.validTo||null,partitionState:v?.partitionState||'unknown',
    partitionKeys:[...(v?.partitionKeys||[])],requiredPartition:v?.requiredPartition||false,
    businessDate:v?.businessDate||null,snapshotCycle:v?.snapshotCycle||'none',
    windowStart:v?.windowStart||null,windowEnd:v?.windowEnd||null,roles:{...v?.roles},
    snapshotMeasures:[...(v?.snapshotMeasures||[])],distinctKeys:[...(v?.distinctKeys||[])]}
}
function move(i:number,step:number){
  if(!draft.value)return
  const keys=draft.value.partitionKeys
  const id=keys[i]
  if(id&&i+step>=0&&i+step<keys.length){
    keys.splice(i,1)
    keys.splice(i+step,0,id)
  }
}
function updateType(){
  const d=draft.value
  if(!d)return
  if(!snapshots.value){d.snapshotMeasures=[];d.snapshotCycle='none'}
  if(d.tableType!=='history')d.windowStart=d.windowEnd=null
}
function updatePartition(){
  if(draft.value&&!ordered.value){draft.value.partitionKeys=[];draft.value.requiredPartition=false}
}
function submitGrain(){
  const d=draft.value
  if(!d)return
  if(!d.keys.length||[...d.keys,...d.snapshotMeasures,...d.distinctKeys].some(id=>!d.roles[id]?.trim())){
    error.value='请至少选择一个业务键，并明确所有键、度量及去重字段的业务角色。';return
  }
  const roles=Object.fromEntries(Object.entries(d.roles).filter(([,v])=>v?.trim()))
  if(containsSensitiveInput(d.grain,d.source,...Object.values(roles))){error.value=metadataWarning;return}
  if(ordered.value&&!d.partitionKeys.length){error.value='请选择分区字段并确认先后顺序。';return}
  if(snapshots.value&&(!d.businessDate||d.snapshotCycle==='none')){error.value='快照表需明确业务日期和周期。';return}
  if(d.validTo&&d.validTo<=d.validFrom){error.value='截止日应晚于生效日。';return}
  const fieldKinds=Object.fromEntries(Object.entries(d.fieldKinds).filter(([,v])=>v))
  const dateFormats:Record<string,string>={}
  for(const f of fields.value.filter(f=>isDateKey(f.id))){
    const fmt=d.dateFormats[f.id]||(f.type.trim().toUpperCase()==='DATE'?'DATE':'')
    if(!fmt||!availableFormats(f.id,f.type).includes(fmt)){
      fieldFilter.value=f.name
      error.value='请核对 '+f.name+' 的存储格式。'
      return
    }
    dateFormats[f.id]=fmt
  }
  if(d.businessDate)fieldKinds[d.businessDate]='technical'
  for(const id of d.partitionKeys)fieldKinds[id]='technical'
  for(const id of d.snapshotMeasures)fieldKinds[id]='measure'
  const partitionDayOffset=!ordered.value||d.partitionKeys.includes(d.businessDate||'') ? 0 : d.partitionDayOffset||0
  const clean=(v:unknown)=>JSON.parse(JSON.stringify(v,(_key,value)=>value===''?undefined:value))
  void write(()=>api.value.propose({...d,inventory:clean(d.inventory),fieldInfo:clean(d.fieldInfo),roles,fieldKinds,dateFormats,partitionDayOffset,validTo:d.validTo||null},current.value?.version||0),'已提交粒度定义，请另一位管理员复核。')
}
function nominate(row:JoinCandidate){
  reset()
  target.value=row.target
  right.value=row.targetContract
  const prior=history.value.find(r=>r.kind==='join'&&r.targetId===row.targetId&&(r.storedStatus||r.status)==='approved')
  joinVersion.value=row.baseVersion??prior?.version??0
  join.value={datasetId:row.datasetId,targetId:row.targetId,source:row.source,
    validFrom:row.validFrom,validTo:row.validTo||null,cardinality:row.cardinality||'unknown',
    direction:'left_to_right',preserve:'left',aggregateSide:'left',nullPolicy:'no_match',
    timeAlignment:'same_day',pairs:row.pairs.map(p=>({...p})),templateId:row.templateId,clauseId:row.clauseId}
}
async function manual(id:string){
  if(!source.value||!id)return
  const stamp=++token
  busy.value=true
  reset()
  try{
    const data=await api.value.read(source.value.datasetId,id)
    if(stamp!==token)return
    if(!data.target||!data.targetContract){error.value='目标表尚未批准粒度定义。';return}
    const from=[current.value?.validFrom,data.targetContract.validFrom].filter((v):v is string=>!!v).sort().pop()||''
    const end=[current.value?.validTo,data.targetContract.validTo].filter((v):v is string=>!!v).sort()[0]||null
    nominate({datasetId:source.value.datasetId,targetId:id,source:'',validFrom:from,validTo:end,cardinality:'unknown',
      direction:'left_to_right',preserve:'left',aggregateSide:'left',nullPolicy:'no_match',timeAlignment:'same_day',
      pairs:[{left:'',right:'',role:''}],target:data.target,targetContract:data.targetContract})
    manualMode.value=true
  }catch(e){if(stamp===token)failure(e)}finally{if(stamp===token)busy.value=false}
}
function submitJoin(){
  const j=join.value
  if(!j||!current.value||!right.value)return
  if(!j.pairs.length){error.value='请至少添加一对字段。';return}
  if(!asTemplate.value&&(j.cardinality==='unknown'||!right.value.unique||
    right.value.keys.some(id=>!j.pairs.some(p=>p.right===id)))){
    error.value='请确认基数，并覆盖右侧已声明唯一的完整联合键。';return
  }
  if(!asTemplate.value&&!j.pairs.some(p=>p.left===current.value?.businessDate&&p.right===right.value?.businessDate)){
    error.value='同日关联必须包含左右两侧登记的业务日期。';return
  }
  if(j.pairs.some(p=>!p.role||current.value?.roles[p.left]!==p.role||right.value?.roles[p.right]!==p.role)){
    error.value='关联角色需与左右字段已核准的业务角色一致。';return
  }
  if(j.validTo&&j.validTo<=j.validFrom){error.value='截止日应晚于生效日。';return}
  if(containsSensitiveInput(j.source,...j.pairs.map(p=>p.role))){error.value=metadataWarning;return}
  if(asTemplate.value){
    const prior=history.value.find(r=>r.kind==='template'&&r.targetId===j.targetId&&(r.storedStatus||r.status)==='approved')
    void write(()=>api.value.template({...j,validTo:j.validTo||null},prior?.version||0),'模板已提交，批准后只用于生成候选。')
    return
  }
  void write(()=>api.value.join({...j,validTo:j.validTo||null},joinVersion.value),'关联规则已提交，复核通过后才能使用。')
}
async function decide(ids:string[],action:Choice){
  const stamp=token
  const copy=[...ids]
  try{
    await ElMessageBox.confirm(action==='revoke'?'撤回后将无法继续使用依赖该版本的方案。':
      '已核对每项定义的来源、字段角色、声明与有效期？',actionName[action]+' · '+copy.length+' 项',
      {confirmButtonText:'确认'+actionName[action],cancelButtonText:'取消',type:'warning'})
  }catch{return}
  if(stamp!==token)return
  await write(()=>api.value.decide(copy,action),'已记录审核决定。')
}
onMounted(()=>{void read()})
onBeforeUnmount(()=>{++token})
usePageRecheck(()=>{if(!busy.value&&!draft.value&&!join.value)return read(source.value?.datasetId)})
</script>

<template>
  <fieldset class="contracts" :disabled="busy" :aria-busy="busy">
    <div class="toolbar">
      <label>所属部门
        <select v-model="department" @change="read()">
          <option v-for="d in unit.departments" :key="d.id" :value="d.id">{{ d.name }}</option>
        </select>
      </label>
      <div class="grow">
        <span>数据集</span>
        <el-select aria-label="选择数据集" :model-value="source?.datasetId" filterable :disabled="busy||!state?.assets.length"
          placeholder="输入表名或业务名称" @change="read">
          <el-option v-for="a in state?.assets" :key="a.datasetId" :value="a.datasetId" :label="a.bizName+' · '+a.tableName"/>
        </el-select>
      </div>
      <button type="button" @click="read(source?.datasetId)"><RefreshCw :size="15"/>刷新版本</button>
    </div>
    <p v-if="!department">请先创建部门，再登记该部门的元数据。</p>
    <p v-else-if="busy" role="status">正在核对授权和版本…</p>
    <p v-else-if="state&&!source">该部门没有可管理的数据集。</p>
    <template v-if="state?.enabled && source">
      <div class="switch">
        <button :aria-pressed="tab==='grain'" @click="toTab('grain')"><Database :size="15"/>业务粒度</button>
        <button :aria-pressed="tab==='join'" @click="toTab('join')"><GitCompareArrows :size="15"/>关联规则 · {{ approved.length }}</button>
        <button :aria-pressed="tab==='review'" @click="toTab('review')"><CheckCheck :size="15"/>版本复核 · {{ pending.length }}</button>
      </div>
      <section v-if="tab==='grain'&&!draft" class="box">
        <div class="line">
          <h3>{{ source.bizName }} <small v-if="current" :class="current.status">v{{ current.version }} · {{ stateNames[current.status] }}</small></h3>
          <button v-if="pendingDataset" @click="toTab('review')">查看待复核版本</button>
          <button v-else class="primary" @click="edit">{{ current?'修订定义':'登记粒度' }}</button>
        </div>
        <template v-if="current">
          <p class="statement">每行代表 {{ current.grain }}</p>
          <dl>
            <dt>业务键</dt><dd>{{ contractFields(source,current.keys) }} · {{ current.unique?'已声明组合唯一':'未声明唯一' }}</dd>
            <dt>时间口径</dt><dd>{{ tableTypes[current.tableType] }} · {{ fieldLabel(source,current.businessDate) }} · 周期{{ cycles[current.snapshotCycle] }}</dd>
            <template v-if="current.tableType==='history'"><dt>有效时间窗</dt><dd>{{ fieldLabel(source,current.windowStart) }} 至 {{ fieldLabel(source,current.windowEnd) }}</dd></template>
            <dt>物理分区</dt><dd>{{ partitions[current.partitionState] }}<template v-if="current.partitionKeys.length"> · {{ contractFields(source,current.partitionKeys) }} · {{ current.requiredPartition?'必填':'选填' }}</template></dd>
            <dt v-if="current.partitionDayOffset">分区日期</dt><dd v-if="current.partitionDayOffset">统计日偏移 {{current.partitionDayOffset}} 天</dd>
            <dt>期末度量</dt><dd>{{ contractFields(source,current.snapshotMeasures) }}</dd>
            <dt>去重字段</dt><dd>{{ contractFields(source,current.distinctKeys) }}</dd>
            <dt>来源与有效期</dt><dd>{{ current.source }} · {{ term(current) }}</dd>
            <dt>责任人</dt><dd>{{ actor(current.authorId) }} 提交 · {{ actor(current.reviewerId) }} 复核</dd>
          </dl>
          <InventoryForm :value="current" :fields="fields"/>
          <details><summary>字段与业务角色 · {{ fields.length }} 列</summary>
            <div class="scroll"><table><thead><tr><th>字段</th><th>类型</th><th>用途与格式</th><th>业务角色</th></tr></thead>
              <tbody><tr v-for="f in fields" :key="f.id"><td>{{ fieldLabel(source,f.id) }}</td><td>{{ f.type }}</td><td>{{usageText(current,f.id)}}</td><td>{{ current.roles[f.id]||'未登记' }}</td></tr></tbody>
            </table></div>
          </details>
        </template>
        <p v-else>该表尚未登记业务粒度。请确认每行的含义、业务键与时间口径，再提交其他管理员复核。</p>
      </section>
      <form v-else-if="tab==='grain'&&draft" class="box" @submit.prevent="submitGrain">
        <h3>{{ source.bizName }} · {{ current?'修订':'新建' }}定义</h3>
        <p v-if="current?.status==='stale'" class="statement">字典已变化，请重新登记字段和时间口径。原版本保留在版本复核中。</p>
        <p>只填写字典定义和来源说明。请勿粘贴样本值、账号、密钥或 SQL。</p>
        <div class="grid">
          <label>每行代表什么<input v-model.trim="draft.grain" required maxlength="160" placeholder="例如每个机构每个产品在月末的汇总记录"></label>
          <label>定义来源<input v-model.trim="draft.source" required maxlength="160" placeholder="业务字典或制度条款名称"></label>
          <label>生效日<input v-model="draft.validFrom" required type="date"></label>
          <label>截止日（不含，可留空）<input v-model="draft.validTo" type="date"></label>
          <label>记录组织方式<select v-model="draft.tableType" @change="updateType"><option v-for="(label,key) in tableTypes" :key="key" :value="key">{{ label }}</option></select></label>
          <label>统计日期字段<select v-model="draft.businessDate" :required="snapshots"><option :value="null">待确认</option><option v-for="f in fields" :key="f.id" :value="f.id">{{ fieldLabel(source,f.id) }}</option></select></label>
          <label v-if="snapshots">快照周期<select v-model="draft.snapshotCycle"><option v-for="(label,key) in cycles" :key="key" :value="key">{{ label }}</option></select></label>
          <template v-if="draft.tableType==='history'">
            <label>有效期起始字段<select v-model="draft.windowStart" required><option :value="null">请选择</option><option v-for="f in fields" :key="f.id" :value="f.id">{{ fieldLabel(source,f.id) }}</option></select></label>
            <label>有效期结束字段<select v-model="draft.windowEnd" required><option :value="null">请选择</option><option v-for="f in fields" :key="f.id" :value="f.id">{{ fieldLabel(source,f.id) }}</option></select></label>
          </template>
          <label>物理分区<select v-model="draft.partitionState" @change="updatePartition"><option v-for="(label,key) in partitions" :key="key" :value="key">{{ label }}</option></select></label>
        </div>
        <InventoryForm :value="draft" :fields="fields" editable/>
        <h4>字段用途、角色与联合键</h4>
        <p>用途说明如何分析字段，角色区分同类字段的含义，例如报送机构和开户机构。先选择统计日期、勾选分区，再逐列确认存储格式。日期偏移只作用于分区。</p>
        <label>查找字段<input v-model.trim="fieldFilter" type="search" placeholder="字段名或中文名"></label>
        <p>业务键、去重字段和快照度量都需登记角色，跨表关联按角色复核。</p>
        <div class="scroll">
          <table><thead><tr><th>字段</th><th>用途与存储格式</th><th>业务角色</th><th>业务键</th><th>去重</th><th v-if="snapshots">度量</th><th v-if="ordered">分区</th></tr></thead>
            <tbody><tr v-for="f in matchingFields" :key="f.id">
              <td>{{ fieldLabel(source,f.id) }}</td>
              <td>
                <span v-if="isDateKey(f.id)">技术 · {{draft.businessDate===f.id?"统计日期":"分区"}}</span>
                <span v-else-if="draft.snapshotMeasures.includes(f.id)">指标（时点度量）</span>
                <select v-else v-model="draft.fieldKinds[f.id]" :aria-label="f.name+' 字段用途'">
                  <option :value="undefined">待归类</option><option v-for="[key,label] in categories" :key="key" :value="key">{{label}}</option>
                </select>
                <template v-if="isDateKey(f.id)">
                  <span v-if="f.type.trim().toUpperCase()==='DATE' && !draft.dateFormats[f.id]"> · DATE</span>
                  <select v-else v-model="draft.dateFormats[f.id]" :aria-label="f.name+' 存储格式'" required>
                    <option :value="undefined" disabled>登记格式</option>
                    <option v-for="fmt in availableFormats(f.id,f.type)" :key="fmt" :value="fmt">{{fmt==='manual'?'非日期分区':fmt}}</option>
                  </select>
                </template>
              </td>
              <td><input v-model.trim="draft.roles[f.id]" :aria-label="f.name+' 业务角色'" :placeholder="needsRole(f.id)?'必填':'选填'" maxlength="40" :required="needsRole(f.id)"></td>
              <td><input v-model="draft.keys" :aria-label="f.name+' 业务键'" type="checkbox" :value="f.id"></td>
              <td><input v-model="draft.distinctKeys" :aria-label="f.name+' 去重'" type="checkbox" :value="f.id"></td>
              <td v-if="snapshots"><input v-model="draft.snapshotMeasures" :aria-label="f.name+' 度量'" type="checkbox" :value="f.id"></td>
              <td v-if="ordered"><input v-model="draft.partitionKeys" :aria-label="f.name+' 分区'" type="checkbox" :value="f.id"></td>
            </tr></tbody>
          </table>
        </div>
        <label class="inline"><input v-model="draft.unique" type="checkbox">已根据业务定义确认联合键唯一</label>
        <template v-if="ordered">
          <label v-if="draft.partitionKeys.length && !draft.partitionKeys.includes(draft.businessDate||'')">分区日期相对统计日偏移天数（次日填 1，前日填 -1）
            <input v-model.number="draft.partitionDayOffset" type="number" min="-31" max="31" step="1" required>
          </label>
          <label class="inline"><input v-model="draft.requiredPartition" type="checkbox">查询时必须指定分区</label>
          <div v-for="(id,i) in draft.partitionKeys" :key="id" class="line">
            <span>{{ i+1 }}. {{ fieldLabel(source,id) }}</span>
            <div class="actions"><button type="button" :disabled="i===0" @click="move(i,-1)">上移</button>
            <button type="button" :disabled="i===draft.partitionKeys.length-1" @click="move(i,1)">下移</button></div>
          </div>
        </template>
        <div class="actions footer"><button type="button" @click="reset">取消</button><button class="primary">提交粒度复核</button></div>
      </form>

      <template v-if="tab==='join'">
        <p class="statement">加工血缘只说明来源。关联须有独立依据，同日对齐且覆盖右表的完整唯一键。仅保留和汇总左侧，空值不匹配。</p>
        <template v-if="!join">
          <section v-for="r in approved" :key="r.id" class="box">
            <div class="line"><h3>{{ source.bizName }} <ArrowRight :size="14"/> {{ r.target.bizName }}</h3><small>已批准 v{{ r.version }} · {{ cardinalities[r.cardinality] }}</small></div>
            <p>{{ r.source }} · {{ term(r) }}</p>
            <details><summary>查看 {{ r.pairs.length }} 组字段与业务角色</summary>
              <div v-for="p in r.pairs" :key="p.left">{{ p.role }} · {{ fieldLabel(source,p.left) }} → {{ fieldLabel(r.target,p.right) }}</div>
            </details>
          </section>
          <p v-if="!current||current.status!=='approved'">请先完成本表的粒度登记与复核。</p>
          <template v-else>
            <h3>候选依据 · {{ state.candidates.length }}</h3>
            <p>候选不会自动生效。提名后还需另一位管理员复核。</p>
            <div v-for="r in state.candidates" :key="r.targetId" class="line candidate">
              <div><strong>{{ r.target.bizName }}</strong><p>{{ r.source }} · {{ r.pairs.length }} 组候选键</p></div>
              <button :disabled="isPending(r.targetId)" @click="nominate(r)">{{ isPending(r.targetId)?'待复核':'提名关联' }}</button>
            </div>
            <label v-if="alternatives.length" class="manual">手动选择已核准的目标表
              <select value="" @change="manual(($event.target as HTMLSelectElement).value)">
                <option value="">选择同部门数据集</option>
                <option v-for="a in alternatives" :key="a.datasetId" :value="a.datasetId" :disabled="isPending(a.datasetId)">{{ a.bizName }} · {{ a.tableName }}</option>
              </select>
            </label>
          </template>
        </template>
        <form v-else-if="target&&right&&current" class="box" @submit.prevent="submitJoin">
          <h3>{{ source.bizName }} → {{ target.bizName }}</h3>
          <p>{{ current.grain }} → {{ right.grain }}</p>
          <label v-if="manualMode" class="inline"><input type="checkbox" v-model="asTemplate">仅登记参考模板，批准后用于提名</label>
          <p v-if="asTemplate">模板只保存字段关系。不得提交 SQL 原文、样本或业务值。</p>
          <div class="grid">
            <label>提名依据<input v-model.trim="join.source" required maxlength="160" :readonly="!!join.templateId||!!join.clauseId" placeholder="仅填写来源名称，禁止粘贴 SQL"></label>
            <label>关联基数<select v-model="join.cardinality"><option v-for="(label,key) in cardinalities" :key="key" :value="key">{{ label }}</option></select></label>
            <label>生效日<input v-model="join.validFrom" required type="date"></label>
            <label>截止日（不含，可留空）<input v-model="join.validTo" type="date"></label>
          </div>
          <h4>字段匹配</h4>
          <p>右侧唯一键 · {{ contractFields(target,right.keys) }}</p>
          <p v-if="fixed">字段映射来自已审批模板。需要调整时，请单独手动提名。</p>
          <div v-for="(pair,i) in join.pairs" :key="i" class="pair">
            <label>左表字段<select v-model="pair.left" required :disabled="fixed"><option value="">请选择</option>
              <option v-for="f in fields" :key="f.id" :value="f.id" :disabled="!current.roles[f.id]">{{ current.roles[f.id]||'角色未登记' }} · {{ f.name }}</option>
            </select></label>
            <label>右表字段<select v-model="pair.right" required :disabled="fixed"><option value="">请选择</option>
              <option v-for="f in target.fields" :key="f.id" :value="f.id" :disabled="!right.roles[f.id]">{{ right.roles[f.id]||'角色未登记' }} · {{ f.name }}</option>
            </select></label>
            <label>共同角色<input v-model.trim="pair.role" required maxlength="40" :readonly="fixed"></label>
            <button v-if="!fixed" type="button" @click="join.pairs.splice(i,1)">移除</button>
          </div>
          <button v-if="!fixed" type="button" :disabled="join.pairs.length>=32" @click="join.pairs.push({left:'',right:'',role:''})">添加字段对</button>
          <div class="actions footer"><button type="button" @click="reset">取消</button><button class="primary">{{ asTemplate?'提交模板复核':'提交关联复核' }}</button></div>
        </form>
      </template>

      <template v-if="tab==='review'">
        <div class="line">
          <p>共 {{ history.length }} 个版本，{{ permitted.length }} 项可由你复核。仅同类申请可批量处理。</p>
          <div class="actions" v-if="permitted.length">
            <button :disabled="!selected.length" @click="decide(selected,'reject')">批量驳回</button>
            <button class="primary" :disabled="!selected.length" @click="decide(selected,'approve')">批准所选（{{ selected.length }}）</button>
          </div>
        </div>
        <p v-if="!history.length" class="statement">暂无版本记录。请先登记业务粒度，提交后可在这里核对版本。</p>
        <section v-for="r in history" :key="r.id" class="box" :class="{awaiting:r.status==='pending'}">
          <div class="line">
            <h3><input v-if="r.status==='pending'&&r.authorId!==state.actorId" v-model="selected" :disabled="(!!batchKind&&batchKind!==r.kind)||(selected.length>=20&&!selected.includes(r.id))" :aria-label="'选择版本 '+r.version" :value="r.id" type="checkbox">
              {{ r.kind==='dataset'?'业务粒度':(r.kind==='template'?'参考模板':'关联规则')+' → '+targetLabel(r.targetId) }} · v{{ r.version }}
            </h3>
            <small :class="r.status">{{ stateNames[r.status] }}</small>
          </div>
          <p>{{ r.source }} · {{ term(r) }}</p>
          <template v-if="r.kind==='dataset'">
            <InventoryForm :value="r" :fields="fields"/>
            <p>{{ r.grain }} · {{ tableTypes[r.tableType] }} · 业务日期 {{ fieldLabel(source,r.businessDate) }} · 周期{{ cycles[r.snapshotCycle] }}</p>
            <p>业务键 {{ contractFields(source,r.keys) }} · {{ r.unique?'已声明唯一':'未声明唯一' }}</p>
            <p>分区 {{ partitions[r.partitionState] }} {{ r.partitionKeys.length?contractFields(source,r.partitionKeys):'' }} {{ r.requiredPartition?'必填':'' }}</p>
            <p v-if="r.tableType==='history'">有效期 {{ fieldLabel(source,r.windowStart) }} 至 {{ fieldLabel(source,r.windowEnd) }}</p>
            <p>度量 {{ contractFields(source,r.snapshotMeasures) }} · 去重 {{ contractFields(source,r.distinctKeys) }}</p>
            <p v-if="r.partitionDayOffset">分区日期相对统计日偏移 {{r.partitionDayOffset}} 天</p>
            <details><summary>核对字段用途、格式与角色</summary><div v-for="f in fields" :key="f.id">{{fieldLabel(source,f.id)}} · {{usageText(r,f.id)}} · {{r.roles[f.id]||'未登记角色'}}</div></details>
          </template>
          <template v-else>
            <p>{{ cardinalities[r.cardinality] }} · 同日对齐 · 保留并汇总左侧 · 空值不匹配</p>
            <p v-if="r.kind==='template'">模板仅供提名，不会直接用于生成草稿。</p>
            <details :open="r.status==='pending'"><summary>核对 {{ r.pairs.length }} 对字段</summary>
              <div v-for="pair in r.pairs" :key="pair.left">{{ pair.role }} · {{ fieldLabel(source,pair.left) }} → {{ fieldLabel(r.target,pair.right) }}</div>
            </details>
          </template>
          <div class="line footer">
            <span>{{ actor(r.authorId) }} 提交 · {{ r.reviewerId?actor(r.reviewerId)+' 复核':'等待独立复核' }} {{ r.withdrawnBy?' · '+actor(r.withdrawnBy)+' 撤回':'' }}</span>
            <template v-if="(r.storedStatus||r.status)==='pending'">
              <span v-if="r.authorId===state.actorId">本人提交，需他人复核</span>
              <div v-else class="actions"><button @click="decide([r.id],'reject')">驳回</button>
                <button v-if="r.status==='pending'" class="primary" @click="decide([r.id],'approve')">批准发布</button></div>
            </template>
            <button v-else-if="(r.storedStatus||r.status)==='approved'" @click="decide([r.id],'revoke')">撤回</button>
          </div>
        </section>
      </template>
    </template>
    <p v-if="error" role="alert">{{ error }}</p>
  </fieldset>
</template>

<style scoped>
.contracts{border:0;padding:0;margin:0;min-width:0;color:#283e58;font-size:14px;line-height:1.65;overflow-wrap:anywhere}
h3,h4,p{margin:0}h3,h4{font-size:16px;color:#153654}h4{margin-top:16px}
p{color:#587088;margin:7px 0}.line,.actions,.toolbar,.switch,h3,.inline,button{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.line{justify-content:space-between}.toolbar{align-items:end;gap:12px}.grow{flex:1;min-width:min(230px,100%)}
.grow>span,label:not(.inline){display:block;font-weight:500;color:#48627e}
label:not(.inline),.grid>*{min-width:0}.inline{margin-top:10px}
button,select,input:not([type=checkbox]){box-sizing:border-box;background:#fff;border:1px solid #cdd8e6;min-height:36px;border-radius:8px;color:inherit;font:inherit;padding:4px 10px}
select,input:not([type=checkbox]){display:block;margin-top:4px;width:100%}.grow>span{margin-bottom:4px}
input[type=checkbox]{accent-color:#1766cc;margin:0;width:15px;height:15px}
button{cursor:pointer;line-height:1.4;justify-content:center}button:hover:enabled,summary{color:#135bb9;cursor:pointer}
button:disabled,select:disabled{opacity:.6;cursor:default}
button.primary,button.primary:hover:enabled{background:var(--dc-primary);border-color:var(--dc-primary);color:white}
button.primary:hover:enabled{background:#134d9c}.switch{margin:16px 0;gap:4px;padding:4px;background:#f1f5fa;border-radius:9px}
.switch button{border-color:transparent;background:transparent;color:#506780;flex:1}
.switch button[aria-pressed=true]{background:#fff;color:#145eb6;box-shadow:0 1px 3px #102f5218;font-weight:600}
.box{border:1px solid #dfe7f0;border-radius:12px;padding:18px 20px;margin:14px 0 0}
.awaiting{border-color:#e8d3af;background:#fffdf7}
.switch{margin:20px 0 16px;padding:5px}
.switch button{min-height:38px;gap:8px}
.switch button:hover:enabled{background:#fff}
.box .statement{margin-top:14px}
details{margin-top:12px}
summary{font-weight:600}
details[open]>div:not(.scroll){background:#f6f9fd;padding:7px 12px;border-radius:6px}
.toolbar label{min-width:min(190px,100%)}
.scroll{border:1px solid var(--dc-border);border-radius:9px}
.scroll table{font-size:13px}
.candidate strong{font-size:15px}
.inline{cursor:pointer}
.statement{background:#edf5ff;border-radius:7px;padding:10px 12px;color:#245686}
dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:10px 24px}dd{margin:0}dt,.footer{color:#5f7289}
small{font-size:12px;line-height:1.4;background:#edf3fb;color:#315d92;border-radius:5px;padding:3px 6px;font-weight:500}
small.approved{background:#e2f5ee;color:#10634a}small.pending,small.stale{background:#fff1d9;color:#8b5308}
.grid,.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;align-items:end;margin:12px 0}
.pair{grid-template-columns:1fr 1fr minmax(110px,.7fr) auto}.candidate{border-top:1px solid #e5ebf2;padding:12px 0}
.candidate p{margin:0}.manual{margin:14px 0}.footer{margin-top:14px;padding-top:12px;border-top:1px solid #e7edf4}.actions.footer{justify-content:flex-end}
.scroll{max-height:375px;overflow:auto}table{border-collapse:separate;border-spacing:0;text-align:left;width:100%}
th,td{padding:8px;border-bottom:1px solid #e3ebf4;min-width:44px}
th{position:sticky;top:0;background:#f4f7fb;z-index:1}td:first-child,td:nth-child(2){min-width:130px}
td input:not([type=checkbox]){margin:0}details>div{margin-top:6px}
p[role=alert]{padding:9px;border-radius:6px;color:#a82424;background:#fff1ef}
@media(max-width:880px){.grid,.pair{grid-template-columns:1fr}.switch button{flex:auto}.toolbar{align-items:stretch}.toolbar label{flex:1}.box{padding:12px}}
@media(max-width:620px){.toolbar,.switch{display:grid;grid-template-columns:minmax(0,1fr)}.switch button{justify-content:flex-start}.toolbar button{justify-self:start}dl{grid-template-columns:1fr;gap:4px}dd{margin-bottom:8px}}
</style>
