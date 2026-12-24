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
      <el-table-column label="状态" width="100"><template #default="{ row }">{{ stages[row.stage] || (row.status === 'OPEN' ? '待处理' : '已解决') }}</template></el-table-column>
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
          原编制人 {{ row.authorId }} · 经办人 {{ row.handlerId ?? row.authorId }} · 审核人 {{ row.reviewerId ?? '—' }} · 发布人 {{ row.publisherId ?? '—' }}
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
            {{ new Date(decision.recordedAt).toLocaleString('zh-CN') }}　账户 {{ decision.actorId }}　{{ verbs[decision.action] || decision.action }}<span v-if="decision.action === 'transfer'">　经办人 {{ decision.fromId }} → {{ decision.toId }}</span>　{{ decision.note }}
          </p>
        </details>
        <el-input v-if="reviewable || withdrawable" v-model="note" type="textarea" maxlength="2000" show-word-limit
          :placeholder="reviewable ? '审核意见（至少 5 字）' : '撤回原因（至少 5 字）'"/>
        <div class="bar">
          <el-button v-if="transferable" :disabled="busy" @click="beginAssignment('transfer')">转派经办人</el-button>
          <el-button v-if="editable" :disabled="busy" @click="editor={base:row,edit:true}">编辑草稿</el-button>
          <el-button v-if="editable && row.status==='DRAFT'" type="primary" :disabled="busy" @click="transition('submit')">送审</el-button>
          <template v-if="reviewable">
            <el-button v-if="row.status==='PENDING_REVIEW'" type="primary" :disabled="busy || !hasNote" @click="transition('approve')">审核通过</el-button>
            <el-button :disabled="busy || !hasNote" @click="transition('reject')">退回</el-button>
          </template>
          <el-button v-if="row.status==='APPROVED' && can('publish') && independent && userId!==row.reviewerId"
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
        <div v-if="ticket.events?.length" class="case-history">
          <h4>处理记录</h4>
          <article v-for="event in ticket.events" :key="event.revision">
            <strong>{{ stages[event.action] }}</strong> · 账户 {{ event.actorId }} · {{ new Date(event.recordedAt).toLocaleString('zh-CN') }}
            <p>{{ event.note }}</p>
            <p v-if="event.clause">适用条款　{{ event.clause }}</p>
            <p v-if="event.review">复核意见　{{ event.review }}</p>
            <small v-if="event.dueDate">转至账户 {{ event.recipientId }} · 核定期限 {{ event.dueDate }}</small>
            <small v-if="event.resolvedVersionId">修订版本 {{ event.resolvedVersionId }}</small>
          </article>
        </div>
        <p v-else-if="ticket.resolution">解决说明　{{ ticket.resolution }} <span v-if="ticket.resolvedVersionId"> · 修订版本 {{ ticket.resolvedVersionId }}</span></p>
        <div v-if="dispatchable" class="bar">
          <el-button :disabled="busy" @click="beginAssignment('escalate')">转交核定</el-button>
          <small>转办后仍为未解决，仅被指定的核定人能结单。处理记录将通知原反馈人。</small>
        </div>
        <p v-if="ticket.status==='OPEN' && ticket.reporterId===userId">此反馈由本人提交，请交由其他授权人员处理。</p>
        <template v-if="canDecide">
          <template v-if="candidate">
            <p>已找到覆盖该统计日的更新版本，请核对后再结单。</p>
            <ReportFacts :row="candidate"/>
            <el-input v-model="note" type="textarea" maxlength="2000" placeholder="解决说明（至少 5 字）"/>
            <el-button type="primary" :disabled="busy || !hasNote" @click="resolve">确认解决</el-button>
          </template>
          <template v-else-if="current && !busy && !purpose">
            <h4>当期依据 · v{{ current.version }}</h4>
            <ReportFacts :row="current"/>
            <p>没有覆盖该统计日的新版本。确需更正时请转交核定，禁止直接改写历史。确认无需修订后可说明结案。</p>
            <div class="case-form">
              <label>核定理由<textarea v-model.trim="reason" maxlength="2000" placeholder="为何沿用当期口径（至少 5 字）"/></label>
              <label>适用条款<textarea v-model.trim="clause" maxlength="2000" placeholder="文件名及对应条款（至少 2 字）"/></label>
              <label>复核意见<textarea v-model.trim="review" maxlength="2000" placeholder="对照结论及反馈说明（至少 5 字）"/></label>
              <el-button type="primary" :disabled="busy || reason.length<5 || clause.length<2 || review.length<5"
                @click="explainCase">无需修订，说明结案</el-button>
            </div>
          </template>
        </template>
      </template>
      <div v-if="purpose" class="case-form">
        <h4>{{ purpose==='transfer' ? '转派草稿或退回稿' : '转交本部门核定人' }}</h4>
        <p v-if="purpose==='transfer'">保留原始编制人和审批历史。转派后由新经办人修改或送审。</p>
        <label>接收人<select v-model="recipient">
          <option :value="null" disabled>请选择本部门接收人</option>
          <option v-for="person in recipients" :key="person.id" :value="person.id">{{ person.name }} · 账户 {{ person.id }}</option>
        </select></label>
        <small v-if="!busy && !recipients.length">暂无其他符合条件的接收人，请先核对该部门的浏览和{{ purpose==='transfer' ? '编制' : '发布' }}权限。</small>
        <label v-if="purpose==='escalate'">核定期限<input type="date" v-model="dueDate"></label>
        <label>交接理由<textarea v-model.trim="dispatchNote" maxlength="2000" placeholder="填写交接原因（至少 5 字）"/></label>
        <div class="bar">
          <el-button type="primary" :disabled="busy || !recipient || dispatchNote.length<5 || (purpose==='escalate' && !dueDate)" @click="assignCase">确认交接</el-button>
          <el-button :disabled="busy" @click="purpose=undefined">取消交接</el-button>
        </div>
      </div>
    </section>
    <ReportEditor v-if="editor" :department="department" v-bind="editor" @cancel="editor=undefined"
      @saved="saved" @unavailable="emit('unavailable')"/>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { reportAdmin as api, isUnavailable, reportError, type AdminReport, type Report, type Action } from '@/api/scopedReports'
import ReportFacts from '@/components/reports/ReportFacts.vue'
import ReportEditor from './ReportEditor.vue'
import { assign, eligible, explain, type ManagedIssue, type Recipient, type RoutedReport,
  type HandoverDecision, type Purpose } from '../reportGovernance'

const props = defineProps<{ department: string; userId: number; actions: string[] }>()
const emit = defineEmits<{ unavailable: [] }>()
const statuses: Record<string,string> = {
  DRAFT: '草稿', PENDING_REVIEW: '待审核', APPROVED: '待发布', REJECTED: '已退回',
  PUBLISHED: '已发布', SUPERSEDED: '已替代', WITHDRAWN: '已撤回',
}
const stages: Record<string,string> = {
  OPEN:'待处理', ESCALATED:'已转核定', OBJECTED:'异议待复核', EXPLAINED:'说明结案', CORRECTED:'已更正',
}
const verbs: Record<string,string> = {
  transfer:'转派',
  create:'创建', edit:'编辑', submit:'送审', approve:'审核通过', reject:'退回', publish:'发布', withdraw:'紧急撤回',
}
const labels: Record<string,string> = {
  topic:'专题', reportName:'报表名称', formVersion:'表样版本', position:'行列位置', name:'表项名称',
  approvedAlias:'核准别名', definition:'定义', geography:'归属口径', unit:'单位', grain:'粒度', aggregation:'聚合方式', filters:'过滤条件',
  nullPolicy:'空值处理', joinContract:'关联约束', reconciliation:'勾稽关系', sourceTitle:'依据文件',
  sourceClause:'条款', datasetId:'来源表', columnName:'来源字段', validFrom:'起始日', validTo:'结束日',
  standardNo:'标准编号', codeTableNo:'码表编号', predecessorIds:'前序表项',
}
const can = (action: string) => props.actions.includes(action)
const issues = ref(false), busy = ref(false), error = ref(''), success = ref(''), note = ref('')
const editor = ref<{base?: AdminReport; edit:boolean}>()
const row = ref<RoutedReport>(), versions = ref<RoutedReport[]>([]), decisions = ref<HandoverDecision[]>([])
const ticket = ref<ManagedIssue>(), tickets = ref<ManagedIssue[]>([]), current = ref<Report>()
const candidate = computed(() => current.value && ticket.value && current.value.versionId!==(ticket.value.reviewVersionId ?? ticket.value.versionId) &&
  (!ticket.value.version || current.value.version>ticket.value.version) ? current.value : undefined)
const purpose = ref<Purpose>(), recipient = ref<number|null>(null), recipients = ref<Recipient[]>([])
const reason = ref(''), clause = ref(''), review = ref(''), dueDate = ref(''), dispatchNote = ref('')
const latest = computed(() => ticket.value?.events?.slice(-1)[0])
const dispatchable = computed(() => ticket.value?.status==='OPEN' && ticket.value.reporterId!==props.userId &&
  (can('publish') || can('review')))
const canDecide = computed(() => dispatchable.value && can('publish') &&
  (latest.value?.action!=='ESCALATED' || latest.value.recipientId===props.userId))
const independent = computed(() => row.value &&
  !(row.value.contributorIds ?? [row.value.authorId]).includes(props.userId))
const transferable = computed(() => row.value && ['DRAFT','REJECTED'].includes(row.value.status) &&
  independent.value && can('publish'))
const offset = ref(0), next = ref<number|null>(null), total = ref(0), details = ref<HTMLElement>()
const hasNote = computed(() => note.value.trim().length >= 5)
const editable = computed(() => row.value && ['DRAFT','REJECTED'].includes(row.value.status) && can('author') && (row.value.handlerId ?? row.value.authorId)===props.userId)
const reviewable = computed(() => row.value && ['PENDING_REVIEW','APPROVED'].includes(row.value.status) && independent.value && can('review'))
const withdrawable = computed(() => row.value && ['PUBLISHED','SUPERSEDED'].includes(row.value.status) && can('publish'))
let epoch = 0
function clear() {
  row.value = ticket.value = current.value = undefined
  reason.value = clause.value = review.value = dueDate.value = dispatchNote.value = ''
  purpose.value = undefined
  recipient.value = null
  recipients.value = []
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
    if (showIssues) tickets.value = result.data as ManagedIssue[]
    else versions.value = result.data as AdminReport[]
    next.value = result.nextOffset
    total.value = result.total
  } catch (cause) {
    if (id === epoch) failure(cause)
  } finally { if (id === epoch) busy.value = false }
}
function inspect(item: RoutedReport) {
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
async function openTicket(item: ManagedIssue) {
  const id = ++epoch
  clear()
  ticket.value = item
  void nextTick(() => details.value?.focus())
  if (!canDecide.value) return
  busy.value = true
  try {
    const result = await api.detail(item.itemId,item.period)
    if (id === epoch) current.value = result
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
async function beginAssignment(kind:Purpose) {
  if (busy.value) return
  const id = epoch
  purpose.value = kind
  recipients.value = []
  recipient.value = null
  dispatchNote.value = dueDate.value = ''
  busy.value = true
  try {
    const entries = await eligible(props.department, kind)
    if (id !== epoch) return
    const skip = kind==='transfer'
      ? [row.value?.handlerId ?? row.value?.authorId, row.value?.reviewerId]
      : [ticket.value?.reporterId, latest.value?.recipientId]
    recipients.value = entries.filter(entry => !skip.includes(entry.id))
  } catch (cause) { if (id===epoch) failure(cause) }
  finally { if (id===epoch) busy.value = false }
}
function assignCase() {
  const kind=purpose.value, target=recipient.value, note=dispatchNote.value, date=dueDate.value
  if (!target || !kind) return
  const key=kind==='transfer' ? row.value?.versionId : ticket.value?.id
  const revision=kind==='transfer' ? row.value?.revision : ticket.value?.revision
  if (!key || !revision) return
  void confirmChange(`确认交由账户 ${target} 处理${kind==='transfer' ? '当前稿件' : '此纠错工单'}？`,
    () => assign(kind,key,revision,target,note,date))
}
function explainCase() {
  const item=ticket.value, memo=reason.value, basis=clause.value, result=review.value
  if (!item || !canDecide.value || current.value?.versionId!==(item.reviewVersionId ?? item.versionId)) return
  void confirmChange(`确认无需修订 ${item.period} 的依据？将通知反馈人，未发布新版本。`,
    () => explain(item.id,item.revision,memo,basis,result))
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
.case-form,.case-history { margin:16px 0; padding:16px 20px; background:var(--dc-surface-soft); border-radius:12px }
.case-form h4,.case-history h4 { margin:0 0 12px }
.case-history article { border-top:1px solid var(--dc-border); padding:12px 0; font-size:14px }
.case-history p { margin:6px 0; white-space:pre-wrap }
.case-form label { display:grid; gap:6px; margin-bottom:12px; font-size:14px }
.case-form :is(select,input,textarea) { border:1px solid var(--dc-border); padding:8px 12px; border-radius:8px; background:#fff; font:inherit; width:100%; max-width:650px }
.case-form textarea { min-height:62px; resize:vertical }
</style>
