<template>
  <section class="sql-list" aria-label="常用 SQL 模板">
    <p v-if="readOnly" class="dc-empty">历史查证仅供只读复核，无法生成或导出当前表的 SQL 草案。</p>
    <template v-else>
      <header class="sql-head">
        <div><strong>MaxCompute</strong> 只读 SQL 草案，不连接生产库，不执行查询</div>
        <div class="period">
        <span v-for="c in bindings" :key="c.assetId"><code>{{c.columnName}}</code> · {{usageLabels(c).join(' · ')}}</span>
        <span v-if="row.queryProfile?.partitionDayOffset">分区相对统计日偏移 {{row.queryProfile.partitionDayOffset}} 天</span>
        <span v-if="bindings.some(c=>c.dateFormat==='YYYYMM'&&c.isBusinessDate)">统计日期只限定到月</span>
        <span v-if="row.queryProfile?.partitionState==='none'">无物理分区</span>
        <span v-if="row.queryProfile?.state==='demo'">合成字典</span>
        <span v-if="row.queryProfile?.state==='approved'">已核准 v{{row.queryProfile.version}} · {{row.queryProfile.validFrom}} 起{{row.queryProfile.validTo?'，至 '+row.queryProfile.validTo+' 前':''}}</span>
        <span v-if="row.queryProfile?.requiredPartition">必选分区</span>
        </div>
      </header>
      <div class="work">
        <div class="options">
          <section>
            <h3>查询模板</h3>
            <div class="templates" role="group" aria-label="选择 SQL 模板">
              <button v-for="item in templates" :key="item.kind" :aria-pressed="kind===item.kind"
                :aria-label="item.name" :disabled="busy" type="button" @click="kind=item.kind">
                <b>{{item.name}}</b><small>{{item.desc}}</small>
              </button>
            </div>
          </section>
          <label v-if="bindings.length" class="date">统计日期
            <input v-model.trim="day" type="text" inputmode="numeric" aria-label="统计日" maxlength="10"
              :aria-invalid="!!day && !normalized" placeholder="YYYYMMDD（例如 20261130）" :disabled="busy"/>
          </label>
          <div class="controls">
            <label v-if="filterable.length>40">查找附加筛选字段
              <input v-model.trim="filterTerm" :disabled="busy" type="search" aria-label="查找附加筛选字段" placeholder="按中英文名查找，显示前 40 项"/>
            </label>
            <label>附加筛选字段
              <select v-model="extra" aria-label="附加筛选字段" :disabled="busy" @change="predicate='notNull'">
                <option value="">不限定</option>
                <option v-for="col in filterChoices" :key="col.assetId" :value="col.assetId">{{col.cnName}} · {{col.columnName}}</option>
              </select>
            </label>
            <label>筛选条件
              <select v-model="predicate" :disabled="busy || !extra" aria-label="筛选条件">
                <option v-if="!extra" value="notNull">选择字段后设置</option>
                <template v-else><option v-for="item in conditionsFor(columns.find(c=>c.assetId===extra))" :key="item.id" :value="item.id">{{item.name}}</option></template>
              </select>
            </label>
          </div>
          <SqlFieldPicker :key="row.assetId+(kind==='aggregate'?'_stats':'')" v-model="chosen" :aggregate="kind==='aggregate'" :columns="kind==='aggregate'?candidates:columns" :disabled="busy"/>
          <p v-if="excluded.length" class="warn">列名暂不支持，已排除 {{excluded.length}} 列 · {{excluded.map(c=>c.columnName).join('、')}}</p>
        </div>
        <div class="output">
        <div class="draft">
          <div class="actions">
            <b>{{row.tableName.toLowerCase()}} · {{active.name}}</b>
            <button type="button" :disabled="!ready" @click="deliver('copy')"><Copy :size="14"/>复制 SQL</button>
            <button type="button" :disabled="!ready" @click="deliver('file')"><Download :size="14"/>下载 SQL</button>
          </div>
          <p v-if="draft.error || binding.warning" class="warn" role="alert">{{draft.error || binding.warning}}</p>
          <pre v-if="draft.text" tabindex="0" aria-label="SQL 草案预览"><code><span v-for="(piece,index) in sqlParts" :key="index" :class="piece.tone">{{piece.text}}</span></code></pre>
          <p v-if="feedback" role="status" class="feedback">{{feedback}}</p>
          </div>
          <p class="notice">{{active.hint}}</p>
          <template v-if="kind==='aggregate'">
            <p v-if="!stats.length" class="warn">此表尚未登记聚合口径。</p>
            <p v-else-if="stats.length>8">已登记 {{stats.length}} 项聚合，可在字段列表中搜索。</p>
            <p class="metric" v-for="c in stats.length>8?[]:stats" :key="c.assetId">
              <code>{{c.columnName}}</code> · {{aggregation[c.fieldInfo!.aggregation!]}}
              <span v-if="c.fieldInfo?.weight"> · 权重 {{columns.find(w=>w.assetId===c.fieldInfo?.weight)?.columnName}}</span>
            </p>
          </template>
        </div>
      </div>
      <slot name="associations" :day="normalized"/>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Copy, Download } from 'lucide-vue-next'
import type { ScopedDatasetDetail } from '@/api/client'
import { aggregateCandidate, conditionsFor, scopedSqlDraft, type Predicate, type ScopedDraftKind } from '@/utils/scopedSqlDraft'
import { dateBindings, legacyName, normalizeDay, usageLabels } from '@/utils/fieldUsage'
import SqlFieldPicker from './SqlFieldPicker.vue'

const props = defineProps<{row: ScopedDatasetDetail; period?: string; readOnly?: boolean; validate?: () => Promise<boolean>}>()
const templates = [
  { kind: 'fields', desc:'按选定字段与统计日生成明细查询', name: '字段查询', hint: '按字段在表中的顺序生成查询草案。可选取本次核对所需的字段。' },
  { kind:'aggregate', desc:'按登记口径求和、加权或去重', name:'聚合统计', hint:'按勾选的维度和码值分组，必需分组自动保留。加权仅计入指标非空、权重大于零的记录，无有效权重返回 NULL。分组去重人数不能跨组累加。' },
  { kind: 'missing', desc:'统计各选定字段的空值行数', name: '空值检查', hint: '逐列统计 NULL 数量。没有记录时返回 NULL，空字符串和数字 0 均按非空处理。' },
  { kind: 'duplicates', desc:'按选定字段组合检查重复记录', name: '重复组合检查', hint: '按所选字段组合分组，仅列出重复组合。请先确认业务粒度，同组空值也会合并。' },
] as const
const kind = ref<ScopedDraftKind>('fields')
const active = computed(() => templates.find(t => t.kind === kind.value)!)

const day=ref(''),extra=ref(''),predicate=ref<Predicate>('notNull')
const bindings=computed(()=>props.row.columns.filter(c=>c.isBusinessDate||c.partitionOrder))
const excluded=computed(()=>props.row.columns.filter(legacyName))
const columns=computed(()=>props.row.columns.filter(c=>!legacyName(c)))
const filterable=computed(()=>columns.value.filter(c=>!c.isBusinessDate&&!c.partitionOrder))
const filterTerm=ref('')
const filterChoices=computed(()=>{
  const q=filterTerm.value.toLowerCase()
  const items=filterable.value.filter(c=>[c.columnName,c.cnName].some(s=>s?.toLowerCase().includes(q))).slice(0,40)
  const chosen=filterable.value.find(c=>c.assetId===extra.value)
  return chosen && !items.includes(chosen)?[chosen,...items]:items
})
const normalized=computed(()=>normalizeDay(day.value))
const binding=computed(()=>dateBindings(props.row,day.value))
const selection = ref<string[]>([])
const aggregation={sum:'求和',weighted:'加权平均',distinct:'去重计数',count:'非空计数'}
const candidates=computed(()=>columns.value.filter(aggregateCandidate))
const stats=computed(()=>candidates.value.filter(c=>c.fieldInfo?.aggregation))
const metrics=ref<string[]>([])
const chosen=computed({
  get:()=>kind.value==='aggregate'?metrics.value:selection.value,
  set:(ids:string[])=>{if(kind.value==='aggregate')metrics.value=ids;else selection.value=ids},
})
const busy = ref(false)
const feedback = ref('')
let revision = 0
function invalidate() {
  ++revision
  feedback.value = ''
  busy.value = false
}
watch([() => props.row.assetId, () => props.row.tableName, () => props.row.status,
  () => props.row.columns, () => props.row.queryProfile, () => props.readOnly, () => props.period], () => {
  invalidate()

  selection.value = props.readOnly ? [] : columns.value.map(c=>c.assetId)
  metrics.value = stats.value.map(c=>c.assetId)
  kind.value = 'fields'
  day.value = !props.readOnly && bindings.value.length ? props.period || '' : ''
  extra.value = ''
  filterTerm.value = ''
  predicate.value = 'notNull'
}, { immediate: true, deep: true, flush: 'sync' })
watch([kind, selection, metrics, day, extra, predicate], invalidate, { flush: 'sync', deep: true })
onBeforeUnmount(invalidate)

const draft = computed(() => {
  if (props.readOnly) return { text: '', error: '' }
  try {
    const sql=scopedSqlDraft({...props.row,columns:columns.value}, chosen.value, kind.value, {
      dialect:'maxcompute', ...binding.value.options,
      condition: extra.value ? { fieldId: extra.value, predicate: predicate.value } : undefined,
    })
    return { text:(binding.value.warning ? '-- 尚未绑定统计条件，仅供结构核对。\n' : '') + sql, error:'' }
  } catch (error) {
    return { text: '', error: error instanceof Error ? error.message : '生成草案失败，请核对表结构。' }
  }
})
// Token colors only. Render as text nodes so copied and exported SQL stays byte-identical.
const sqlParts = computed(() => {
  const parts = []
  const sql = draft.value.text
  const token = /--[^\n]*|'(?:''|[^'])*'|`[^`]*`|\b(?:SELECT|FROM|WHERE|AND|OR|IS|AS|ON|NOT|NULL|GROUP|ORDER|BY|HAVING|LIMIT|DESC|ASC|DISTINCT|CASE|WHEN|THEN|ELSE|END|DATE|CAST|SUM|COUNT|AVG|NULLIF|COALESCE|MAX|MIN)\b/gi
  let start = 0
  for (const match of sql.matchAll(token)) {
    const text = match[0]
    const at = match.index!
    if (at > start) parts.push({text:sql.slice(start,at),tone:''})
    const tone = text.startsWith('--') ? 'comment' : text.startsWith("'") ? 'literal'
      : text.startsWith('`') ? '' : /^(SUM|COUNT|AVG|NULLIF|COALESCE|MAX|MIN|CAST)$/i.test(text) ? 'fn' : 'keyword'
    parts.push({text,tone})
    start = at + text.length
  }
  parts.push({text:sql.slice(start),tone:''})
  return parts
})
const ready=computed(()=>!busy.value && !props.readOnly && !!props.validate && !!draft.value.text && !binding.value.warning)
async function deliver(action: 'copy' | 'file') {
  if (!ready.value || !props.validate) return
  const token = revision
  const text = draft.value.text
  busy.value = true
  feedback.value = '正在核对访问权限和字段版本…'
  try {
    let valid = false
    try { valid = await props.validate() } catch { /* A failed check must not allow export. */ }
    if (token !== revision || props.readOnly || text !== draft.value.text) return
    if (!valid) {
      feedback.value = '无法确认当前权限或字段版本，已停止操作。请重新打开这张表。'
      return
    }
    if (action === 'copy') {
      await navigator.clipboard.writeText(text)
      if (token === revision) feedback.value = '已复制 SQL 草案。'
    } else {
      const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
      const link = document.createElement('a')
      try {
        link.download = 'datacontrol_' + kind.value + '.sql'
        link.href = url
        document.body.appendChild(link)
        link.click()
        feedback.value = '已发起下载。'
      } finally {
        link.remove()
        setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
    }
  } catch {
    if (token === revision) feedback.value = action === 'copy' ? '复制失败，请检查浏览器剪贴板权限。' : '下载失败，请稍后重试。'
  } finally {
    if (token === revision) busy.value = false
  }
}
</script>

<style scoped>
.sql-list{font-size:12.5px;color:#475569;overflow-wrap:anywhere}
.sql-head,.sql-head>div,.actions,.actions button{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
.sql-head{justify-content:space-between;border-bottom:1px solid #e2e8f0;padding-bottom:12px;gap:10px;margin-bottom:20px;color:#64748b}
.sql-head strong,.period span{border-radius:5px;border:1px solid #dbeafe;background:#eff6ffb3;padding:2px 8px;color:#1e40af;font-size:11.5px}
.sql-head strong{font:600 11.5px/1.6 var(--dc-mono);color:#334155;background:#f1f5f9;border-color:#e2e8f0}
.work{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:20px;align-items:start}
.options{display:grid;grid-template-columns:minmax(0,1fr);gap:16px}
h3,label{margin:0;font-size:12px;font-weight:600;color:#475569}
h3{margin-bottom:6px}
.templates,.controls{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}
button{font:inherit;cursor:pointer}
button:disabled{cursor:default;opacity:.5}
.templates button{text-align:left;border:1px solid #e2e8f0;border-radius:8px;padding:8px 12px;background:white;color:#334155;transition:background .15s}
.templates button:hover{background:#f8fafc}
.templates button[aria-pressed=true]{background:#eff6ffb3;border-color:#3b82f6;color:#1e3a8a}
.templates small{display:block;color:#64748b;font-size:11px;line-height:1.45;margin-top:2px}
label{display:grid;gap:6px;min-width:0}
.controls label:first-child:nth-last-child(3){grid-column:1/-1}
input,select{border:1px solid #e2e8f0;background:white;color:#0f172a;border-radius:8px;width:100%;min-width:0;font:inherit;font-size:12.5px;font-weight:400;padding:8px 10px;text-overflow:ellipsis}
.date input{font:13px/1.5 var(--dc-mono)}
input::placeholder{color:#8896ab}
select:disabled{background:#f8fafc;color:#64748b}
input[aria-invalid=true]{border-color:#cb3741}
.output{min-width:0;position:sticky;top:12px}
@container(max-width:750px){.output{position:static}}
.draft{border-radius:12px;overflow:hidden;border:1px solid #e2e8f0;background:#020617}
.actions{color:#cbd5e1;background:#0f172a;border-bottom:1px solid #1e293b;padding:10px 16px}
.actions b{font:500 12px/1.6 var(--dc-mono);margin-right:auto}
.actions button{border:1px solid #334155;color:#e2e8f0;background:#1e293b;border-radius:6px;font-size:11.5px;padding:4px 10px}
.actions button:enabled:hover{background:#334155}
pre{margin:0;min-height:300px;max-height:520px;overflow:auto;padding:16px;font:12.5px/24px var(--dc-mono);white-space:pre-wrap;overflow-wrap:anywhere;color:#f1f5f9}
code{font-family:var(--dc-mono)}
.keyword{color:#93c5fd}.fn{color:#d8b4fe}.literal{color:#86efcf}.comment{color:#a6b8cf}
p{margin:0;line-height:1.7}
.warn,.feedback{padding:10px 12px;border-radius:8px}
.warn{background:#fffbeb;color:#92400e}
.draft .warn{margin:16px;background:#f59e0b1a;color:#fde68a;border:1px solid #f59e0b4d}
.feedback{color:#bfdbfe}
.notice,.metric{font-size:12px;margin:10px 0;color:#64748b}
@container(max-width:750px){.work{grid-template-columns:minmax(0,1fr)}}
@container(max-width:390px){.templates button{padding:8px}.controls{grid-template-columns:1fr}}
</style>
