<template>
  <el-dialog :model-value="true" width="min(940px,96vw)" :title="title" :close-on-click-modal="false"
    :close-on-press-escape="!saving" :show-close="!saving" @close="emit('cancel')">
    <form @submit.prevent="save">
      <p class="instruction">只填写授权元数据与制度依据。禁止填入业务明细、个人信息或数据库凭据。</p>
      <fieldset :disabled="saving">
        <legend>报表与表项</legend>
        <p v-if="base">沿用稳定表项编号。调整表样或行列位置时，仅修改对应字段。</p>
        <div class="fields">
          <label v-for="field in identity" :key="field.key">{{ field.label }}
            <input v-model.trim="draft[field.key]" required :maxlength="field.max"
              :disabled="!!base && isCode(field.key)" :pattern="isCode(field.key) ? '[A-Za-z0-9_.\\-]+' : undefined"
              :placeholder="isCode(field.key) ? '英文字母、数字、下划线、点或短横线' : field.example"/>
          </label>
          <label>表项别名（随版本审批）<input v-model.trim="draft.approvedAlias" maxlength="128"></label>
          <label>生效日期<input type="date" v-model="draft.validFrom" required></label>
          <label>结束日期（可选，不含当日）<input type="date" v-model="draft.validTo"></label>
          <label class="wide">前序表项 ID（拆分、合并时填写）
            <input v-model="predecessors" placeholder="输入本部门前序表项的稳定 ID，多个 ID 用逗号分隔"/>
          </label>
        </div>
      </fieldset>
      <fieldset :disabled="saving">
        <legend>业务定义</legend>
        <div class="fields">
          <label class="wide">指标定义<textarea v-model.trim="draft.definition" required maxlength="4000"></textarea></label>
          <label>地区归属<input v-model.trim="draft.geography" required maxlength="160" placeholder="例如机构所在地"/></label>
          <label>统计单位<input v-model.trim="draft.unit" required maxlength="64"/></label>
          <label>统计粒度<input v-model.trim="draft.grain" required maxlength="160" placeholder="例如地区 × 期末"/></label>
          <label>聚合方式<input v-model.trim="draft.aggregation" required maxlength="512" placeholder="说明汇总顺序、可加性"/></label>
          <label v-for="field in options" :key="field.key">{{ field.label }}（可选）
            <textarea v-model.trim="draft[field.key]" :maxlength="field.max"></textarea>
          </label>
        </div>
      </fieldset>
      <fieldset :disabled="saving">
        <legend>实现字段与制度依据</legend>
        <div class="search">
          <input aria-label="检索绑定表" v-model="query" maxlength="128" placeholder="查找已授权的数据表" @keydown.enter.prevent="searchAssets()"/>
          <el-button type="primary" plain :loading="searching" @click="searchAssets()">检索数据表</el-button>
          <el-button :disabled="!offset || searching" @click="getAssets(offset-50)">上页</el-button>
          <el-button :disabled="assets.length < 50 || searching" @click="getAssets(offset+50)">下页</el-button>
        </div>
        <div class="fields">
          <label>来源表
            <select v-model="draft.datasetId" required @change="loadColumns(true)">
              <option value="">{{ searching ? '正在读取' : assets.length ? '请选择授权来源表' : '未找到授权来源表' }}</option>
              <option v-if="draft.datasetId && !assets.some(asset=>asset.id===draft.datasetId)" :value="draft.datasetId">
                {{ selectedTable }}
              </option>
              <option v-for="asset in assets" :key="asset.id" :value="asset.id">{{ asset.name }} · {{ asset.tableName }}</option>
            </select>
          </label>
          <label>来源字段
            <select v-model="draft.columnName" :disabled="!draft.datasetId || loadingColumns" required>
              <option value="">{{ loadingColumns ? '正在读取' : '请选择实现字段' }}</option>
              <option v-for="col in columns" :key="col.columnName" :value="col.columnName">
                {{ col.columnName }} {{ col.cnName || '' }}
              </option>
            </select>
          </label>
          <el-button v-if="draft.datasetId && !columns.length && !loadingColumns" @click="loadColumns()">重新获取字段</el-button>
          <label class="wide">依据文件<input v-model.trim="draft.sourceTitle" required maxlength="300" placeholder="文件名称及版本号"/></label>
          <label class="wide">条款和定位<textarea v-model.trim="draft.sourceClause" required maxlength="4000" placeholder="注明条款编号与原文依据"></textarea></label>
        </div>
      </fieldset>
      <div class="actions">
        <el-alert v-if="error" :title="error" type="error" :closable="false"/>
        <el-button :disabled="saving" @click="emit('cancel')">取消</el-button>
        <el-button native-type="submit" type="primary" :loading="saving" :disabled="loadingColumns || !draft.columnName">保存口径草稿</el-button>
      </div>
    </form>
  </el-dialog>
</template>
<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { scopedKnowledgeApi as knowledge } from '@/api/client'
import { reportAdmin as api, isUnavailable, reportError, today, type ReportDraft, type AdminReport } from '@/api/scopedReports'

const props = defineProps<{department: string; base?: AdminReport; edit: boolean}>()
const emit = defineEmits<{ cancel: []; saved: [row: AdminReport]; unavailable: [] }>()
const base = props.base
const title = props.edit ? '编辑口径草稿' : base ? '编制新版本' : '新增报送表项'
const draft = reactive<ReportDraft>({
  departmentId: props.department, topic: base?.topic || '', reportCode: base?.reportCode || '',
  reportName: base?.reportName || '', formVersion: base?.formVersion || '', itemCode: base?.itemCode || '',
  position: base?.position || '', approvedAlias:base?.approvedAlias || '', name: base?.name || '', definition: base?.definition || '',
  geography: base?.geography || '', unit: base?.unit || '', grain: base?.grain || '', aggregation: base?.aggregation || '',
  filters: base?.filters || '', nullPolicy: base?.nullPolicy || '', joinContract: base?.joinContract || '',
  reconciliation: base?.reconciliation || '', sourceTitle: base?.sourceTitle || '', sourceClause: base?.sourceClause || '',
  datasetId: base?.datasetId || '', columnName: base?.columnName || '',
  validFrom: props.edit && base ? base.validFrom : base ? '' : today(),
  validTo: props.edit && base ? base.validTo : null,
})
const predecessors = ref(base?.predecessorIds?.join(', ') || '')
const identity = [
  { key: 'topic', label: '报送专题', max: 128, example: '例如金融统计' },
  { key: 'reportName', label: '报表名称', max: 160, example: '' },
  { key: 'reportCode', label: '报表编号', max: 64, example: '' },
  { key: 'formVersion', label: '表样版本', max: 64, example: '' },
  { key: 'itemCode', label: '表项编号', max: 64, example: '' },
  { key: 'position', label: '行列位置', max: 64, example: '例如 B12' },
  { key: 'name', label: '表项名称', max: 160, example: '' },
] as const
function isCode(key: string) { return key === 'itemCode' || key === 'reportCode' }
const options = [
  { key: 'filters', label: '过滤条件', max: 2000 }, { key: 'nullPolicy', label: '空值处理', max: 512 },
  { key: 'joinContract', label: '关联约束', max: 2000 }, { key: 'reconciliation', label: '勾稽关系', max: 2000 },
] as const

const assets = ref<Awaited<ReturnType<typeof knowledge.assets>>>([])
const columns = ref<Awaited<ReturnType<typeof api.columns>>>([])
const selectedTable = ref(base?.tableName || '')
const query = ref(''), offset = ref(0), applied = ref(''), error = ref('')
const searching = ref(false), loadingColumns = ref(false), saving = ref(false)
let assetSeq = 0, columnSeq = 0, closed = false
function failure(cause: unknown) {
  if (closed) return
  if (isUnavailable(cause)) emit('unavailable')
  else error.value = reportError(cause)
}
function searchAssets() { applied.value = query.value.trim(); void getAssets(0) }
async function getAssets(start: number) {
  const id = ++assetSeq
  searching.value = true
  error.value = ''
  try {
    const response = await knowledge.assets(props.department, applied.value, start)
    if (id !== assetSeq) return
    assets.value = response
    offset.value = start
  } catch (cause) {
    if (id === assetSeq) failure(cause)
  } finally {
    if (id === assetSeq) searching.value = false
  }
}
async function loadColumns(reset = false) {
  const id = ++columnSeq
  if (reset) {
    draft.columnName = ''
    selectedTable.value = assets.value.find(a => a.id === draft.datasetId)?.tableName || ''
  }
  columns.value = []
  loadingColumns.value = !!draft.datasetId
  if (!draft.datasetId) return
  error.value = ''
  try {
    const result = await api.columns(props.department, draft.datasetId)
    if (id !== columnSeq) return
    columns.value = result
    if (!result.some(col => col.columnName === draft.columnName)) draft.columnName = ''
  } catch (cause) {
    if (id === columnSeq) {
      draft.columnName = ''
      failure(cause)
    }
  } finally {
    if (id === columnSeq) loadingColumns.value = false
  }
}
async function save() {
  if (saving.value || loadingColumns.value || !draft.columnName) return
  if (draft.validTo && draft.validTo <= draft.validFrom) {
    error.value = '结束日期必须晚于生效日期。'
    return
  }
  const body = {
    ...draft, validTo: draft.validTo || null,
    predecessorIds: predecessors.value.split(/[,，]/).map(v => v.trim()).filter(Boolean),
  }
  saving.value = true
  error.value = ''
  try {
    const row = props.edit && base ? await api.edit(body, base.versionId, base.revision)
      : await api.create(body, base?.versionId)
    if (!closed) emit('saved', row)
  } catch (cause) { failure(cause) }
  finally { saving.value = false }
}
onMounted(() => {
  searchAssets()
  if (draft.datasetId) void loadColumns()
})
onBeforeUnmount(() => { closed = true; ++assetSeq; ++columnSeq })
</script>
<style scoped>
.instruction { color: var(--dc-text-2); margin-top: 0 }
fieldset { border: 1px solid var(--dc-border); border-radius: 10px; margin: 14px 0; padding: 12px 16px 18px; min-width: 0 }
legend { font-size: 16px; color: var(--dc-primary-strong); padding: 0 8px; font-weight: 650 }
.fields { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 12px 18px }
.wide { grid-column: 1 / -1 }
label { display: grid; gap: 5px; font-size: 13px; color: var(--dc-text-2) }
input, select, textarea { min-width: 0; width: 100%; border: 1px solid var(--dc-border-strong); border-radius: 7px; color: var(--dc-text); padding: 8px 10px; font: inherit; font-size: 14px; background: white }
textarea { min-height: 72px; resize: vertical }
input:disabled,select:disabled { background: var(--dc-bg) }
.search, .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px }
.search { margin: 8px 0 12px }
.search input { flex: 1 1 200px }
.actions { position: sticky; bottom: 0; padding: 12px 0 0; border-top: 1px solid var(--dc-border); background: white; justify-content: flex-end }
.el-button + .el-button { margin-left: 0 }
@media (max-width: 660px) { .fields { grid-template-columns: minmax(0,1fr) } }
</style>
