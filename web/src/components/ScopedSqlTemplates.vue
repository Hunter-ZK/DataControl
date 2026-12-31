<template>
  <section class="sql-list" aria-label="常用 SQL 模板">
    <p v-if="readOnly" class="dc-empty">历史查证仅供只读复核，无法生成或导出当前表的 SQL 草案。</p>
    <template v-else>
      <div class="templates" role="group" aria-label="选择 SQL 模板">
        <button v-for="item in templates" :key="item.kind" :aria-pressed="kind === item.kind"
          :disabled="busy" type="button" @click="kind = item.kind"><component :is="item.icon" :size="15" aria-hidden="true"/>{{item.name}}</button>
        <label v-if="bindings.length" class="date">统计日
          <input v-model.trim="day" type="text" inputmode="numeric" aria-label="统计日" maxlength="10"
            :aria-invalid="!!day && !normalized" placeholder="YYYYMMDD" :disabled="busy"/>
        </label>
        <strong><Database :size="14"/>MaxCompute</strong>
      </div>
      <div class="period">
        <span v-for="c in bindings" :key="c.assetId"><code>{{c.columnName}}</code> · {{usageLabels(c).join(' · ')}}</span>
        <span v-if="row.queryProfile?.partitionDayOffset">分区相对统计日偏移 {{row.queryProfile.partitionDayOffset}} 天</span>
        <span v-if="bindings.some(c=>c.dateFormat==='YYYYMM'&&c.isBusinessDate)">统计日期只限定到月</span>
        <span v-if="row.queryProfile?.partitionState==='none'">无物理分区</span>
        <span v-if="row.queryProfile?.state==='demo'">合成字典</span>
        <span v-if="row.queryProfile?.state==='approved'">已核准 v{{row.queryProfile.version}} · {{row.queryProfile.validFrom}} 起{{row.queryProfile.validTo?'，至 '+row.queryProfile.validTo+' 前':''}}</span>
      </div>
      <div class="work">
        <div class="options">
          <h3><SlidersHorizontal :size="16"/>查询设置</h3>
          <template v-if="kind==='aggregate'">
            <p>按勾选的维度和码值分组。必需分组（如原币的币种）自动保留。仅展示已登记的聚合口径。</p>
            <p v-if="!stats.length" class="warn">此表尚未登记聚合口径。</p>
            <p v-else-if="stats.length>8">已登记 {{stats.length}} 项聚合，展开字段选择可按名称查找。</p>
            <p v-for="c in stats.length>8?[]:stats" :key="c.assetId">
              <code>{{c.columnName}}</code> · {{aggregation[c.fieldInfo!.aggregation!]}}
              <span v-if="c.fieldInfo?.weight"> · 权重 {{columns.find(w=>w.assetId===c.fieldInfo?.weight)?.columnName}}</span>
            </p>
          </template>
          <SqlFieldPicker :key="row.assetId+(kind==='aggregate'?'_stats':'')" v-model="chosen" :aggregate="kind==='aggregate'" :columns="kind==='aggregate'?candidates:columns" :disabled="busy"/>
          <p v-if="excluded.length" class="warn">列名暂不支持，已排除 {{excluded.length}} 列 · {{excluded.map(c=>c.columnName).join('、')}}</p>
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
          <p>{{active.hint}}</p>
        </div>
        <div class="draft">
          <div class="actions">
            <b><FileCode2 :size="16"/>SQL 草案</b><span>未执行</span>
            <button type="button" :disabled="!ready" @click="deliver('copy')"><Copy :size="14"/>复制 SQL</button>
            <button type="button" :disabled="!ready" @click="deliver('file')"><Download :size="14"/>下载 SQL</button>
          </div>
          <p v-if="draft.error || binding.warning" class="warn" role="alert">{{draft.error || binding.warning}}</p>
          <pre v-if="draft.text" tabindex="0" aria-label="SQL 草案预览"><code><span v-for="(piece,index) in sqlParts" :key="index" :class="piece.tone">{{piece.text}}</span></code></pre>
          <p v-if="feedback" role="status" class="feedback">{{feedback}}</p>
        </div>
      </div>
      <p class="notice">仅生成文本，不执行查询。请核对统计口径、权限和过滤条件。统计日期决定数据归属，分区限定实际读取的存储范围。</p>
      <slot name="associations" :day="normalized"/>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Copy, Download, FileCode2, Database, SlidersHorizontal, Columns3, Sigma, ScanSearch, CopyCheck } from 'lucide-vue-next'
import type { ScopedDatasetDetail } from '@/api/client'
import { aggregateCandidate, conditionsFor, scopedSqlDraft, type Predicate, type ScopedDraftKind } from '@/utils/scopedSqlDraft'
import { dateBindings, legacyName, normalizeDay, usageLabels } from '@/utils/fieldUsage'
import SqlFieldPicker from './SqlFieldPicker.vue'

const props = defineProps<{row: ScopedDatasetDetail; period?: string; readOnly?: boolean; validate?: () => Promise<boolean>}>()
const templates = [
  { kind: 'fields', icon:Columns3, name: '字段查询', hint: '按字段在表中的顺序生成查询草案。可选取本次核对所需的字段。' },
  { kind:'aggregate', icon:Sigma, name:'聚合统计', hint:'加权仅计入指标非空、权重大于零的记录，无有效权重返回 NULL。分组去重人数不能跨组累加。' },
  { kind: 'missing', icon:ScanSearch, name: '空值检查', hint: '逐列统计 NULL 数量。没有记录时返回 NULL，空字符串和数字 0 均按非空处理。' },
  { kind: 'duplicates', icon:CopyCheck, name: '重复组合检查', hint: '按所选字段组合分组，仅列出重复组合。请先确认业务粒度，同组空值也会合并。' },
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
.sql-list{display:grid;grid-template-columns:minmax(0,1fr);gap:13px;font-size:13px;color:var(--dc-text-2)}
.templates,.actions,.options,summary,.actions b,button{display:flex;align-items:center;gap:8px}
.templates,.actions,.options{flex-wrap:wrap}
button{cursor:pointer;font:inherit;background:transparent;color:var(--dc-primary-strong);border:0;border-radius:7px;padding:7px 10px}
button:hover:not(:disabled){background:var(--dc-primary-soft)}
button:disabled{opacity:.5;cursor:default}
.templates button{font-weight:600;color:var(--dc-text-2);border:1px solid var(--dc-border);min-height:35px}
.templates button[aria-pressed=true],.templates button[aria-pressed=true]:hover:not(:disabled){background:var(--dc-primary);color:white;border-color:var(--dc-primary)}
p{margin:0;line-height:1.7}

.work{display:grid;grid-template-columns:minmax(280px, 2fr) minmax(340px, 3fr);align-items:start;gap:14px}
.options{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;min-width:0;border:1px solid var(--dc-border);border-radius:10px;padding:16px;overflow-wrap:anywhere}
.options h3,.templates strong{display:flex;align-items:center;gap:7px}
.options h3{font-size:14px;color:var(--dc-text);margin:0}
.options h3 svg{color:var(--dc-primary)}
.period:not(:empty){border-radius:8px;background:#f5f8fc;padding:9px 14px;overflow-wrap:anywhere}
.period code{color:#2c588b;font-weight:600}
.options :deep(.picker summary){background:#f8faff}
.options :deep(.picker[open] summary){margin-bottom:12px}
.options :deep(.picker .options input){min-width:0;max-width:100%}
.options :deep(.picker .options select){max-width:100%}
.period,.date{display:flex;align-items:center;gap:6px 16px;flex-wrap:wrap}
.period,.templates strong{font-size:12px}.templates strong{margin-left:auto;color:var(--dc-primary-strong)}
.date input{font:inherit;border:1px solid var(--dc-border-strong);border-radius:6px;padding:7px;width:120px}
.date input[aria-invalid=true]{border-color:#cb3741}
.draft{min-width:0;border:1px solid var(--dc-border);border-radius:10px;overflow:hidden}
.warn,.feedback{padding:8px 12px}.warn{background:#fff8e7;color:#805216;overflow-wrap:anywhere}
@container(max-width:730px){.work{grid-template-columns:minmax(0,1fr)}}
.controls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:10px 14px;margin-bottom:10px}
.controls label{display:grid;gap:5px;min-width:0;font-size:12px}
.controls input,.controls select{font:inherit;font-size:13px;color:var(--dc-text);border:1px solid var(--dc-border-strong);background:var(--dc-surface,#fff);box-sizing:border-box;min-width:0;width:100%;border-radius:7px;padding:6px;height:34px;text-overflow:ellipsis}
.controls :disabled{color:var(--dc-text-2);background:var(--dc-surface-soft)}
.actions{padding:8px 12px}.actions b{color:var(--dc-text)}.actions span{margin-right:auto;font-size:12px}
pre,code{font-family:var(--dc-mono)}
pre{padding:16px;color:#e0efff;background:#142239;min-height:245px;font-size:13px;margin:0;line-height:1.7;overflow:auto;max-height:420px;white-space:pre-wrap;overflow-wrap:anywhere}
.notice{font-size:12px}.feedback{color:var(--dc-primary-strong)}
.date input::placeholder{color:#8c99aa;opacity:1}
.actions{background:#1e304c;color:#b4c2d8}
.actions b{color:white}
.actions button{color:#dbeafe;background:#ffffff0e}
.actions button:hover:not(:disabled){color:white;background:#ffffff24}
.draft code{font:inherit}
.keyword{color:#93c5fd;font-weight:600}.fn{color:#d8b4fe}.literal{color:#86efcf}.comment{color:#a6b8cf}
@container(max-width:440px){.options{padding:11px}.templates{gap:6px}.templates button{font-size:12px;padding-inline:7px}.actions button{padding:6px}}
</style>
