<template>
  <section class="dc-card work" aria-label="我的长任务">
    <header class="workspace-head">
      <span class="workspace-icon"><PanelsTopLeft :size="23"/></span>
      <div>
        <h2>任务与成果</h2>
        <p>待处理任务需补充或复核。已复核成果可重新核验并导出。</p>
      </div>
      <el-button v-if="enabled" type="primary" :icon="Plus" :disabled="busy" @click="createView()">新建任务</el-button>
    </header>
    <div v-if="(!enabled || checking) && busy" role="status" class="layout skeleton">
      <aside><h3>我的任务</h3><i/><i/><i/></aside>
      <div class="workspace"><p>正在核验任务与可见范围…</p><i/><i/><i/></div>
    </div>
    <p v-if="error" role="alert" class="warning">{{ error }}
      <el-button link type="primary" :disabled="busy" @click="refresh">刷新任务</el-button>
    </p>
    <div v-if="enabled && !checking" class="layout">
      <aside>
        <header><h3>我的任务</h3><el-button link type="primary" :icon="RefreshCw" :disabled="busy" @click="refresh">刷新</el-button></header>
        <div class="job-filters" role="group" aria-label="按办理状态筛选全部任务">
          <button v-for="(label,value) in filters" :key="value" :aria-pressed="filter===value" :disabled="busy"
            @click="chooseFilter(value)">{{label}}</button>
        </div>
        <label class="type-filter">任务类型
          <select v-model="category" :disabled="busy" @change="chooseFilter(filter)">
            <option value="">全部类型</option>
            <option v-for="(name,key) in kinds" :key="key" :value="key">{{name}}</option>
          </select>
        </label>
        <p v-if="!items.length" class="empty-list">{{busy?'正在核验…':nextPage!==null?'这一批没有匹配项，可继续查看下一页。':
          filter==='done'?'暂无有效成果。本人复核通过且依据仍有效的任务会出现在这里。':'当前范围暂无任务。'}}</p>
        <button v-for="entry in items" :key="entry.id" class="job" :disabled="busy"
          :aria-current="entry.id===task?.id ? 'true' : undefined" @click="open(entry.id)">
          <strong :title="entry.question"><component :is="entry.kind==='sql_diff' ? Code2 : FileText" :size="16"/>
            <span>{{entry.question}}</span></strong>
          <span v-if="entry.sourceTable" class="job-source">{{entry.sourceTable}} · 第 {{entry.revision}} 版</span>
          <span class="job-status" :data-state="entry.status"><i/>{{ stateLabel(entry.kind,entry.status) }}<time :datetime="entry.updatedAt">{{ shortDate(entry.updatedAt) }}</time></span>
        </button>
        <footer v-if="previousPages.length || nextPage!==null">
          <el-button size="small" :disabled="busy || !previousPages.length" @click="history(false)">上一页</el-button>
          <el-button size="small" :disabled="busy || nextPage===null" @click="history(true)">下一页</el-button>
        </footer>
      </aside>
      <div class="workspace" :key="task?.id || 'new'">
        <template v-if="task">
          <p class="task-status" :data-state="task.status">{{nextAction[task.status]}}</p>
          <header>
            <h3>{{ task.question }}</h3>
            <span class="dc-chip" role="status" :data-state="task.status">{{ stateLabel(task.kind,task.status) }}</span>
          </header>
          <div class="work-meta">
            <span><component :is="task.kind==='sql_diff' ? Code2 : FileText" :size="15"/>{{ kinds[task.kind] }}</span>
            <span><History :size="15"/>第 {{ task.revision }} 版</span>
            <span v-if="task.period"><CalendarDays :size="15"/>统计日 {{ task.period }}</span>
            <span>更新于 {{ format(task.updatedAt) }}</span>
          </div>
          <div v-if="task.sourceTable" class="source-proof">
            <span>来源表 <code>{{task.sourceTable}}</code></span>
            <span v-if="task.reportBinding">{{task.reportBinding.reportCode}} · {{task.reportBinding.position}} · {{task.reportBinding.name}} v{{task.reportBinding.version}}</span>
            <span v-else>独立选表，未绑定报送表项</span>
          </div>
          <p v-if="task.error" class="warning">{{ task.error }}</p>
          <p v-if="active" role="status">执行器会在后台领取任务，进度自动更新。离开后可从历史任务继续。</p>
          <template v-if="task.result && !editing">
            <header>
              <h4><FileCheck2 :size="17"/>{{ task.kind==='extraction'?'字段定位核对单':'SQL 结构差异核对单' }}</h4>
              <el-button v-if="agentScope && task.kind==='extraction' && task.status==='completed' && task.result.reviewScope==='fields_only' && task.result.sqlExecuted===false && period && (!task.period || task.period===period)"
                link type="primary" :disabled="busy" @click="emit('collect',{kind:'work',id:task.id,period,version:task.version})">加入需求单</el-button>
              <el-button link type="primary" :disabled="busy" @click="deliver(false)">复制核对结果</el-button>
              <el-button v-if="task.status==='completed'" type="primary" plain :disabled="busy" @click="deliver(true)">重验并导出成果</el-button>
            </header>
            <small v-if="copyNotice" role="status">{{copyNotice}}</small>
            <p class="summary">{{ task.result.summary }}</p>
            <section v-if="task.kind==='extraction'" class="review-scope" aria-label="取数缺项">
              <strong>仅复核字段定位 · 以下条件均待核对</strong>
              <dl v-if="task.result.reviewChecklist?.length">
                <div v-for="item in task.result.reviewChecklist" :key="item.label">
                  <dt>{{item.label}}</dt><dd>{{item.gap}}<small v-if="item.reference">口径参考 · {{item.reference}}</small></dd>
                </div>
              </dl>
              <p v-else>度量、日期、单位、过滤、去重、汇总与空值规则均未落实。</p>
            </section>
            <div v-if="task.result.sql" class="sql-card">
              <header><strong><Code2 :size="17"/>SQL 草案</strong><small>仅供复核 · 未执行</small></header>
              <pre>{{ task.result.sql }}</pre>
            </div>
            <p v-if="task.kind==='sql_diff'">共 {{task.result.differences.length}} 处结构差异。需另行验证两份查询的结果是否等价。</p>
            <div v-if="task.result.differences.length" class="scroll">
              <table><thead><tr><th>差异位置</th><th>原查询</th><th>新查询</th></tr></thead>
                <tbody><tr v-for="diff in task.result.differences" :key="diff.stage">
                  <th>{{ diff.stage }}</th><td><code>{{ diff.before }}</code></td><td><code>{{ diff.after }}</code></td>
                </tr></tbody>
              </table>
            </div>
            <h4><Columns3 :size="17"/>{{task.kind==='extraction'?'字段映射':'涉及字段'}}</h4>
            <div class="scroll">
              <table><thead><tr><th>物理字段</th><th>名称</th><th>类型</th><th>单位</th></tr></thead>
                <tbody><tr v-for="field in task.result.mappings" :key="field.field">
                  <td><code>{{ field.field }}</code></td><td>{{ field.name }}</td>
                  <td>{{ field.type }}</td><td>{{ field.unit || '未登记' }}</td>
                </tr></tbody>
              </table>
            </div>
            <h4><ListChecks :size="17"/>复核要点</h4>
            <ol><li v-for="step in task.result.steps" :key="step">{{ step }}</li></ol>
            <h4><BookOpen :size="17"/>依据</h4>
            <ul><li v-for="item in task.result.evidence" :key="item">{{ item }}</li></ul>
          </template>
        </template>

        <section v-if="!task && !creating" class="work-start">
          <h3>{{ filter==='done'?'我的已复核成果':'选择任务继续办理' }}</h3>
          <p>{{filter==='done'?'打开一项成果，核对统计日、版本和来源，导出前系统会重新校验权限与依据。':'从任务列表查看进度，补充字段或复核结论。资料发生变化时，原成果需要重新核对。'}}</p>
          <div class="output-options">
            <button :disabled="busy" type="button" @click="createView('extraction')"><Columns3 :size="20"/><b>字段定位核对单</b>
              <span>整理来源表、字段映射和依据，标出取数前还需确认的条件。</span><strong>新建字段定位 →</strong></button>
            <button :disabled="busy" type="button" @click="createView('sql_diff')"><Code2 :size="20"/><b>SQL 结构差异核对单</b>
              <span>对照同一张表的两版查询，定位过滤、分组和汇总逻辑的变化。</span><strong>新建差异诊断 →</strong></button>
          </div>
          <p>仅处理已授权元数据。不会执行 SQL 或生成包含业务明细的报表。</p>
        </section>
        <form v-if="(!task && creating) || editing" @submit.prevent="save()">
          <template v-if="!task">
            <h3>新建任务</h3>
            <p>选择核对方式与授权来源表，提交后可从历史任务继续处理。</p>
            <el-radio-group v-model="kind" aria-label="任务类型" :disabled="busy">
              <el-radio-button v-for="(label,value) in kinds" :key="value" :value="value">
                <span class="kind"><component :is="value==='sql_diff' ? Code2 : FileText" :size="16"/>{{ label }}</span>
              </el-radio-button>
            </el-radio-group>
            <label for="work-purpose">任务名称</label>
            <el-input id="work-purpose" v-model="question" placeholder="例如 核对地区贷款余额字段" :disabled="busy"
              :maxlength="500" />
          </template>
          <template v-if="!task && !linked">
            <label for="work-source">检索授权表</label>
            <el-select id="work-source" :model-value="asset?.assetId" remote filterable :disabled="busy" :loading="searching"
              :remote-method="search" :placeholder="agentScope?'按业务名称或表名检索':'按业务名称、表名或字段名检索'" @change="choose"
              @visible-change="(show:boolean)=>show && !options.length && search('')">
              <el-option v-for="item in options" :key="item.assetId" :value="item.assetId"
                :label="item.bizName+' · '+item.tableName" :disabled="!agentScope && item.status !== 'ONLINE'"/>
            </el-select>
            <small v-if="more">仅显示前 50 张表，请输入更精确的检索词。</small>
          </template>
          <p v-if="asset" class="source"><Database :size="16"/><strong>{{ asset.bizName }}</strong> · <code>{{ asset.tableName }}</code>
            <span v-if="linked"> · 已关联报送表项 · {{ period }}</span>
            <el-button v-if="linked" link type="primary" :disabled="busy" @click="unlink">改用独立选表</el-button>
          </p>
          <template v-if="kind==='extraction'">
            <label for="work-fields">选取物理字段 <span class="field-total">已选 {{fields.length}} / 32</span></label>
            <div v-if="agentScope && asset" class="field-search">
              <el-input v-model="columnQuery" :disabled="busy" maxlength="128" placeholder="按字段名或中文名筛选" aria-label="检索已授权字段"
                @keydown.enter.prevent="loadFields(0)"/>
              <el-button :disabled="busy" @click="loadFields(0)">查找字段</el-button>
            </div>
            <el-select id="work-fields" v-model="fields" multiple filterable :multiple-limit="32"
              :disabled="busy || !asset" placeholder="最多选择 32 个字段">
              <el-option v-for="field in asset?.columns" :key="field.assetId"
                :label="[field.cnName,field.columnName].filter(Boolean).join(' · ')" :value="field.columnName"/>
            </el-select>
            <el-button v-if="agentScope && asset && nextField!=null" link type="primary" :disabled="busy"
              @click="loadFields(nextField)">加载更多已授权字段</el-button>
            <small>{{ task ? '补充或更改字段后重新生成。' : '暂不选字段可先保存为待补充任务。' }}</small>
          </template>
          <template v-else>
            <p>仅支持所选单表的 Hive SELECT。请显式列出字段。字符串仅限日期，请勿填写业务明细、密钥或样本值。</p>
            <label for="work-before">原查询</label>
            <el-input id="work-before" v-model="before" type="textarea" :disabled="busy" :rows="4" :maxlength="4000"/>
            <label for="work-after">新查询</label>
            <el-input id="work-after" v-model="after" type="textarea" :disabled="busy" :rows="4" :maxlength="4000"/>
          </template>
          <footer>
            <el-button native-type="submit" type="primary" :disabled="!valid || busy">
              {{ task ? '提交修订' : '提交任务' }}
            </el-button>
            <small v-if="!valid && !busy" class="prompt">{{!task && question.trim().length<2?'任务名称至少填写两个字。':!asset?'请选择可用的授权表。':kind==='extraction'?'请补充待核对字段。':'请填写原查询与新查询。'}}</small>
            <el-button v-if="task && task.status!=='awaiting_input'" :disabled="busy" @click="editing=false">放弃修改</el-button>
          </footer>
        </form>

        <template v-if="task">
          <footer>
            <template v-if="!editing">
              <el-button v-if="task.status==='awaiting_review'" type="primary" :disabled="busy"
                @click="save('approve')">{{ task.kind==='extraction' ? '确认字段定位已复核' : '确认 SQL 结构差异已复核' }}</el-button>
              <el-button v-if="['failed','awaiting_review','stale','awaiting_input'].includes(task.status)"
                :disabled="busy" @click="edit">修订输入</el-button>
              <el-button v-if="['failed','stale'].includes(task.status)" :disabled="busy" @click="save('retry')">
                按最新依据重试
              </el-button>
            </template>
            <el-button v-if="task.canCancel ?? (active || ['awaiting_review','awaiting_input'].includes(task.status))"
              type="danger" plain :disabled="busy" @click="save('cancel')">取消任务</el-button>
          </footer>
          <h4><History :size="17"/>任务记录</h4>
          <ol class="timeline">
            <li v-for="event in task.events" :key="event.seq" :data-state="event.status">
              <time :datetime="event.at">{{ format(event.at) }}</time>
              <b>{{ stateLabel(task.kind,event.status) }}</b>{{ event.message }}
            </li>
          </ol>
        </template>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { isAxiosError } from 'axios'
import { BookOpen, CalendarDays, Code2, Columns3, Database, FileCheck2, FileText, History, ListChecks,
  PanelsTopLeft, Plus, RefreshCw } from 'lucide-vue-next'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { today } from '@/api/scopedReports'
import { http, scopedAssetApi, type ScopedDatasetDetail, type ScopedDataset } from '@/api/client'
import { workApi, type WorkAction, type WorkDetail, type WorkSummary, type WorkKind, type WorkState } from '@/api/scopedWork'

import { renderWorkArtifact } from '@/utils/workArtifact'
import type { Reference } from '@/api/extractionSpec'

const emit=defineEmits<{collect:[entry:Reference]}>()
const props = defineProps<{ initialWorkId?:string; agentScope?:boolean; datasetId?: string; columnName?: string; itemId?: string; columnId?: string; period?: string }>()
const kinds: Record<WorkKind, string> = { extraction: '字段定位', sql_diff: 'SQL 差异诊断' }
const states: Record<WorkState, string> = {
  queued: '排队中', running: '核对中', awaiting_input: '待补充', awaiting_review: '待本人复核',
  completed: '已复核', failed: '失败', cancelled: '已取消', stale: '需重新核对',
}
function stateLabel(kind:WorkKind,status:WorkState){
  if(status==='completed')return kind==='extraction' ? '字段定位已复核' : 'SQL 结构差异已复核'
  return states[status]
}
const copyNotice=ref('')
const items = ref<WorkSummary[]>([])
const filters={all:'全部',todo:'待处理',active:'执行中',done:'成果',cancelled:'已取消'}
const filter=ref<keyof typeof filters>('all')
const category=ref<WorkKind|''>('')
const creating=ref(false)
const nextPage=ref<number|null>(null)
const previousPages=ref<number[]>([])
const nextAction:Record<WorkState,string>={
  awaiting_input:'补充任务所需字段，再提交修订。',
  awaiting_review:'核对结果和依据后，在下方确认复核或修订输入。',
  completed:'复核已完成。复制前将重新核验结果与权限。',
  queued:'已进入队列，等待后台核对。', running:'正在核对元数据与登记依据。',
  failed:'请查看失败原因，修订输入或按最新依据重试。',
  cancelled:'任务已取消。需要再次核对时可新建任务。',
  stale:'原依据已变化，请核对最新版本后重试。',
}
const checking=ref(false)
const task = ref<WorkDetail>()
const asset = ref<ScopedDatasetDetail>()
const options = ref<ScopedDataset[]>([])
const offset = ref(0)
const enabled = ref(false)
const linked = ref(false)
const editing = ref(false)
const searching = ref(false)
const more = ref(false)
const busy = ref(false)
const error = ref('')
const kind = ref<WorkKind>('extraction')
const question = ref('')
const fields = ref<string[]>([])
const nextField=ref<number|null>(null)
const columnQuery=ref(''), appliedQuery=ref('')
const before = ref('')
const after = ref('')
const active = computed(() => !!task.value && ['queued','running'].includes(task.value.status))
const valid = computed(() => asset.value && (task.value || question.value.trim().length >= 2)
  && (kind.value === 'extraction' ? (!task.value || fields.value.length > 0) : before.value.trim() && after.value.trim()))
const shortDate = (at: string) => new Date(at).toLocaleString('zh-CN', {
  month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false,
})
const format = (at: string) => new Date(at).toLocaleString('zh-CN', { hour12: false })
let generation = 0
let query = 0
let timer: number | undefined
let previous: { body: string; key: string } | undefined

function reset() {
  creating.value=false
  ++query
  copyNotice.value=''
  task.value = asset.value = undefined
  options.value = []
  fields.value = []
  linked.value = editing.value = searching.value = more.value = false
  question.value = before.value = after.value = ''
  kind.value = 'extraction'
  previous = undefined
}

function issue(e: unknown) {
  const status = isAxiosError(e) ? e.response?.status : 0
  const detail = isAxiosError(e) ? e.response?.data?.detail : undefined
  if (status === 401 || status === 403 || status === 404) {
    reset()
    items.value = []
    enabled.value = false
  }
  if (status === 403) error.value = '需要同一部门的资产读取与 Agent 使用权限。'
  else if (status === 404) error.value = '任务未开放，或所选任务、资产及依据已不可用。'
  else if (status === 409) error.value = '版本或状态已变化，请刷新任务后再操作。'
  else if (status === 422 || status === 429) error.value = typeof detail === 'string' ? detail : '请检查输入内容。'
  else error.value = '任务服务暂不可用。可刷新查看进度，或用原输入重试。'
}

function schedule() {
  window.clearTimeout(timer)
  if (!task.value || editing.value || !enabled.value) return
  const selected = task.value
  const ticket = generation
  timer = window.setTimeout(async () => {
    if (ticket!==generation || busy.value || editing.value) return
    if (document.hidden) return schedule()
    try {
      const next = await workApi.detail(selected.id)
      if (ticket!==generation || editing.value) return
      show(next)
    } catch (e) {
      if (ticket!==generation) return
      reset()
      items.value = []
      issue(e)
      return
    }
    schedule()
  }, active.value ? 2200 : 20000)
}

async function run(fn: (ticket: number) => Promise<void>) {
  const ticket = ++generation
  window.clearTimeout(timer)
  busy.value = true
  error.value = ''
  try { await fn(ticket) }
  catch (e) { if (ticket===generation) issue(e) }
  finally {
    if (ticket===generation) {
      busy.value = false
      schedule()
    }
  }
}

async function page(at: number, ticket: number) {
  const result = await workApi.list(at,filter.value,category.value||undefined)
  if (ticket!==generation) return
  items.value = result.data
  nextPage.value=result.nextOffset
  enabled.value = true
  offset.value = at
  if(!at)previousPages.value=[]
}
function chooseFilter(value:keyof typeof filters){
  filter.value=value
  items.value=[]
  if(!creating.value && !editing.value)reset()
  return run(ticket=>page(0,ticket))
}
function history(forward:boolean) {
  const target=forward?nextPage.value:previousPages.value[previousPages.value.length-1]
  if(target==null)return
  const stack=forward?[...previousPages.value,offset.value]:previousPages.value.slice(0,-1)
  return run(async ticket=>{
    await page(target,ticket)
    if(ticket===generation)previousPages.value=stack
  })
}
function refresh() {
  return run(async ticket => {
    await page(offset.value,ticket)
    if (ticket===generation && task.value) {
      const next = await workApi.detail(task.value.id)
      if (ticket===generation) show(next)
    }
  })
}
async function search(term: string) {
  const request = ++query
  searching.value = true
  try {
    const q=term.slice(0,128)
    const found=props.agentScope
      ? (await http.get<{data:ScopedDataset[];nextOffset:number|null}>('/scoped/agent/work-assets',
          {params:{q,period:props.period||today(),offset:0,limit:50}})).data
      : await scopedAssetApi.list(q,0)
    if (request!==query) return
    options.value = 'rows' in found ? found.rows : found.data
    more.value = found.nextOffset !== null
  } catch (e) {
    if (request===query) issue(e)
  } finally {
    if (request===query) searching.value = false
  }
}
type AgentDetail=ScopedDatasetDetail & {nextOffset?: number|null}
function getFields(id:string,q='',offset=0) {
  return http.get<{data:AgentDetail}>('/scoped/agent/work-assets/'+encodeURIComponent(id),
    {params:{period:task.value?.period || props.period || today(),q,offset,limit:50,
      columnId:id===props.datasetId && !offset && !q ? props.columnId : undefined}}).then(r=>r.data.data)
}
function loadFields(offset:number){
  const prior=asset.value
  if(!prior || !props.agentScope || busy.value)return
  const q=offset ? appliedQuery.value : columnQuery.value.trim()
  return run(async ticket=>{
    const detail=await getFields(prior.assetId,q,offset)
    if(ticket!==generation)return
    const keep=offset ? prior.columns : prior.columns.filter(c=>fields.value.includes(c.columnName))
    const byId=new Map([...keep,...detail.columns].map(c=>[c.assetId,c]))
    asset.value={...detail,columns:[...byId.values()]}
    nextField.value=detail.nextOffset ?? null
    appliedQuery.value=q
  })
}
async function loadAsset(id: string, ticket: number) {
  columnQuery.value=appliedQuery.value=''
  nextField.value=null
  const detail=props.agentScope
    ? await getFields(id)
    : await scopedAssetApi.detail(id)
  if (ticket!==generation) return
  asset.value = detail
  nextField.value=(detail as AgentDetail).nextOffset ?? null
  if (!options.value.some(item => item.assetId===id)) options.value = [detail,...options.value]
}
function choose(id: string) {
  fields.value = []
  before.value = after.value = ''
  asset.value = undefined
  return run(ticket => loadAsset(id,ticket))
}
function unlink() {
  linked.value = false
  fields.value = []
  asset.value = undefined
  question.value = before.value = after.value = ''
  void search('')
}
function createView(type:WorkKind='extraction') {
  filter.value='all'
  category.value=''
  reset()
  creating.value=true
  kind.value=type
  return run(async ticket => {
    await page(0,ticket)
    if (ticket!==generation || !props.datasetId) return
    await loadAsset(props.datasetId,ticket)
    if (ticket!==generation) return
    linked.value = !!(props.itemId && props.period)
    if (props.columnName) {
      const mapped=asset.value?.columns.some(c=>c.columnName===props.columnName && (!props.columnId||c.assetId===props.columnId))
      if(!mapped){
        reset()
        error.value='所带入的字段已变化或不可见，请重新核对。'
        return
      }
      fields.value = [props.columnName]
      question.value=(props.period||today())+' '+(asset.value?.bizName||'来源表')+'字段定位'
    }
    if (linked.value) question.value = props.period + ' ' + (asset.value?.bizName || '表项') + '字段定位'
  })
}
function show(row: WorkDetail) {
  copyNotice.value=''
  task.value = row
  editing.value = false
  linked.value = false
  const belongs = filter.value==='all' || (filter.value==='done' ? row.status==='completed'
    :filter.value==='todo' ? ['stale','awaiting_input','awaiting_review','failed'].includes(row.status)
    :filter.value==='active' ? ['queued','running'].includes(row.status) : row.status==='cancelled')
  items.value=items.value.flatMap(item=>item.id!==row.id?[item]:belongs?[row]:[])
  if (row.status==='stale') {
    asset.value = undefined
    fields.value = []
    question.value = before.value = after.value = ''
  }
}
async function populate(ticket: number) {
  const row = task.value
  if (!row) return
  await loadAsset(row.datasetId,ticket)
  if (ticket!==generation) return
  kind.value = row.kind
  fields.value = [...row.fields]
  before.value = row.sqlBefore || ''
  after.value = row.sqlAfter || ''
  editing.value = true
}
function edit() {
  return run(populate)
}
function open(id: string) {
  reset()
  return run(async ticket => {
    const row = await workApi.detail(id)
    if (ticket!==generation) return
    show(row)
    if (row.status==='awaiting_input') await populate(ticket)
  })
}
function key(body: unknown) {
  const content = JSON.stringify(body)
  if (!previous || previous.body!==content) previous = { body: content, key: crypto.randomUUID() }
  return previous.key
}
function deliver(download:boolean){
  const prior=task.value
  if(!prior?.result)return
  return run(async ticket=>{
    const current=await workApi.detail(prior.id)
    if(ticket!==generation)return
    let text:string
    try{text=renderWorkArtifact(prior,current,download)}
    catch{
      if(current.id===prior.id)show(current)
      else reset()
      error.value='记录或依据已变化，未交付。请重新核对。'
      return
    }
    show(current)
    if(download){
      const url=URL.createObjectURL(new Blob(['\uFEFF',text],{type:'text/plain;charset=utf-8'}))
      const link=document.createElement('a')
      link.href=url
      link.download=(current.kind==='extraction'?'字段定位':'SQL结构差异')+'_核对单_'+current.id.slice(0,8)+'_v'+current.revision+'.txt'
      try{link.click();copyNotice.value='已生成带版本和复核依据的核对单。'}
      finally{setTimeout(()=>URL.revokeObjectURL(url),1000)}
      return
    }
    try{
      await navigator.clipboard.writeText(text)
      if(ticket===generation)copyNotice.value='已复制带复核范围的结果。'
    }catch{
      if(ticket===generation)copyNotice.value='浏览器未允许复制，请手动选择核对内容。'
    }
  })
}
function save(action?: WorkAction) {
  if(!action && containsSensitiveInput(question.value,before.value,after.value)){error.value=metadataWarning;return}
  return run(async ticket => {
    const changes = kind.value==='extraction' ? { fields: fields.value } : { sqlBefore: before.value, sqlAfter: after.value }
    let row: WorkDetail
    if (task.value) {
      const decision = action || 'revise'
      const input = { action: decision, version: task.value.version, ...(decision==='revise' ? changes : {}) }
      row = await workApi.decide(task.value.id,{ ...input, requestKey:key([task.value.id,input]) })
    } else {
      if (!asset.value) return
      const input = { kind:kind.value, datasetId:asset.value.assetId, question:question.value.trim(), ...changes,
        ...(linked.value ? { itemId:props.itemId, period:props.period } : {}) }
      row = await workApi.create({ ...input,requestKey:key(input) })
    }
    if (ticket!==generation) return
    previous = undefined
    show(row)
    await page(0,ticket)
    if (ticket===generation && row.status==='awaiting_input') await populate(ticket)
  })
}

watch(() => [props.datasetId,props.columnName,props.itemId,props.period,props.agentScope], async (_,prior) => {
  const initialId=!prior && props.initialWorkId
  if(!initialId){
    if(props.datasetId)return createView()
    reset()
    return run(ticket=>page(0,ticket))
  }
  // A notification supplies only an id. Always retrieve the current authorized detail.
  await run(async ticket=>{
    await page(0,ticket)
    if(ticket!==generation)return
    const row=await workApi.detail(initialId)
    if(ticket!==generation)return
    if(row.id!==initialId)throw Error('Unexpected task')
    show(row)
    if(row.status==='awaiting_input')await populate(ticket)
  })
}, { immediate:true })
usePageRecheck(async()=>{
  if(!props.agentScope)return
  const prior=task.value
  const assetId=asset.value?.assetId
  const wasEditing=editing.value
  // Remove previously granted objects before the new checks complete.
  ++query
  task.value=asset.value=undefined
  options.value=[]
  items.value=[]
  searching.value=false
  enabled.value=false
  checking.value=true
  await run(async ticket=>{
    await page(offset.value,ticket)
    if(ticket!==generation)return
    if(prior) {
      const fresh=await workApi.detail(prior.id)
      if(ticket!==generation)return
      show(fresh)
      if(fresh.status==='stale' || fresh.version!==prior.version || !wasEditing)return
    }
    if(assetId) {
      await loadAsset(assetId,ticket)
      if(ticket!==generation)return
      const visible=new Set(asset.value?.columns.map(c=>c.columnName))
      if(fields.value.some(field=>!visible.has(field))){
        reset()
        error.value='可用字段已变化，请重新选择。'
      } else editing.value=wasEditing
    }
  })
  if(!busy.value)checking.value=false
})
onBeforeUnmount(() => {
  ++generation
  ++query
  window.clearTimeout(timer)
})
</script>

<style scoped>
.work-start{padding:16px 0}
.output-options{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr));gap:14px;margin:20px 0}
.output-options button{cursor:pointer;display:grid;padding:20px;background:white;color:var(--dc-primary);gap:11px;border:1px solid var(--dc-border);border-radius:12px;text-align:left;font:inherit}
.output-options button:hover{background:var(--dc-primary-soft);border-color:var(--dc-primary)}
.output-options b{font-size:16px;color:var(--dc-text)}
.output-options span,.source-proof,.type-filter,.job-source{font-size:13px;line-height:1.6;color:var(--dc-text-2)}
.source-proof,.type-filter{display:flex;align-items:center;flex-wrap:wrap;gap:8px 16px}
.type-filter{margin:10px 6px}
.type-filter select{font:inherit;color:inherit;flex:1;padding:5px;background:white;border:1px solid var(--dc-border);border-radius:6px}
.job-source{font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

.field-search{display:flex;gap:8px;align-items:center;min-width:0}
.field-search .el-input{min-width:0}
.work{flex:1;min-height:0;display:flex;flex-direction:column;overflow:hidden;overflow-wrap:anywhere;border:1px solid var(--dc-border);border-radius:16px;box-shadow:var(--dc-shadow-sm)}
h2,h3,p{margin:0}
h2{font-size:17px;color:#1a3969}
h3{font-size:16px;color:#294b78}
h4,.work-meta span,.kind,.source,.job strong,.job-status,.sql-card strong{display:flex;align-items:center;gap:7px}
h4{font-size:15px;color:#294b78;margin:22px 0 10px}
h4 svg,.source svg{color:var(--dc-primary)}
p,small,time{color:var(--dc-text-2)}
p,small{display:block;margin-top:6px;font-size:13px;line-height:1.7}
header,footer,.work-meta{display:flex;align-items:center;flex-wrap:wrap;gap:9px}
header{justify-content:space-between}
footer{margin:16px 0 6px}
footer :deep(.el-button){margin-left:0}
.workspace-head{justify-content:flex-start;padding:13px 21px;gap:12px;background:white;border-bottom:1px solid #d7e5f7}
.workspace-head p{margin:1px 0 0}
.workspace-icon{display:grid;place-items:center;width:42px;height:42px;background:linear-gradient(135deg,#2865dd,#70a5ff);border-radius:12px;color:white;box-shadow:0 5px 16px #2659d62c}
.workspace-head :deep(.el-button){margin-left:auto;min-height:36px;padding:0 16px;border-radius:9px;background:linear-gradient(110deg,#2769e6,#478af1);box-shadow:0 5px 15px #2760bf20}
.layout{min-height:0;flex:1;display:grid;grid-template-columns:clamp(275px,22vw,330px) minmax(0,1fr)}
aside,.workspace{min-width:0;min-height:0;overflow:auto;overscroll-behavior:contain}
aside{border-right:1px solid #d0e0f5;background:#f8faff;padding:15px 10px}
aside header{padding:2px 6px 11px;margin-bottom:8px;border-bottom:1px solid #dbe8f9}
aside footer{justify-content:center}
.job-filters{display:flex;gap:3px;margin:0 0 10px}
.job-filters button{background:transparent;cursor:pointer;font:inherit;font-size:12px;flex:1;white-space:nowrap;color:var(--dc-text-2);border:none;border-radius:7px;padding:6px 0}
.job-filters button[aria-pressed=true]{color:var(--dc-primary-strong);background:#e7efff;font-weight:650}
.empty-list{margin:14px 8px}
.skeleton i{display:block;border-radius:8px;background:var(--dc-primary-soft);height:35px;margin-top:14px}
.skeleton i:last-child{width:70%}
.job{display:grid;width:100%;text-align:left;gap:7px;cursor:pointer;background:transparent;border:1px solid transparent;color:#284b79;border-radius:10px;padding:12px;margin-bottom:5px}
.job strong{min-width:0;font-size:14px;font-weight:650}
.job strong svg{color:#4874b6;flex:none}
.job strong span{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.job-status,time{font-size:12px}
.job-status{padding-left:3px;color:var(--tone)}
.job-status time{margin-left:auto}
[data-state]{--tone:#2563c0;--wash:#e8f1ff}
[data-state=completed]{--tone:#087e66;--wash:#e4f7ef}
[data-state=cancelled]{--tone:#6a7b91;--wash:#f0f3f8}
[data-state=awaiting_input],[data-state=awaiting_review]{--tone:#9d5a0b;--wash:#fff5e5}
[data-state=failed],[data-state=stale]{--tone:#b74354;--wash:#fff0f2}
.job-status i,.timeline li:before{width:7px;height:7px;border-radius:50%;background:var(--tone);box-shadow:0 0 0 3px var(--wash)}
.dc-chip{color:var(--tone);background:var(--wash);border:none;white-space:nowrap}
.job:hover{background:#e7f1ff;border-color:#c9dcfa}
.job[aria-current=true]{background:#dbeaff;border-color:#adcbf4;box-shadow:inset 4px 0 #3776e9}
.job:disabled{cursor:wait;opacity:.7}
.workspace{padding:22px clamp(18px,2.5vw,38px) 35px}
.workspace h3{font-size:21px;color:#193a69;line-height:1.5}
.task-status{color:var(--tone);background:var(--wash);border-radius:9px;padding:9px 13px;margin:0 0 15px}
.field-total{float:right;color:var(--dc-primary);font-size:13px}
.prompt{margin:0}
.work-meta{margin:10px 0 14px;gap:7px 18px;color:#557198;font-size:13px;border-bottom:1px solid #e2ecf8;padding-bottom:14px}
.summary,.source{padding:12px 16px;border-radius:11px;background:linear-gradient(105deg,#eef5ff,#f9fbff);color:#2b5187;font-size:14px}
.source{flex-wrap:wrap;margin-top:12px}
form{max-width:980px;margin-inline:auto}
form :deep(.el-radio-group){margin-top:15px}
form :deep(.el-radio-button__inner){padding:10px 16px}
form :deep(.el-radio-button:first-child .el-radio-button__inner){border-radius:9px 0 0 9px}
form :deep(.el-radio-button:last-child .el-radio-button__inner){border-radius:0 9px 9px 0}
form :deep(.el-input__wrapper),form :deep(.el-select__wrapper),form :deep(.el-textarea__inner){border-radius:9px;min-height:42px}
form :deep(.el-textarea__inner){padding:12px 15px;font-family:var(--dc-mono)}
footer :deep(.el-button){border-radius:8px;padding:0 16px;min-height:36px}
label{display:block;margin:19px 0 7px;font-size:14px;font-weight:650}
.review-scope{margin-top:12px;padding:12px 16px;color:#744705;background:#fff8e9;border-radius:10px;font-size:13px}
.review-scope dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:8px 15px;margin:10px 0 0}
.review-scope dl div{display:flex;gap:9px}
.review-scope dt{font-weight:650;flex:none}
.review-scope dd,.review-scope small{margin:0}
.review-scope small{font-size:12px}
.sql-card{margin-top:16px;background:#152d51;color:#ebf5ff;border-radius:11px;overflow:hidden}
.sql-card header{padding:9px 15px;background:#203e68;font-size:13px}
.sql-card small{margin:0;color:#c3d8fa}
pre,.scroll{overflow:auto}
pre{white-space:pre-wrap;padding:15px 17px;margin:0;line-height:1.8}
.scroll{border:1px solid var(--dc-border);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{padding:10px 13px;text-align:left;vertical-align:top;border-bottom:1px solid #e6eef9}
th{background:#eef5ff;color:#416189;white-space:nowrap}
tbody tr:last-child> *{border-bottom:0}
code,pre{font-family:var(--dc-mono);font-size:13px}
code{color:#265594}
ul,ol{padding-left:20px;margin-top:6px;color:#415b7c;font-size:14px}
li{margin-bottom:6px}
.timeline{border-left:1px solid #c9daf2;list-style:none;padding-left:15px;margin-left:6px}
.timeline li{position:relative;margin-bottom:11px;font-size:13px}
.timeline li:before{content:'';position:absolute;left:-19px;top:7px}
.timeline b{margin:0 9px;color:var(--tone)}
.warning{color:#974308;background:#fff8e9;padding:12px 20px;margin:0}
@media(max-width:860px){
  .layout{display:flex;flex-direction:column}
  aside{flex:none;max-height:202px;border-right:0;border-bottom:1px solid var(--dc-border);padding:9px 12px}
  aside header{padding:0 3px 7px}.job{padding:7px 10px;gap:3px}
  .workspace{flex:1;padding:15px 14px 25px}.workspace-head{padding:10px 14px}.workspace-head p{display:none}.job-filters{margin-bottom:5px}
  .workspace h3{font-size:18px}.workspace-icon{display:none}.workspace-head h2{font-size:15px}
  .workspace-head :deep(.el-button){padding:0 10px;min-height:32px}
}
</style>
