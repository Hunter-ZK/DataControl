<template>
  <section class="dc-card work" aria-label="我的长任务">
    <header>
      <div>
        <h2>我的长任务</h2>
        <p>仅核对授权元数据和已发布依据。草案由本人复核，不连接业务库或执行 SQL。</p>
      </div>
      <el-button v-if="enabled" :disabled="busy" @click="createView">新建任务</el-button>
    </header>
    <p v-if="error" role="alert" class="warning">{{ error }}
      <el-button link type="primary" :disabled="busy" @click="refresh">刷新任务</el-button>
    </p>
    <div v-if="enabled" class="layout">
      <aside>
        <header><h3>历史任务</h3><el-button link type="primary" :disabled="busy" @click="refresh">刷新</el-button></header>
        <p v-if="!items.length">还没有任务。</p>
        <button v-for="entry in items.slice(0,10)" :key="entry.id" class="job" :disabled="busy"
          :aria-current="entry.id===task?.id ? 'true' : undefined" @click="open(entry.id)">
          <strong>{{ entry.question }}</strong>
          <span>{{ states[entry.status] }} · {{ format(entry.updatedAt) }}</span>
        </button>
        <footer v-if="offset || items.length>10">
          <el-button size="small" :disabled="busy || !offset" @click="history(offset-10)">上一页</el-button>
          <el-button size="small" :disabled="busy || items.length<=10" @click="history(offset+10)">下一页</el-button>
        </footer>
      </aside>
      <div class="workspace">
        <template v-if="task">
          <header>
            <h3>{{ task.question }}</h3>
            <span class="dc-chip" role="status">{{ states[task.status] }}</span>
          </header>
          <p>{{ kinds[task.kind] }} · 第 {{ task.revision }} 版 · 已领取 {{ task.attempt }} 次
            <span v-if="task.period"> · 统计日 {{ task.period }}</span></p>
          <p v-if="task.error" class="warning">{{ task.error }}</p>
          <p v-if="active" role="status">执行器会在后台领取任务，进度自动更新。离开后可从历史任务继续。</p>
          <template v-if="task.result && !editing">
            <h4>核对结论</h4>
            <p class="summary">{{ task.result.summary }}</p>
            <pre v-if="task.result.sql">{{ task.result.sql }}</pre>
            <div v-if="task.result.differences.length" class="scroll">
              <table><thead><tr><th>差异位置</th><th>原查询</th><th>新查询</th></tr></thead>
                <tbody><tr v-for="diff in task.result.differences" :key="diff.stage">
                  <th>{{ diff.stage }}</th><td><code>{{ diff.before }}</code></td><td><code>{{ diff.after }}</code></td>
                </tr></tbody>
              </table>
            </div>
            <h4>字段映射</h4>
            <div class="scroll">
              <table><thead><tr><th>物理字段</th><th>名称</th><th>类型</th><th>单位</th></tr></thead>
                <tbody><tr v-for="field in task.result.mappings" :key="field.field">
                  <td><code>{{ field.field }}</code></td><td>{{ field.name }}</td>
                  <td>{{ field.type }}</td><td>{{ field.unit || '未登记' }}</td>
                </tr></tbody>
              </table>
            </div>
            <h4>复核要点</h4>
            <ol><li v-for="step in task.result.steps" :key="step">{{ step }}</li></ol>
            <h4>依据</h4>
            <ul><li v-for="item in task.result.evidence" :key="item">{{ item }}</li></ul>
          </template>
        </template>

        <form v-if="!task || editing" @submit.prevent="save()">
          <template v-if="!task">
            <el-radio-group v-model="kind" aria-label="任务类型" :disabled="busy">
              <el-radio-button v-for="(label,value) in kinds" :key="value" :value="value">{{ label }}</el-radio-button>
            </el-radio-group>
            <label for="work-purpose">任务名称</label>
            <el-input id="work-purpose" v-model="question" placeholder="例如 核对地区贷款余额字段" :disabled="busy"
              :maxlength="500" />
          </template>
          <template v-if="!task && !linked">
            <label for="work-source">检索授权表</label>
            <el-select id="work-source" :model-value="asset?.assetId" remote filterable :disabled="busy" :loading="searching"
              :remote-method="search" placeholder="按业务名称、表名或字段名检索" @change="choose"
              @visible-change="(show:boolean)=>show && !options.length && search('')">
              <el-option v-for="item in options" :key="item.assetId" :value="item.assetId"
                :label="item.bizName+' · '+item.tableName" :disabled="item.status !== 'ONLINE'"/>
            </el-select>
            <small v-if="more">仅显示前 50 张表，请输入更精确的检索词。</small>
          </template>
          <p v-if="asset"><strong>{{ asset.bizName }}</strong> · <code>{{ asset.tableName }}</code>
            <span v-if="linked"> · 已关联报送表项 · {{ period }}</span>
            <el-button v-if="linked" link type="primary" :disabled="busy" @click="unlink">改用独立选表</el-button>
          </p>
          <template v-if="kind==='extraction'">
            <label for="work-fields">选取物理字段</label>
            <el-select id="work-fields" v-model="fields" multiple filterable :multiple-limit="32"
              :disabled="busy || !asset" placeholder="最多选择 32 个字段">
              <el-option v-for="field in asset?.columns" :key="field.assetId"
                :label="[field.cnName,field.columnName].filter(Boolean).join(' · ')" :value="field.columnName"/>
            </el-select>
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
            <el-button v-if="task && task.status!=='awaiting_input'" :disabled="busy" @click="editing=false">放弃修改</el-button>
          </footer>
        </form>

        <template v-if="task">
          <footer>
            <template v-if="!editing">
              <el-button v-if="task.status==='awaiting_review'" type="primary" :disabled="busy"
                @click="save('approve')">确认已复核</el-button>
              <el-button v-if="['failed','awaiting_review','stale','awaiting_input'].includes(task.status)"
                :disabled="busy" @click="edit">修订输入</el-button>
              <el-button v-if="['failed','stale'].includes(task.status)" :disabled="busy" @click="save('retry')">
                按最新依据重试
              </el-button>
            </template>
            <el-button v-if="active || ['awaiting_review','awaiting_input'].includes(task.status)"
              type="danger" plain :disabled="busy" @click="save('cancel')">取消任务</el-button>
          </footer>
          <h4>任务记录</h4>
          <ol class="timeline">
            <li v-for="event in task.events" :key="event.seq">
              <time :datetime="event.at">{{ format(event.at) }}</time>
              <b>{{ states[event.status] }}</b>{{ event.message }}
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
import { scopedAssetApi, type ScopedDatasetDetail, type ScopedDataset } from '@/api/client'
import { workApi, type WorkAction, type WorkDetail, type WorkSummary, type WorkKind, type WorkState } from '@/api/scopedWork'

const props = defineProps<{ datasetId?: string; columnName?: string; itemId?: string; period?: string }>()
const kinds: Record<WorkKind, string> = { extraction: '取数方案', sql_diff: 'SQL 差异诊断' }
const states: Record<WorkState, string> = {
  queued: '排队中', running: '核对中', awaiting_input: '待补充', awaiting_review: '待本人复核',
  completed: '已复核', failed: '失败', cancelled: '已取消', stale: '需重新核对',
}
const items = ref<WorkSummary[]>([])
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
const before = ref('')
const after = ref('')
const active = computed(() => !!task.value && ['queued','running'].includes(task.value.status))
const valid = computed(() => asset.value && (task.value || question.value.trim().length >= 2)
  && (kind.value === 'extraction' ? (!task.value || fields.value.length > 0) : before.value.trim() && after.value.trim()))
const format = (at: string) => new Date(at).toLocaleString('zh-CN', { hour12: false })
let generation = 0
let query = 0
let timer: number | undefined
let previous: { body: string; key: string } | undefined

function reset() {
  ++query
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
  const rows = await workApi.list(at)
  if (ticket!==generation) return
  items.value = rows
  enabled.value = true
  offset.value = at
}
function history(at: number) {
  return run(ticket => page(at,ticket))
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
    const found = await scopedAssetApi.list(term.slice(0,128), 0)
    if (request!==query) return
    options.value = found.rows
    more.value = found.nextOffset !== null
  } catch (e) {
    if (request===query) issue(e)
  } finally {
    if (request===query) searching.value = false
  }
}
async function loadAsset(id: string, ticket: number) {
  const detail = await scopedAssetApi.detail(id)
  if (ticket!==generation) return
  asset.value = detail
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
function createView() {
  reset()
  return run(async ticket => {
    await page(0,ticket)
    if (ticket!==generation || !props.datasetId) return
    await loadAsset(props.datasetId,ticket)
    if (ticket!==generation) return
    linked.value = !!(props.itemId && props.period)
    if (props.columnName) fields.value = [props.columnName]
    if (linked.value) question.value = props.period + ' ' + (asset.value?.bizName || '表项') + '取数方案'
  })
}
function show(row: WorkDetail) {
  task.value = row
  editing.value = false
  linked.value = false
  items.value = items.value.map(item => item.id===row.id ? row : item)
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
function save(action?: WorkAction) {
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

watch(() => [props.datasetId,props.columnName,props.itemId,props.period], createView, { immediate:true })
onBeforeUnmount(() => {
  ++generation
  ++query
  window.clearTimeout(timer)
})
</script>

<style scoped>
.work { padding: 20px; margin-top: 18px; overflow-wrap: anywhere; }
h2, h3, p { margin: 0; }
h2 { font-size: 18px; }
h3, h4 { font-size: 15px; }
h4 { margin: 18px 0 6px; }
p, small, time, .job span { color: var(--dc-text-2); }
p, small { display: block; margin-top: 6px; }
header, footer { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
header { justify-content: space-between; }
footer { margin-top: 16px; }
footer :deep(.el-button) { margin-left: 0; }
.layout { margin-top: 18px; display: grid; grid-template-columns: minmax(185px,26%) minmax(0,1fr); gap: 20px; }
aside { border-right: 1px solid var(--dc-border); padding-right: 18px; }
.job { display: grid; width: 100%; text-align: left; gap: 4px; cursor: pointer; background: transparent;
  border: none; color: inherit; border-radius: 8px; padding: 10px; margin: 6px 0; }
.job strong { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; min-width: 0; }
.job span, time { font-size: 12px; }
.job:hover, .job[aria-current=true], .summary { background: var(--dc-primary-soft); color: var(--dc-primary-strong); }
.summary { padding: 12px; border-radius: 8px; }
label { display: block; margin: 15px 0 6px; font-weight: 600; }
pre, .scroll { overflow: auto; }
pre { white-space: pre-wrap; background: var(--dc-bg); padding: 12px; border-radius: 8px; }
table { border-collapse: collapse; width: 100%; }
th, td { padding: 8px; text-align: left; vertical-align: top; border-bottom: 1px solid var(--dc-border); }
th { background: var(--dc-bg); white-space: nowrap; }
code, pre { font-family: var(--dc-mono); font-size: 13px; }
ul, ol { padding-left: 20px; margin-top: 6px; }
li { margin-bottom: 6px; }
.timeline { border-left: 2px solid var(--dc-border); list-style: none; padding-left: 12px; }
.timeline b { margin: 0 9px; }
.warning { color: #974308; }
@media(max-width: 760px) {
  .layout { grid-template-columns: minmax(0,1fr); }
  aside { grid-row: 2; border: none; padding: 0; }
  .work { padding: 14px; }
}
</style>
