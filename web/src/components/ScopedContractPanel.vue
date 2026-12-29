<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { isAxiosError } from 'axios'
import { ArrowRight, CalendarDays, CheckCircle2, FileCheck2, History, LockKeyhole, Search, ShieldCheck, Waypoints } from 'lucide-vue-next'
import type { Reference } from '@/api/extractionSpec'
import { type Profile, type ProfileKey } from '@/api/guidance'
import { cardinalities, contractFields, cycles, fieldLabel, partitions, tableTypes, term, type AssetOption, type ContractAsset } from '@/api/metadataContracts'
import { deliverable, modes, planApi, sameBinding, type ContractExplorer, type Plan, type PlanInput, type SavedPlan } from '@/api/contractPlans'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'

const props=defineProps<{initialPeriod:string;initialProfile:ProfileKey;initialAsset?:string;profiles:Profile[];allowDrafts:boolean;allowCompose?:boolean}>()
const emit=defineEmits<{collect:[entry:Reference];period:[day:string]}>()
const day=ref(props.initialPeriod), profile=ref(props.initialProfile), mode=ref<PlanInput['mode']>('fields')
const search=ref(''), queried=ref(''), assets=ref<AssetOption[]>([]), next=ref<number|null>(null)
const details=ref<ContractExplorer>(), relationId=ref(''), selected=ref('')
const source=computed(()=>details.value?.asset), grain=computed(()=>details.value?.contract)
const relation=computed(()=>details.value?.relations.find(r=>r.id===relationId.value))
const availableMetricFields=computed(()=>mode.value==='distinct'?grain.value?.distinctKeys:grain.value?.snapshotMeasures)
const left=ref<string[]>([]),right=ref<string[]>([]),measure=ref(''),agreed=ref(false)
const fieldFilters=ref(['',''])
function matches(asset:ContractAsset,index:number){
  const q=fieldFilters.value[index].trim().toLowerCase()
  return q?asset.fields.filter(f=>[f.name,f.label].join(' ').toLowerCase().includes(q)):asset.fields
}
const busy=ref(''),message=ref(''),error=ref(''),history=ref<SavedPlan[]>([])
const plan=ref<Plan>(),repaired=ref(false),historyError=ref(false)
let generation=0
let timer:ReturnType<typeof setTimeout>|undefined
const maxOutputFields=32
const canSubmit=computed(()=>!!(props.allowDrafts && grain.value && relation.value && agreed.value && day.value && !busy.value &&
  (mode.value==='fields'?left.value.length && right.value.length && left.value.length<=maxOutputFields && right.value.length<=maxOutputFields:availableMetricFields.value?.includes(measure.value))))
const safeSql=computed(()=>props.allowDrafts && deliverable(plan.value))
const combined=computed(()=>selected.value && source.value && !assets.value.some(a=>a.datasetId===selected.value)
  ? [source.value,...assets.value] : assets.value)
const pretty=(a:AssetOption)=>a.bizName+' · '+a.tableName
const profilesByKey=computed(()=>new Map(props.profiles.map(p=>[p.key,p.label])))
const listed=(asset:ContractAsset,ids:string[])=>asset.fields.filter(f=>ids.includes(f.id))
const encodeFields=(asset:ContractAsset)=>asset.fields.map(f=>f.id)
const brief=(r:SavedPlan)=>r.period+' · '+modes[r.mode]+' · '+(profilesByKey.value.get(r.profile)||'已存方案')
function clearPlan(){
  clearTimeout(timer)
  message.value=''
  plan.value=undefined
}
function clearChoice() {
  fieldFilters.value=['','']
  left.value=[]
  right.value=[]
  measure.value=''
  agreed.value=false
  clearPlan()
}
function clearAll() {
  clearChoice()
  details.value=undefined
  selected.value=relationId.value=''
  assets.value=[]
  history.value=[]
  next.value=null
}
function changeMode(){
  clearChoice()
}
function alertFailure(e:unknown){
  const status=isAxiosError(e)?e.response?.status:0
  if(status===401||status===403||status===404||status===409||status===410) {
    clearAll()
    error.value='授权、资料版本或有效期已变化。请重新加载并确认。'
  }else if(status===422) {
    error.value='请核对统计日、字段及关联约束。仅支持已审核的元数据。'
  }else error.value='本次核验未完成，请稍后重新加载。'
}
async function run(label:string,fn:(stamp:number)=>Promise<void>) {
  const stamp=++generation
  busy.value=label
  error.value=''
  clearPlan()
  try {await fn(stamp)}
  catch(e){if(stamp===generation)alertFailure(e)}
  finally{if(stamp===generation)busy.value=''}
}
async function listHistory(stamp:number){
  try{
    const rows=await planApi.recent()
    if(stamp===generation){history.value=rows;historyError.value=false}
  }catch{
    if(stamp===generation){history.value=[];historyError.value=true}
  }
}
function changePath(){
  clearChoice()
}
function show(detailsForDay:ContractExplorer){
  details.value=detailsForDay
  selected.value=detailsForDay.asset.datasetId
  relationId.value=detailsForDay.relations.length===1?detailsForDay.relations[0].id:''
  clearChoice()
}
function load(id='',q=''){
  if(!day.value){++generation;clearAll();busy.value='';return}
  if(containsSensitiveInput(q)){error.value=metadataWarning;return}
  clearAll()
  return run('正在核对资产授权和适用期…',async stamp=>{
    const page=await planApi.catalog(day.value,q)
    if(stamp!==generation)return
    queried.value=q
    assets.value=page.data
    next.value=page.nextOffset
    const pick=id||page.data.find(a=>a.hasRelations)?.datasetId||page.data[0]?.datasetId
    if(pick){
      const item=await planApi.explore(pick,day.value)
      if(stamp!==generation)return
      show(item)
    }
    if(props.allowDrafts)await listHistory(stamp)
  })
}
function more(){
  const cursor=next.value
  if(cursor===null)return
  return run('正在读取更多授权表…',async stamp=>{
    const page=await planApi.catalog(day.value,queried.value,cursor)
    if(stamp===generation){assets.value.push(...page.data);next.value=page.nextOffset}
  })
}
function selectAsset(id:string){
  clearChoice()
  details.value=undefined
  selected.value=id
  relationId.value=''
  return run('正在重新核对该表的一层关系…',async stamp=>{
    const item=await planApi.explore(id,day.value)
    if(stamp===generation)show(item)
  })
}
function onDay(){
  if(day.value)emit('period',day.value)
  void load(selected.value,queried.value)
}
function previousEnd(months:1|3){
  const p=new Date(day.value+'T00:00:00Z')
  if(!Number.isFinite(p.getTime()))return
  day.value=new Date(Date.UTC(p.getUTCFullYear(),Math.floor(p.getUTCMonth()/months)*months,0)).toISOString().slice(0,10)
  onDay()
}
function useKeys(){
  if(!relation.value)return
  agreed.value=false
  fieldFilters.value=['','']
  left.value=relation.value.pairs.map(p=>p.left)
  right.value=relation.value.pairs.map(p=>p.right)
  clearPlan()
}
function request():PlanInput {
  return {datasetId:selected.value,contractId:grain.value!.id,relationId:relationId.value,
    period:day.value,profile:profile.value,mode:mode.value,
    fieldIds:mode.value==='fields'?[...left.value]:[],targetFieldIds:mode.value==='fields'?[...right.value]:[],
    ...(mode.value==='fields'?{}:{metricFieldId:measure.value})}
}
function accept(row:Plan,input:PlanInput) {
  if(!sameBinding(input,row.request)||row.period!==input.period||row.profile!==input.profile||row.sqlExecuted!==false||
     !Number.isFinite(Date.parse(row.expiresAt))||Date.parse(row.expiresAt)<=Date.now()) {
    clearAll()
    error.value='绑定或回执已失效，请重新核对。'
    return false
  }
  plan.value=row
  timer=setTimeout(()=>{clearPlan();agreed.value=false;error.value='本次核验已到期，请重新确认。'},
    Math.min(2_147_483_000,Date.parse(row.expiresAt)-Date.now()))
  return true
}
function compile(){
  if(!canSubmit.value)return
  const input=request()
  return run('正在检查关联键、时间与草案引用…',async stamp=>{
    const row=await planApi.create(input)
    if(stamp!==generation||!accept(row,input))return
    repaired.value=false
    await listHistory(stamp)
  })
}
function restore(id:string){
  clearAll()
  return run('正在重新核对检查点、授权与依据…',async stamp=>{
    const row=await planApi.restore(id)
    if(stamp!==generation)return
    const req=row.request
    const [view,page]=await Promise.all([planApi.explore(req.datasetId,req.period),planApi.catalog(req.period)])
    if(stamp!==generation)return
    const edge=view.relations.find(r=>r.id===req.relationId)
    if(!edge||view.contract?.id!==req.contractId||view.asset.datasetId!==req.datasetId||
        !props.profiles.some(p=>p.key===req.profile)||row.id!==id||
        !req.fieldIds.every(f=>encodeFields(view.asset).includes(f))||
        !req.targetFieldIds.every(f=>encodeFields(edge.target).includes(f))||
        (req.metricFieldId&&!encodeFields(view.asset).includes(req.metricFieldId))){
      error.value='当前资料已变化，请重新确认。'
      return
    }
    assets.value=page.data
    next.value=page.nextOffset
    search.value=queried.value=''
    show(view)
    day.value=req.period
    emit('period',req.period)
    profile.value=req.profile
    relationId.value=req.relationId
    mode.value=req.mode
    left.value=[...req.fieldIds]
    right.value=[...req.targetFieldIds]
    measure.value=req.metricFieldId||''
    agreed.value=true
    repaired.value=!!row.normalized
    if(!accept(row,request()))return
    message.value='已按当前权限重新核验此检查点。'
    await listHistory(stamp)
  })
}
function collect(){
  const row=plan.value
  if(!row || busy.value || !props.allowDrafts || !deliverable(row) || !sameBinding(row.request,request()))return
  emit('collect',{kind:'plan',id:row.id,period:row.period,input:row.request,receipt:row.receipt!})
}
function checkAgain(action:'copy'|'repair'){
  const prior=plan.value
  if(!prior||!deliverable(prior)||!props.allowDrafts||busy.value||(action==='repair'&&repaired.value))return
  const input=request()
  return run('正在复核授权、版本与最终草案…',async stamp=>{
    const current=await planApi[action](prior.id,prior.receipt!)
    if(stamp!==generation)return
    if(current.id!==prior.id||!deliverable(current)||!sameBinding(current.request,input)||
      (action==='copy' && (current.sql!==prior.sql||current.receipt!==prior.receipt))) {
      agreed.value=false
      error.value='检查结果已变化，请重新确认后生成。'
      return
    }
    if(!accept(current,input))return
    if(action==='repair'){
      repaired.value=true
      message.value='已规范化标识符，并重新通过本轮校验。'
    }else{
      try{
        await navigator.clipboard.writeText(current.sql!)
        if(stamp===generation)message.value='已复制核验后的草案。未执行 SQL。'
      }catch{if(stamp===generation)error.value='未能复制，请检查浏览器剪贴板权限。'}
    }
  })
}
async function recheck(){
  const id=plan.value?.id
  if(id && props.allowDrafts)return restore(id)
  // Only retain selections that the newly authorized, unchanged contracts still expose.
  const prior=props.allowDrafts && grain.value && relation.value ? request() : undefined
  const targetContractId=relation.value?.targetContract?.id
  const pending=load(selected.value,queried.value)
  const stamp=generation
  await pending
  if(stamp!==generation || !prior || !props.allowDrafts || !source.value || !grain.value ||
      prior.datasetId!==selected.value || prior.contractId!==grain.value.id || prior.period!==day.value)return
  const edge=details.value?.relations.find(r=>r.id===prior.relationId)
  if(!edge || targetContractId!==edge.targetContract?.id ||
      !prior.fieldIds.every(f=>encodeFields(source.value!).includes(f)) ||
      !prior.targetFieldIds.every(f=>encodeFields(edge.target).includes(f)))return
  relationId.value=edge.id
  left.value=prior.fieldIds
  right.value=prior.targetFieldIds
  if(prior.metricFieldId && availableMetricFields.value?.includes(prior.metricFieldId))measure.value=prior.metricFieldId
  agreed.value=false
}
usePageRecheck(recheck)
watch(()=>props.allowDrafts,()=>{void load(selected.value,queried.value)})
onMounted(()=>{void load(props.initialAsset)})
onBeforeUnmount(()=>{++generation;clearTimeout(timer)})
</script>
<template>
  <section class="inspect" aria-label="关联核对">
    <header class="toolbar dc-card">
      <div><h2><Waypoints :size="20"/>关联核对</h2><p>先核对来源与规则，再选择字段。草案仅供静态复核。</p></div>
      <label><CalendarDays :size="15"/>统计日期<input type="date" v-model="day" :disabled="!!busy" @change="onDay" /></label>
      <button :disabled="!!busy || !day" @click="previousEnd(1)">上月末</button>
      <button :disabled="!!busy || !day" @click="previousEnd(3)">上季末</button>
      <button :disabled="!!busy || !day" @click="recheck">重新加载</button>
    </header>
    <p v-if="busy" role="status" class="hint">{{busy}}</p>
    <p v-if="error" role="alert" class="notice">{{ error }}</p>
    <div class="columns">
      <aside class="dc-card">
        <h3>来源表 <span class="dc-chip">已载入 {{combined.length}}</span></h3>
        <form @submit.prevent="load('',search)">
          <input aria-label="检索授权来源表" type="search" maxlength="128" v-model.trim="search" :disabled="!!busy" placeholder="表名或业务名称"/>
          <button aria-label="检索来源表" :disabled="!!busy||!day"><Search :size="16"/></button>
        </form>
        <div class="catalog" aria-label="授权来源表">
          <button type="button" class="option" v-for="a in combined" :key="a.datasetId" :aria-pressed="a.datasetId===selected"
            @click="selectAsset(a.datasetId)" :disabled="!!busy">
            <span>{{a.bizName}}</span><code>{{a.tableName}}</code>
            <small v-if="a.hasRelations">有已批关联</small>
          </button>
          <button v-if="next!==null" :disabled="!!busy" @click="more">加载更多</button>
          <p v-if="!combined.length && !busy">当前无匹配的授权表。</p>
        </div>
        <template v-if="allowDrafts">
          <h3 class="saved"><History :size="17"/>最近检查点</h3>
          <button class="option" v-for="row in history" :key="row.id" @click="restore(row.id)" :disabled="!!busy"
            :aria-pressed="row.id===plan?.id">{{brief(row)}}<small>{{new Date(row.createdAt).toLocaleString('zh-CN')}}</small></button>
          <p v-if="!busy&&!history.length">{{historyError?'检查点暂不可用，请重新加载。':'还没有可恢复的检查点。'}}</p>
        </template>
      </aside>
      <div class="focus" v-if="source && details">
        <article class="dc-card">
          <h2><span class="step">1</span>{{source.bizName}} <code>{{source.tableName}}</code></h2>
          <template v-if="grain">
            <div class="tags"><span>口径 v{{grain.version}}</span><span>{{tableTypes[grain.tableType]}}</span><span>{{term(grain)}}</span></div>
            <dl>
              <dt>每行代表</dt><dd>{{grain.grain}}</dd>
              <dt>业务日期</dt><dd>{{fieldLabel(source,grain.businessDate)}} · 快照周期 {{ cycles[grain.snapshotCycle] }}</dd>
              <dt>物理分区</dt><dd>{{partitions[grain.partitionState]}}<template v-if="grain.partitionState==='ordered'"> · {{ contractFields(source,grain.partitionKeys) }} · {{grain.requiredPartition?'必填':'未要求必填'}}</template></dd>
              <dt>业务联合键</dt><dd>{{contractFields(source,grain.keys)}} · {{grain.unique?'已声明唯一':'唯一性待核'}}</dd>
              <dt>登记依据</dt><dd>{{grain.source}}</dd>
            </dl>
          </template>
          <p v-else class="notice">当前统计日缺少可用的粒度与时间定义，暂停生成草案。</p>
          <details>
            <summary>字段结构与业务角色</summary>
            <div class="scroll"><table><thead><tr><th>字段</th><th>类型</th><th>业务角色</th></tr></thead>
              <tbody><tr v-for="f in source.fields" :key="f.id"><td>{{fieldLabel(source,f.id)}}</td><td>{{f.type}}</td><td>{{grain?.roles[f.id]||'未登记'}}</td></tr></tbody>
            </table></div>
          </details>
          <details><summary>加工血缘 · 展开一层</summary>
            <p>点击相邻表重新核验可见范围。加工关系本身不能用作关联依据。</p>
            <button v-for="a in details.lineage" :key="a.direction+a.datasetId" class="neighbor" :disabled="!!busy" @click="selectAsset(a.datasetId)">
              {{a.direction==='upstream'?'上游':'下游'}} · {{pretty(a)}}<ArrowRight :size="14"/>
            </button>
            <p v-if="!details.lineage.length">暂无可展示的加工关系。</p>
          </details>
        </article>
        <article class="dc-card" v-if="grain">
          <h3><span class="step">2</span>已批准的关联规则</h3>
          <p v-if="!details.relations.length" class="notice">当前未找到适用的授权关联。不会根据表名、同名字段或加工血缘推定关联。</p>
          <template v-else>
            <label>目标表
              <select v-model="relationId" :disabled="!!busy" @change="changePath">
                <option disabled value="">请选择一条已审核的关联</option>
                <option v-for="r in details.relations" :key="r.id" :value="r.id">{{pretty(r.target)}} · v{{r.version}}</option>
              </select>
            </label>
            <template v-if="relation">
              <div class="path"><strong>{{source.tableName}}</strong><ArrowRight :size="17"/><strong>{{relation.target.tableName}}</strong></div>
              <p>{{cardinalities[relation.cardinality]}} · 保留左表 · 同日对齐 · 空值不匹配 · 仅汇总左侧</p>
              <p>右侧粒度 · {{relation.targetContract?.grain || '待确认'}}　依据 · {{relation.source}}</p>
              <details><summary>核对 {{relation.pairs.length}} 组关联键 · {{term(relation)}}</summary>
                <div class="scroll"><table><thead><tr><th>左侧字段</th><th>业务角色</th><th>右侧字段</th></tr></thead>
                  <tbody><tr v-for="(p,i) in relation.pairs" :key="i"><td>{{fieldLabel(source,p.left)}}</td><td>{{p.role}}</td><td>{{fieldLabel(relation.target,p.right)}}</td></tr></tbody>
                </table></div>
              </details>
              <p class="note"><ShieldCheck :size="16"/>唯一性来自登记声明。未读取业务数据，也未验证真实重复率或匹配率。</p>
            </template>
          </template>
        </article>
        <article class="dc-card" v-if="relation && source && grain">
          <h3><span class="step">3</span>静态草案<FileCheck2 :size="18"/></h3>
          <p v-if="!allowDrafts" class="note"><LockKeyhole :size="16"/>可核对关系。生成和校验草案需额外授权。</p>
          <fieldset v-else :disabled="!!busy" @change="clearPlan">
            <div class="row">
              <label>编译方式<select v-model="mode" @change="changeMode"><option v-for="(label,key) in modes" :key="key" :value="key">{{label}}</option></select></label>
              <label>岗位视角<select v-model="profile" @change="agreed=false"><option v-for="p in profiles" :key="p.key" :value="p.key">{{p.label}}</option></select></label>
            </div>
            <template v-if="mode==='fields'">
              <div class="actions output-head">
                <button type="button" @click="useKeys">选用两侧关联键</button>
                <small>一键替换为 {{relation.pairs.length}} 组关联键，也可分别勾选输出字段。</small>
              </div>
              <div class="row">
                <section v-for="(side,i) in [source,relation.target]" :key="side.datasetId" class="field-list">
                  <h4>{{i===0?'左侧':'右侧'}}输出字段 <span>已选 {{i===0?left.length:right.length}} / {{maxOutputFields}}</span></h4>
                  <input type="search" v-model="fieldFilters[i]" :aria-label="i===0?'筛选左侧字段':'筛选右侧字段'"
                    placeholder="按字段名或中文名筛选" maxlength="128" @change.stop />
                  <div class="field-options">
                    <label v-for="f in matches(side,i)" :key="f.id">
                      <input v-if="i===0" type="checkbox" v-model="left" :value="f.id" @change="agreed=false"/>
                      <input v-else type="checkbox" v-model="right" :value="f.id" @change="agreed=false"/>
                      {{[f.label,f.name].filter(Boolean).join(' · ')}}
                    </label>
                    <p v-if="!matches(side,i).length">没有匹配字段，清除筛选可查看全部。</p>
                  </div>
                </section>
              </div>
              <p v-if="left.length>maxOutputFields||right.length>maxOutputFields" class="notice">每侧最多选择 {{maxOutputFields}} 个字段。</p>
            </template>
            <template v-else>
              <label>{{mode==='distinct'?'已审批去重键':'已审批快照度量'}}
                <select v-model="measure" @change="agreed=false">
                  <option disabled value="">请选择字段</option>
                  <option v-for="field in listed(source,availableMetricFields||[])" :key="field.id" :value="field.id">{{fieldLabel(source,field.id)}}</option>
                </select>
              </label>
              <p v-if="!availableMetricFields?.length" class="notice">此模式缺少已审批字段，请联系管理员核对粒度登记。</p>
              <p v-if="mode==='quarter_end'">请选择季度末统计日。期末余额不可跨月相加。</p>
            </template>
            <div class="confirmation">
              <div>
                <label class="agree"><input type="checkbox" v-model="agreed"/>已核对统计日、双方粒度、关联方向与全部键</label>
                <small v-if="mode==='fields' && (!left.length || !right.length)">请在左右两侧各选至少一个输出字段。</small>
                <small v-else-if="mode!=='fields' && !measure">请选择已审批的字段。</small>
                <small v-else>{{day}} · {{modes[mode]}} · {{relation.pairs.length}} 组关联键 · 不执行 SQL</small>
              </div>
              <button :disabled="!canSubmit" class="primary" @click="compile">生成并静态核验</button>
            </div>
          </fieldset>
          <div v-if="plan && allowDrafts" class="outcome" aria-live="polite">
            <h3><CheckCircle2 v-if="safeSql" :size="18"/>{{safeSql?'静态校验通过，未执行':'需补充或重新确认'}}</h3>
            <p>{{plan.summary}}</p>
            <div class="stage" v-for="(c,i) in plan.checks" :key="i" :class="c.status">
              <b>{{c.status==='passed'?'已通过':c.status==='blocked'?'已阻断':'待确认'}}</b>
              <span>{{c.label}} · {{c.detail}}</span>
            </div>
            <details v-if="plan.evidence.length"><summary>依据与版本</summary><p v-for="(e,i) in plan.evidence" :key="i">{{e}}</p></details>
            <template v-if="safeSql">
              <p v-if="allowCompose && mode==='fields'" class="hint">三表关联需先审核两条关联规则，再用同一统计日和岗位生成两份字段映射，分别加入需求单。涉及季度快照时请选择季末。</p>
              <pre><code>{{plan.sql}}</code></pre>
              <div class="actions">
                <button class="primary" :disabled="!!busy" @click="checkAgain('copy')">重新核验并复制</button>
                <button :disabled="!!busy" @click="collect">加入需求单</button>
                <button :disabled="!!busy||repaired" @click="checkAgain('repair')">规范化并重验</button>
                <small>每个检查点限一次规范化</small>
              </div>
            </template>
          </div>
          <p role="status" class="hint" v-if="message">{{message}}</p>
        </article>
      </div>
      <div v-else class="dc-card empty"><Waypoints :size="28"/>{{busy||'请选择当期可用的授权表'}}</div>
    </div>
  </section>
</template>
<style scoped>
.inspect{color:#223e66;font-size:14px;line-height:1.6;min-width:0}
.dc-card{padding:19px;min-width:0;overflow-wrap:anywhere}
h2,h3,h4,p{margin:0}
h2,h3,.toolbar,.actions,.path,.tags,.note,form,button,.agree,.field-list label,.neighbor{display:flex;align-items:center;gap:8px}
h2,h3,.toolbar,.path,.tags,.actions{flex-wrap:wrap}
h2{font-size:18px}h3{font-size:16px;margin-bottom:10px}h4{margin-bottom:6px}
p,small{color:#526c8b}p{margin:7px 0}small{font-size:12px}
code{font-size:13px;font-weight:500}
button,input:not([type=checkbox]),select{background:#fff;min-width:0;color:inherit;font:inherit;padding:7px 10px;border:1px solid #cad9ee;border-radius:8px;max-width:100%}
button{cursor:pointer;font-weight:600;color:#2459a0;justify-content:center}
button:hover:not(:disabled),button[aria-pressed=true]{border-color:#7fa9ea;background:#edf5ff;color:#1756b8}
button.primary{background:#2363cf;color:#fff;border-color:#2363cf}
button.primary:hover:not(:disabled){background:#184eaf;color:white}
:disabled{opacity:.55;cursor:not-allowed}
input[type=checkbox]{accent-color:#2563cb;flex:none}
select{display:block;width:100%;margin:5px 0}
label{font-weight:600}
.toolbar{gap:12px;align-items:center;padding:14px 19px}
.toolbar>div{margin-right:auto}.toolbar p{margin:3px 0}
.toolbar label{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
.columns{display:grid;grid-template-columns:clamp(236px,25vw,325px) minmax(0,1fr);align-items:start;gap:16px;margin-top:15px}
form input{width:100%}
.catalog,.field-list,.scroll,pre{overflow:auto}
.catalog{max-height:390px;margin-top:12px}
.option{display:grid;justify-content:stretch;width:100%;text-align:left;gap:1px;overflow-wrap:anywhere;border-color:transparent;padding:10px;margin-bottom:4px}
.option small{font-weight:500;color:#2660aa}
.saved{margin-top:15px;border-top:1px solid #dfebf9;padding-top:15px}
.focus{display:grid;grid-template-columns:minmax(0,1fr);min-width:0;gap:16px}
.step{display:grid;place-items:center;background:var(--dc-primary-soft);color:var(--dc-primary);border-radius:8px;width:27px;height:27px;font-size:14px}
.output-head{margin:0 0 12px}
.confirmation{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:14px 16px;background:#f4f8fe;border-radius:10px}
.confirmation small{margin-left:23px}
.option[aria-pressed=true]{box-shadow:inset 3px 0 var(--dc-primary)}
@media(min-width:1480px){
  .focus:has(article:nth-child(2)){grid-template-columns:repeat(2,minmax(0,1fr))}
  .focus article:nth-child(3){grid-column:1/-1}
  .columns{grid-template-columns:clamp(260px,18vw,320px) minmax(0,1fr)}
}
@media(min-width:901px){
  aside{position:sticky;top:calc(var(--dc-topbar) + 14px);max-height:calc(100dvh - var(--dc-topbar) - 28px);overflow:auto}
}
.tags,.path{margin:11px 0}
.tags span{font-size:12px;color:#275b9f;background:#edf4ff;padding:3px 9px;border-radius:10px}
dl,.stage{display:grid;grid-template-columns:88px minmax(0,1fr);gap:6px 12px}
dt{color:#617690}dd{margin:0}
details{border-top:1px solid #e1ecf7;padding:9px 0}
summary{color:#1c56a7;font-weight:600;cursor:pointer}
.neighbor{margin-top:6px;text-align:left}
.path,.hint,.notice,.note{border-radius:8px;padding:10px;background:#edf5ff;color:#29558f}
.notice{background:#fff6e9;color:#875115}
.note{font-size:13px;background:#f3f7fb;color:#46688f}
.note svg{flex:none}
table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}
th,td{padding:8px;vertical-align:top;border-bottom:1px solid #e1ebf6}
fieldset{padding:0;margin:0;border:0;min-width:0}
.row{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-bottom:12px}
.field-list{min-width:0;padding:12px;border:1px solid #d3e0f3;border-radius:10px}
.field-list h4{display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap}
.field-list h4 span{color:var(--dc-primary);font-weight:600;font-size:12px}
.field-list input[type=search]{width:100%;font-size:13px;padding:6px 10px;margin-bottom:6px}
.field-options{overflow:auto;max-height:166px}
.field-options label:has(:checked){background:#edf4ff;color:#194da1}
.field-options label:hover{background:#f3f7ff}
.field-list label{font-size:13px;padding:5px;cursor:pointer;border-radius:5px;font-weight:400}
.agree{margin:0;cursor:pointer}
.outcome{border-top:1px solid #dce7f6;margin-top:16px;padding-top:14px}
.stage{grid-template-columns:58px minmax(0,1fr);font-size:13px;margin:6px 0}
.stage b{color:#8d5813}.passed b{color:#12745c}.blocked b{color:#b7452a}
pre{padding:16px;background:#162c4c;color:#f2f7ff;border-radius:10px;white-space:pre-wrap;word-break:break-word}
.empty{text-align:center;padding:50px;display:grid;justify-items:center;gap:10px}
@media(max-width:900px){.columns{grid-template-columns:1fr}.catalog{max-height:190px}aside{max-height:360px;overflow:auto}}
@media(max-width:590px){.dc-card{padding:13px}.row{grid-template-columns:1fr}.field-options{max-height:130px}.toolbar label{font-size:13px}.stage,dl{grid-template-columns:68px minmax(0,1fr)}}
</style>
