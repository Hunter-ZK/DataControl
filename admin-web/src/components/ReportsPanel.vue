<template>
  <div class="reports">
    <div class="bar">
      <el-button :aria-pressed="!issues" :type="issues ? 'default' : 'primary'" plain @click="load(false)">版本管理</el-button>
      <el-button :aria-pressed="issues" :type="issues ? 'primary' : 'default'" plain @click="load(true)">纠错工单</el-button>
      <span>共 {{ total }} 条</span>
      <el-button v-if="!issues && can('author')" class="add" type="primary" :disabled="busy" @click="editor={edit:false}">新增报送表项</el-button>
    </div>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <el-alert v-if="success" type="success" :title="success" @close="success=''"/>
    <el-table v-if="!issues" v-loading="busy" :data="versions" empty-text="暂无报送口径" row-key="versionId">
      <el-table-column label="表项" min-width="175">
        <template #default="{row}"><strong>{{ row.name }}</strong><small>{{ row.reportCode }} · {{ row.itemCode }} · v{{ row.version }}</small></template>
      </el-table-column>
      <el-table-column label="专题与报表" min-width="150">
        <template #default="{row}">{{ row.topic }}<small>{{ row.reportName }} · {{ row.position }}</small></template>
      </el-table-column>
      <el-table-column prop="validFrom" label="生效日期" width="124"/>
      <el-table-column label="状态" width="110"><template #default="{row}">{{ statuses[row.status] }}</template></el-table-column>
      <el-table-column width="100" label="操作"><template #default="{row}">
        <el-button link type="primary" :disabled="busy" @click="inspect(row)">查看版本</el-button>
      </template></el-table-column>
    </el-table>
    <el-table v-else v-loading="busy" :data="tickets" empty-text="暂无报送纠错工单" row-key="id">
      <el-table-column prop="name" label="表项" min-width="150"/>
      <el-table-column prop="period" label="统计日" width="124"/>
      <el-table-column prop="reason" label="纠错说明" min-width="175" show-overflow-tooltip/>
      <el-table-column label="状态" width="100"><template #default="{ row }">{{ row.status === 'OPEN' ? '待处理' : '已解决' }}</template></el-table-column>
      <el-table-column width="100" label="操作"><template #default="{row}">
        <el-button link type="primary" :disabled="busy" @click="openTicket(row)">查看工单</el-button>
      </template></el-table-column>
    </el-table>
    <div class="bar">
      <el-button :disabled="!offset || busy" @click="load(issues, Math.max(offset-30,0))">上一页</el-button>
      <el-button :disabled="next == null || busy" @click="next != null && load(issues,next)">下一页</el-button>
    </div>

    <section :key="row?.versionId || ticket?.id" ref="details" v-if="row || ticket" tabindex="-1">
      <template v-if="row">
        <div class="bar">
          <el-tag>{{ statuses[row.status] }}</el-tag>
          编制人 {{ row.authorId }} · 审核人 {{ row.reviewerId ?? '—' }} · 发布人 {{ row.publisherId ?? '—' }}
        </div>
        <ReportFacts :row="row"/>
        <small>表项 ID　{{ row.itemId }}　版本 ID　{{ row.versionId }}</small>
        <p v-if="row.predecessorIds?.length">前序表项　{{ row.predecessorIds.join('、') }}</p>
        <p v-if="row.reviewNote">审核意见　{{ row.reviewNote }}</p>
        <p v-if="row.withdrawalNote">撤回原因　{{ row.withdrawalNote }}</p>
        <template v-if="Object.keys(row.changes).length">
          <h3>相较上一版的调整</h3>
          <table>
            <thead><tr><th>字段</th><th>原值</th><th>新值</th></tr></thead>
            <tbody><tr v-for="(pair, key) in row.changes" :key="key">
              <td>{{ labels[key] || key }}</td><td>{{ pair[0] || '—' }}</td><td>{{ pair[1] || '—' }}</td>
            </tr></tbody>
          </table>
        </template>
        <details @toggle="history"><summary>审批记录</summary>
          <p v-for="decision in decisions" :key="decision.revision">
            {{ new Date(decision.recordedAt).toLocaleString('zh-CN') }}　账户 {{ decision.actorId }}　{{ verbs[decision.action] || decision.action }}　{{ decision.note }}
          </p>
        </details>
        <el-input v-if="reviewable || withdrawable" v-model="note" type="textarea" maxlength="2000" show-word-limit
          :placeholder="reviewable ? '审核意见（至少 5 字）' : '撤回原因（至少 5 字）'"/>
        <div class="bar">
          <el-button v-if="editable" :disabled="busy" @click="editor={base:row,edit:true}">编辑草稿</el-button>
          <el-button v-if="editable && row.status==='DRAFT'" type="primary" :disabled="busy" @click="transition('submit')">送审</el-button>
          <template v-if="reviewable">
            <el-button v-if="row.status==='PENDING_REVIEW'" type="primary" :disabled="busy || !hasNote" @click="transition('approve')">审核通过</el-button>
            <el-button :disabled="busy || !hasNote" @click="transition('reject')">退回</el-button>
          </template>
          <el-button v-if="row.status==='APPROVED' && can('publish') && userId!==row.authorId && userId!==row.reviewerId"
            type="primary" :disabled="busy" @click="transition('publish')">发布</el-button>
          <el-button v-if="['PUBLISHED','WITHDRAWN'].includes(row.status) && can('author')" type="primary"
            :disabled="busy" @click="editor={base:row,edit:false}">编制新版本</el-button>
          <el-button v-if="withdrawable" type="danger" :disabled="busy || !hasNote" @click="transition('withdraw')">紧急撤回</el-button>
        </div>
      </template>
      <template v-if="ticket">
        <h3>{{ ticket.name }} · {{ ticket.period }}</h3>
        <p>纠错说明　{{ ticket.reason }}</p>
        <small>工单号 {{ ticket.id }} · 原版本 {{ ticket.versionId }}</small>
        <p v-if="ticket.resolution">解决说明　{{ ticket.resolution }} · 修订版本 {{ ticket.resolvedVersionId }}</p>
        <template v-if="ticket.status === 'OPEN' && can('publish')">
          <template v-if="candidate">
            <p>已找到覆盖该统计日的更新版本，请核对后再结单。</p>
            <ReportFacts :row="candidate"/>
            <el-input v-model="note" type="textarea" maxlength="2000" placeholder="解决说明（至少 5 字）"/>
            <el-button type="primary" :disabled="busy || !hasNote" @click="resolve">确认解决</el-button>
          </template>
          <p v-else-if="!busy">尚未找到可用于解决此工单的修订版。请先完成当期口径修订、审核与发布。</p>
        </template>
      </template>
    </section>
    <ReportEditor v-if="editor" :department="department" v-bind="editor" @cancel="editor=undefined"
      @saved="saved" @unavailable="emit('unavailable')"/>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { reportAdmin as api, isUnavailable, reportError, type AdminReport, type Report, type Issue, type Action, type Decision } from '@/api/scopedReports'
import ReportFacts from '@/components/reports/ReportFacts.vue'
import ReportEditor from './ReportEditor.vue'

const props = defineProps<{ department: string; userId: number; actions: string[] }>()
const emit = defineEmits<{ unavailable: [] }>()
const statuses: Record<string,string> = {
  DRAFT: '草稿', PENDING_REVIEW: '待审核', APPROVED: '待发布', REJECTED: '已退回',
  PUBLISHED: '已发布', SUPERSEDED: '已替代', WITHDRAWN: '已撤回',
}
const verbs: Record<string,string> = {
  create:'创建', edit:'编辑', submit:'送审', approve:'审核通过', reject:'退回', publish:'发布', withdraw:'紧急撤回',
}
const labels: Record<string,string> = {
  topic:'专题', reportName:'报表名称', formVersion:'表样版本', position:'行列位置', name:'表项名称',
  definition:'定义', geography:'归属口径', unit:'单位', grain:'粒度', aggregation:'聚合方式', filters:'过滤条件',
  nullPolicy:'空值处理', joinContract:'关联约束', reconciliation:'勾稽关系', sourceTitle:'依据文件',
  sourceClause:'条款', datasetId:'来源表', columnName:'来源字段', validFrom:'起始日', validTo:'结束日',
  standardNo:'标准编号', codeTableNo:'码表编号', predecessorIds:'前序表项',
}
const can = (action: string) => props.actions.includes(action)
const issues = ref(false), busy = ref(false), error = ref(''), success = ref(''), note = ref('')
const editor = ref<{base?: AdminReport; edit:boolean}>()
const row = ref<AdminReport>(), versions = ref<AdminReport[]>([]), decisions = ref<Decision[]>([])
const ticket = ref<Issue>(), tickets = ref<Issue[]>([]), candidate = ref<Report>()
const offset = ref(0), next = ref<number|null>(null), total = ref(0), details = ref<HTMLElement>()
const hasNote = computed(() => note.value.trim().length >= 5)
const editable = computed(() => row.value && ['DRAFT','REJECTED'].includes(row.value.status) && can('author') && row.value.authorId===props.userId)
const reviewable = computed(() => row.value && ['PENDING_REVIEW','APPROVED'].includes(row.value.status) && row.value.authorId!==props.userId && can('review'))
const withdrawable = computed(() => row.value && ['PUBLISHED','SUPERSEDED'].includes(row.value.status) && can('publish'))
let epoch = 0
function clear() {
  row.value = ticket.value = candidate.value = undefined
  error.value = note.value = ''
  decisions.value = []
}
function failure(cause: unknown) {
  if (isUnavailable(cause)) emit('unavailable')
  else error.value = reportError(cause)
}
async function load(showIssues: boolean, start = 0, message = '') {
  const id = ++epoch
  clear()
  success.value = message
  busy.value = true
  issues.value = showIssues
  versions.value = []
  tickets.value = []
  next.value = null
  offset.value = start
  total.value = 0
  try {
    const result = showIssues ? await api.issues(props.department,start) : await api.versions(props.department,start)
    if (id !== epoch) return
    if (showIssues) tickets.value = result.data as Issue[]
    else versions.value = result.data as AdminReport[]
    next.value = result.nextOffset
    total.value = result.total
  } catch (cause) {
    if (id === epoch) failure(cause)
  } finally { if (id === epoch) busy.value = false }
}
function inspect(item: AdminReport) {
  ++epoch
  clear()
  row.value = item
  void nextTick(() => details.value?.focus())
}
async function history(event: Event) {
  const id = epoch
  if (!row.value || !(event.target as HTMLDetailsElement).open) return
  try {
    const values = await api.decisions(row.value.versionId)
    if (id === epoch) decisions.value = values
  } catch (cause) { if (id === epoch) failure(cause) }
}
async function openTicket(item: Issue) {
  const id = ++epoch
  clear()
  ticket.value = item
  void nextTick(() => details.value?.focus())
  if (item.status !== 'OPEN' || !can('publish')) return
  busy.value = true
  try {
    const current = await api.detail(item.itemId,item.period)
    if (id === epoch && current.versionId !== item.versionId) candidate.value = current
  } catch (cause) { if (id === epoch) failure(cause) }
  finally { if (id === epoch) busy.value = false }
}
async function saved(item: AdminReport) {
  editor.value = undefined
  await load(false,0,'口径草稿已保存')
  const latest = versions.value.find(v => v.versionId === item.versionId)
  if (latest) inspect(latest)
}
async function confirmChange(message: string, change: () => Promise<unknown>) {
  if (busy.value) return
  const id = epoch
  try { await ElMessageBox.confirm(message, '报送口径治理', {confirmButtonText:'确认',cancelButtonText:'取消'}) }
  catch { return }
  if (id !== epoch || busy.value) return
  busy.value = true
  try {
    await change()
    if (id === epoch) await load(issues.value,0,'操作完成，已刷新列表。')
  } catch (cause) {
    if (id === epoch) {
      clear()
      failure(cause)
    }
  } finally { if (id === epoch) busy.value = false }
}
function transition(action: Action) {
  const current = row.value
  if (!current) return
  const reason = note.value.trim()
  void confirmChange(`确认${verbs[action]}「${current.reportCode} · ${current.name}」v${current.version}？`,
    () => api.transition(current.versionId,current.revision,action,reason))
}
function resolve() {
  const item = ticket.value, version = candidate.value
  if (!item || !version) return
  const reason = note.value.trim()
  void confirmChange(`确认以 v${version.version} 解决 ${item.period} 的纠错工单？`,
    () => api.resolve(item.id,item.revision,reason,version.versionId))
}
onMounted(() => load(false))
onBeforeUnmount(() => { ++epoch })
</script>
<style scoped>
.reports { border-top: 1px solid var(--dc-border); overflow-wrap: anywhere }
.bar { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin: 16px 0 }
.bar span, small { font-size: 13px; color: var(--dc-text-2) }
small { display: block }
.bar .el-button + .el-button { margin-left: 0 }
.bar .add { margin-left: auto }
section { border-top: 1px solid var(--dc-border); margin-top: 18px }
section:focus { outline: none }
details { margin: 16px 0 }
summary { cursor: pointer; color: var(--dc-primary-strong) }
table { border-collapse: collapse; table-layout: fixed; width: 100%; font-size: 14px }
th, td { border-bottom: 1px solid var(--dc-border); text-align: left; padding: 8px; white-space: pre-wrap }
th, td:last-child { background: var(--dc-surface-soft) }
p { white-space: pre-wrap }
.el-textarea { margin-bottom: 10px }
</style>
