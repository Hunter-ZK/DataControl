<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { isAxiosError } from 'axios'
import { CheckCircle2, CircleAlert, ShieldCheck, ListFilter, UserRoundCog } from 'lucide-vue-next'
import type { OrganizationDetail } from '@/api/client'
import { policyApi, type Settings, type Preview, type Classification } from '../agentPolicy'

const props = defineProps<{unit:OrganizationDetail}>()
const api = policyApi(props.unit.id)
const settings = ref<Settings>()
const preview = ref<Preview>()
const tab = ref('permissions')
const dept = ref(props.unit.departments[0]?.id || '')
const uid = ref(props.unit.bindings.find(b=>b.departmentId===dept.value && b.roleCode==='AGENT')?.userId || props.unit.users[0]?.id)
const tools = ref<string[]>([])
const expires = ref<Date|null>(null)
const restrictionExpiry = ref<Date|null>(null)
const datasets = ref<Classification[]>([])
const fields = ref<Classification[]>([])
const datasetId = ref('')
const fieldId = ref('')
const level = ref('')
const profileKey = ref('business')
const focus = ref(''), layout = ref(''), exampleKey = ref('')
const loading = ref(false), saving = ref(false), error = ref('')
const busy = computed(()=>loading.value || saving.value)
const userName = (id:number) => props.unit.users.find(u=>u.id===id)?.displayName || '账号 '+id
const selected = computed(()=>fieldId.value ? fields.value.find(f=>f.fieldId===fieldId.value) :
  datasets.value.find(d=>d.datasetId===datasetId.value))
const current = computed(()=>settings.value?.profiles.find(p=>p.key===profileKey.value))
const history = computed(()=>settings.value?.history.filter(p=>p.key===profileKey.value) || [])
const pending = computed(()=>history.value.some(r=>r.status==='pending'))
const states:Record<string,string> = {pending:'待复核',approved:'已批准',expired:'已过期',revoked:'已撤销',rejected:'已退回',published:'已发布'}
const toolNames = (items:string[]) => items.map(k=>settings.value?.tools[k]).join('、') || '无'
const date = (value:string|null) => value ? new Date(value).toLocaleString() : '未设期限'
const removed = computed(()=>preview.value?.effective.tools.filter(k=>!tools.value.includes(k)) || [])
const changed = computed(()=>!!preview.value && (JSON.stringify([...tools.value].sort())!==JSON.stringify([...preview.value.configured].sort()) ||
  (expires.value?.getTime() || 0)!==(preview.value.expiresAt ? Date.parse(preview.value.expiresAt) : 0)))
const effectiveContent = computed(()=>Object.entries(preview.value?.effective.datasets || {}).map(([id,k])=>({
  id,level:settings.value?.levels[k],fields:preview.value?.effective.fields[id]?.length || 0,
})))
let sequence=0
onBeforeUnmount(()=>{sequence++})
function notify(e:unknown) {
  const detail = isAxiosError(e) ? e.response?.data?.detail : undefined
  error.value = typeof detail==='string' ? detail : '未能确认结果，请刷新后重新核对授权与版本。'
}
async function refresh() {
  const seq=++sequence
  loading.value=true
  error.value=''
  settings.value=undefined
  preview.value=undefined
  datasets.value=[]; fields.value=[]
  try {
    const s=await api.settings()
    if(seq!==sequence)return
    settings.value=s
    if(!s.enabled || !dept.value || uid.value==null)return
    const [member,assets]=await Promise.all([api.preview(dept.value,uid.value),api.list(dept.value)])
    if(seq!==sequence)return
    preview.value=member
    tools.value=[...member.configured]
    expires.value=member.expiresAt ? new Date(member.expiresAt) : null
    datasets.value=assets
    if(!assets.some(d=>d.datasetId===datasetId.value))datasetId.value=assets[0]?.datasetId || ''
    if(datasetId.value)await loadFields(seq)
  } catch(e) {if(seq===sequence)notify(e)}
  finally {if(seq===sequence)loading.value=false}
}
async function loadFields(seq:number) {
  const id=datasetId.value
  fields.value=[]
  const rows=await api.list(dept.value,id)
  if(seq===sequence && id===datasetId.value) {
    fields.value=rows
    if(!rows.some(f=>f.fieldId===fieldId.value))fieldId.value=''
  }
}
async function pickDataset() {
  fieldId.value=''
  error.value=''
  const seq=++sequence
  loading.value=true
  try {await loadFields(seq)} catch(e) {if(seq===sequence)notify(e)} finally {if(seq===sequence)loading.value=false}
}
async function submit(effect:()=>Promise<unknown>, confirmation='') {
  if(busy.value)return
  saving.value=true
  try {
    if(confirmation) {
      try {await ElMessageBox.confirm(confirmation,'确认变更',{confirmButtonText:'确认',cancelButtonText:'取消'})}
      catch{return}
    }
    await effect()
    restrictionExpiry.value=null
    ElMessage.success('操作已记录')
    await refresh()
  } catch(e) {notify(e)}
  finally {saving.value=false}
}
function configure(clear=false) {
  const row=preview.value
  if(!row)return
  const change=clear ? [] : [...tools.value]
  const expiry=clear ? null : expires.value?.toISOString() || null
  void submit(()=>api.configure(row, change, expiry),
    '将为 '+userName(row.userId)+' 设置操作权限（'+toolNames(change)+'）。权限版本会更新，旧任务和结果需要重新核验。')
}
function classify() {
  const item=selected.value
  if(!item)return
  const next=level.value
  void submit(()=>api.classify(dept.value,item,next), '仅变更选中对象的分级，不自动调整字段。受限项需要独立审批，不能直接降级。')
}
function request() {
  const row=preview.value, item=selected.value, expiry=restrictionExpiry.value?.toISOString()
  if(row && item && expiry)void submit(()=>api.request(row,item,expiry))
}
function decide(id:string, action:string) {
  const row=preview.value
  if(row)void submit(()=>api.decide(row,id,action), '确认处理此用户的限时授权？更改在下次权限核验时生效。')
}
function propose(version?:number) {
  const profile=current.value
  if(!profile)return
  const change=version ? {restoreVersion:version} : {focus:focus.value,layout:layout.value,exampleKey:exampleKey.value}
  void submit(()=>api.propose(profile,change))
}
watch(current,p=>{
  if(p){focus.value=p.focus;layout.value=p.layout;exampleKey.value=p.exampleKey}
})
watch(selected,item=>{level.value=item?.level || '';restrictionExpiry.value=null})
watch([dept,uid],()=>{datasetId.value='';fieldId.value='';void refresh()})
onMounted(refresh)
</script>

<template>
  <div class="policy" v-loading="loading">
    <el-alert v-if="error" :title="error" type="error" :closable="false"/>
    <el-alert v-if="settings&&!settings.enabled" title="当前环境未启用 Agent 权限配置" type="info" :closable="false"/>
    <template v-if="settings?.enabled">
      <el-tabs v-model="tab">
        <el-tab-pane name="permissions"><template #label><span class="tab-label"><ShieldCheck :size="16"/>有效权限</span></template></el-tab-pane>
        <el-tab-pane name="classification"><template #label><span class="tab-label"><ListFilter :size="16"/>内容分级与例外</span></template></el-tab-pane>
        <el-tab-pane name="profiles"><template #label><span class="tab-label"><UserRoundCog :size="16"/>岗位指令</span></template></el-tab-pane>
      </el-tabs>
      <div v-if="tab!=='profiles'" class="pair">
        <label>部门<el-select v-model="dept" :disabled="busy" aria-label="部门">
          <el-option v-for="d in unit.departments" :key="d.id" :label="d.name" :value="d.id"/>
        </el-select></label>
        <label>用户<el-select v-model="uid" filterable :disabled="busy" aria-label="用户">
          <el-option v-for="u in unit.users" :key="u.id" :label="u.displayName+' · '+u.username" :value="u.id"/>
        </el-select></label>
      </div>
      <template v-if="tab==='permissions' && preview">
        <div class="summary" :class="{limited:!preview.effective.tools.length}">
          <div class="line">
            <h3>当前生效范围</h3>
            <span v-if="preview.effective.tools.length" class="effective"><CheckCircle2 :size="15"/>{{preview.effective.tools.length}} 项操作可用</span>
            <span v-else class="effective"><CircleAlert :size="15"/>暂无可用操作</span>
          </div>
          <dl>
            <dt>授权来源</dt><dd>{{preview.sources.map(s=>s.role+' / '+s.permission).join('　') || '未找到可用角色'}}</dd>
            <dt>可用操作</dt><dd>{{toolNames(preview.effective.tools)}}</dd>
            <dt>内容范围</dt><dd>{{effectiveContent.length}} 个已分级数据集　·　{{date(preview.expiresAt)}}</dd>
          </dl>
          <details v-if="effectiveContent.length"><summary>查看生效对象与字段数量</summary>
            <el-table :data="effectiveContent" max-height="240"><el-table-column prop="id" label="数据集 ID"/>
              <el-table-column prop="level" label="可见范围"/><el-table-column prop="fields" label="技术字段数"/></el-table>
          </details>
          <p v-if="!preview.effective.tools.length">请核对同部门的资产读取、Agent 使用、分项操作、有效期和试点范围。</p>
        </div>
        <div class="authorization"><h3>分项操作授权</h3>
        <p class="hint">血缘和 SQL 草稿需同时勾选技术结构。保存后以重新核验的生效范围为准。</p></div>
        <el-checkbox-group v-model="tools" :disabled="busy" class="choices">
          <el-checkbox v-for="(name,key) in settings.tools" :key="key" :value="key">{{name}}</el-checkbox>
        </el-checkbox-group>
        <div class="line grant-actions">
          <el-date-picker v-model="expires" type="datetime" :disabled="busy" placeholder="到期时间，可留空" aria-label="操作到期时间"/>
          <el-button type="primary" :disabled="busy||!changed" @click="configure()">保存授权</el-button>
          <el-button :disabled="busy||!preview.configured.length" type="danger" plain @click="configure(true)">撤销全部操作</el-button>
        </div>
        <p v-if="removed.length" class="caution">保存后将停用{{toolNames(removed)}}，相关旧任务和成果需重新核验。</p>
      </template>
      <template v-else-if="tab==='classification' && preview">
        <p class="hint">按稳定 ID 逐项管理。未分级对象默认关闭。技术字段还需所属数据集允许技术查看。</p>
        <div class="pair">
          <label>数据集<el-select v-model="datasetId" filterable :disabled="busy" aria-label="数据集" @change="pickDataset">
            <el-option v-for="d in datasets" :key="d.datasetId" :label="d.datasetId+' · '+settings.levels[d.level]" :value="d.datasetId"/>
          </el-select></label>
          <label>字段<el-select v-model="fieldId" filterable clearable :disabled="busy" aria-label="字段" placeholder="仅调整数据集">
            <el-option v-for="f in fields" :key="f.fieldId" :label="f.fieldId+' · '+settings.levels[f.level]" :value="f.fieldId"/>
          </el-select></label>
        </div>
        <template v-if="selected">
          <div class="line">
            <el-radio-group v-model="level" :disabled="busy||selected.level==='restricted'">
              <el-radio v-for="(name,key) in settings.levels" :key="key" :value="key">{{name}}</el-radio>
            </el-radio-group>
            <el-button type="primary" :disabled="busy||level===selected.level" @click="classify">保存分级</el-button>
          </div>
          <div class="line" v-if="selected.level==='restricted'">
            <el-date-picker v-model="restrictionExpiry" type="datetime" :disabled="busy" placeholder="限时授权，最长 90 天" aria-label="受限授权到期时间"/>
            <el-button type="primary" :disabled="busy || !restrictionExpiry" @click="request">申请独立审批</el-button>
          </div>
        </template>
        <h3>该用户的受限访问记录</h3>
        <article v-for="x in preview.exceptions" :key="x.id">
          <p>{{x.datasetId}} {{x.fieldId}} · {{states[x.status]}} · {{date(x.expiresAt)}} 到期</p>
          <small>申请人 {{userName(x.authorId)}}{{x.reviewerId?'　复核人 '+userName(x.reviewerId):''}}</small>
          <div class="line" v-if="x.status==='pending'||x.status==='approved'">
            <template v-if="x.status==='pending' && settings.actorId!==x.authorId">
              <el-button type="primary" :disabled="busy" @click="decide(x.id,'approve')">批准</el-button>
              <el-button :disabled="busy" @click="decide(x.id,'reject')">退回</el-button>
            </template>
            <el-button type="danger" plain :disabled="busy" @click="decide(x.id,'revoke')">撤销</el-button>
          </div>
        </article>
        <p v-if="!preview.exceptions.length" class="hint">此部门暂无该用户的受限授权。</p>
      </template>
      <template v-else-if="tab==='profiles' && current">
        <el-radio-group v-model="profileKey" :disabled="busy">
          <el-radio-button v-for="p in settings.profiles" :key="p.key" :value="p.key">{{p.label}}</el-radio-button>
        </el-radio-group>
        <div class="summary">
          <h3>{{current.label}} · 生效版本 v{{current.version}}</h3>
          <p>{{current.instruction}}</p><p>样例　{{current.example}}</p>
        </div>
        <div class="line"><h3>调整岗位指令</h3><el-tag v-if="pending" type="warning">新版本待复核</el-tag></div>
        <p class="hint">仅可组合已核准的说明和样例。由另一位管理员复核后生效，不改变工具或数据权限。</p>
        <div class="pair">
          <label>说明重点<el-select v-model="focus" :disabled="busy||pending" aria-label="说明重点">
            <el-option v-for="(name,key) in settings.focus" :key="key" :label="name" :value="key"/>
          </el-select></label>
          <label>回答顺序<el-select v-model="layout" :disabled="busy||pending" aria-label="回答顺序">
            <el-option v-for="(name,key) in settings.layouts" :key="key" :label="name" :value="key"/>
          </el-select></label>
        </div>
        <label>示例问题<el-select v-model="exampleKey" :disabled="busy||pending" aria-label="示例问题">
          <el-option v-for="(name,key) in settings.examples" :key="key" :label="name" :value="key"/>
        </el-select></label>
        <div class="line">
          <el-button type="primary" :disabled="busy||pending||(focus===current.focus && layout===current.layout && exampleKey===current.exampleKey)" @click="propose()">提交复核</el-button>
          <el-button v-if="current.version>1" :disabled="busy||pending" @click="propose(1)">申请回退至初始版</el-button>
        </div>
        <h3>版本记录</h3>
        <p v-if="!history.length" class="hint">当前使用内置初始版。</p>
        <article v-for="row in history" :key="row.id">
          <strong>v{{row.version}} · {{states[row.status]}}{{row.restoredFrom?' · 从 v'+row.restoredFrom+' 恢复':''}}</strong>
          <p>{{row.instruction}}　样例　{{row.example}}</p>
          <small>提交人 {{userName(row.authorId)}}{{row.reviewerId?'　复核人 '+userName(row.reviewerId):''}}</small>
          <div v-if="row.status==='pending' && row.authorId!==settings.actorId" class="line">
            <el-button type="primary" :disabled="busy" @click="submit(()=>api.review(row.id,'approve'),'批准后将更新本单位的岗位指令，旧结果需重新核验。')">批准并发布</el-button>
            <el-button :disabled="busy" @click="submit(()=>api.review(row.id,'reject'))">退回</el-button>
          </div>
          <el-button v-if="row.status==='published' && row.version<current.version" :disabled="busy||pending" @click="propose(row.version)">申请回退至此版</el-button>
        </article>
      </template>
      <p v-else-if="!loading&&!error" class="hint">请先选择部门与用户。</p>
    </template>
  </div>
</template>

<style scoped>
.policy{display:grid;gap:16px;min-height:100px;min-width:0;font-size:14px;line-height:1.55}
.policy>*{min-width:0}.policy h3,.policy p{margin:0}.policy h3{font-size:15px}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.policy>label,.pair>label{display:grid;gap:6px;min-width:0}.line{display:flex;align-items:center;flex-wrap:wrap;gap:10px}
.line .el-button+.el-button{margin-left:0}.summary,article{padding:15px 17px;display:grid;gap:7px;border-radius:10px;overflow-wrap:anywhere}
.summary{background:var(--dc-primary-soft,#f1f6ff)}article{border:1px solid var(--el-border-color-light)}
article .el-button{justify-self:start}summary{color:var(--dc-primary);cursor:pointer}
.hint,small{color:var(--dc-text-2);font-size:13px}.caution{color:var(--el-color-danger)}
 .tab-label,.effective{display:inline-flex;align-items:center;gap:6px}
.policy :deep(.el-tabs__header){margin:0}
.policy :deep(.el-tabs__item){font-size:15px}
.summary{padding:17px 20px;background:#f0f6ff;border:1px solid #dae8ff;gap:11px;border-radius:12px}
.summary.limited{background:#fffbf1;border-color:#efdfc4}
.summary h3,.policy>h3,.authorization h3{font-size:16px}
.summary dl{display:grid;grid-template-columns:auto 1fr;gap:7px 20px;margin:0}
.summary dt{color:var(--dc-text-2)}
.summary dd{margin:0}
.effective{font-size:13px;font-weight:600;color:#08765f}
.limited .effective{color:#965500}
.authorization{display:grid;gap:3px}
.choices{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(164px,100%),1fr));gap:10px}
.choices :deep(.el-checkbox){margin:0;display:flex;align-items:center;height:auto;min-height:43px;border:1px solid var(--dc-border);border-radius:9px;padding:8px 12px}
.choices :deep(.el-checkbox.is-checked){border-color:#b2ccfa;background:#f5f9ff}
.choices :deep(.el-checkbox__label){white-space:normal;overflow-wrap:anywhere}
.grant-actions{border-top:1px solid var(--dc-border);padding-top:16px}
.grant-actions :deep(.el-date-editor){margin-right:auto;max-width:100%}
@media(max-width:720px){.pair{grid-template-columns:1fr}.policy{gap:12px}.summary{padding:12px}.choices{grid-template-columns:1fr 1fr}.policy :deep(.el-tabs__item){padding-inline:9px;font-size:14px}.summary dl{gap:7px 11px}}
</style>
