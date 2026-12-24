<template>
  <section class="sql-list" aria-label="常用 SQL 模板">
    <p v-if="readOnly" class="dc-empty">历史查证仅供只读复核，无法生成或导出当前表的 SQL 草案。</p>
    <template v-else>
      <div class="templates" role="group" aria-label="选择 SQL 模板">
        <button v-for="item in templates" :key="item.kind" :aria-pressed="kind === item.kind"
          :disabled="busy" type="button" @click="kind = item.kind">{{ item.name }}</button>
      </div>
      <p class="description">{{ active.hint }}</p>

      <details class="picker" @toggle="picker=($event.target as HTMLDetailsElement).open">
        <summary>
          <ListChecks :size="16"/>选择字段
          <span>已选 {{ selection.length }} / {{ row.columns.length }}</span>
          <ChevronDown :size="15"/>
        </summary>
        <div class="options">
          <input v-model.trim="filter" type="search" aria-label="搜索待选字段" placeholder="搜索字段名或中文名"/>
          <button type="button" :disabled="busy || !visible.length" @click="pick(true)">{{ filter ? '选中匹配项' : '全选' }}</button>
          <button type="button" :disabled="busy || !visible.length" @click="pick(false)">{{ filter ? '移除匹配项' : '清空' }}</button>
        </div>
        <div v-if="picker" class="fields">
          <label v-for="col in visible" :key="col.assetId">
            <input type="checkbox" v-model="selection" :value="col.assetId" :disabled="busy"/>
            <span><code>{{ col.columnName }}</code>{{ col.cnName }}</span>
          </label>
          <p v-if="!visible.length" class="dc-empty">没有匹配字段，已选字段保持不变。</p>
        </div>
      </details>

      <div class="draft" v-if="draft.text">
        <div class="actions">
          <b><FileCode2 :size="16"/>SQL 草案</b><span>未执行</span>
          <button type="button" :disabled="busy || !validate" @click="deliver('copy')"><Copy :size="14"/>复制 SQL</button>
          <button type="button" :disabled="busy || !validate" @click="deliver('file')"><Download :size="14"/>下载 SQL</button>
        </div>
        <pre tabindex="0" aria-label="SQL 草案预览">{{ draft.text }}</pre>
      </div>
      <p v-else class="dc-empty">{{ draft.error }}</p>
      <p v-if="draft.text" class="notice">保留 <code>1 = 0</code> 时不会取数。模板未绑定报送口径，需人工确认统计日期、过滤条件和目标 SQL 方言。</p>
      <p v-if="feedback" role="status" class="feedback">{{ feedback }}</p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ChevronDown, Copy, Download, FileCode2, ListChecks } from 'lucide-vue-next'
import type { ScopedDatasetDetail } from '@/api/client'
import { scopedSqlDraft, type ScopedDraftKind } from '@/utils/scopedSqlDraft'

const props = defineProps<{row: ScopedDatasetDetail; readOnly?: boolean; validate?: () => Promise<boolean>}>()
const picker = ref(false)
const templates = [
  { kind: 'fields', name: '字段查询', hint: '按字段在表中的顺序生成查询草案。可选取本次核对所需的字段。' },
  { kind: 'missing', name: '空值检查', hint: '逐列统计 NULL 数量。没有记录时返回 NULL，空字符串和数字 0 均按非空处理。' },
  { kind: 'duplicates', name: '重复组合检查', hint: '按所选字段组合分组，仅列出重复组合。请先确认业务粒度，同组空值也会合并。' },
] as const
const kind = ref<ScopedDraftKind>('fields')
const active = computed(() => templates.find(t => t.kind === kind.value)!)
const filter = ref('')
const selection = ref<string[]>([])
const busy = ref(false)
const feedback = ref('')
let revision = 0
function invalidate() {
  ++revision
  feedback.value = ''
  busy.value = false
}
watch([() => props.row.assetId, () => props.row.tableName, () => props.row.status,
  () => props.row.columns, () => props.readOnly], () => {
  invalidate()
  selection.value = props.readOnly ? [] : props.row.columns.map(c => c.assetId)
  filter.value = ''
  kind.value = 'fields'
}, { immediate: true, deep: true, flush: 'sync' })
watch([kind, selection], invalidate, { flush: 'sync', deep: true })
onBeforeUnmount(invalidate)

const visible = computed(() => props.row.columns.filter(c =>
  (c.columnName + ' ' + (c.cnName || '')).toLowerCase().includes(filter.value.toLowerCase())))
function pick(add: boolean) {
  const chosen = new Set(selection.value)
  for (const c of visible.value) {
    if (add) chosen.add(c.assetId)
    else chosen.delete(c.assetId)
  }
  selection.value = Array.from(chosen)
}
const draft = computed(() => {
  if (props.readOnly) return { text: '', error: '' }
  try {
    return { text: scopedSqlDraft(props.row, selection.value, kind.value), error: '' }
  } catch (error) {
    return { text: '', error: error instanceof Error ? error.message : '生成草案失败，请核对表结构。' }
  }
})

async function deliver(action: 'copy' | 'file') {
  if (busy.value || props.readOnly || !props.validate || !draft.value.text) return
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
.templates button{font-weight:650;color:var(--dc-text-2);border:1px solid var(--dc-border)}
.templates button[aria-pressed=true]{background:var(--dc-primary-soft);color:var(--dc-primary-strong);border-color:#97bcff}
p{margin:0;line-height:1.7}
.picker,.draft{border:1px solid var(--dc-border);border-radius:10px;overflow:hidden}
summary{padding:13px 15px;cursor:pointer;font-weight:650;color:var(--dc-text);list-style:none}
summary::-webkit-details-marker{display:none}
summary span{font-size:12px;margin-left:auto;font-weight:500;color:var(--dc-text-2)}
details[open] summary svg:last-child{transform:rotate(180deg)}
.options{padding:0 14px 10px}
.options input{border:1px solid var(--dc-border-strong);border-radius:7px;padding:8px;flex:1;min-width:115px;font:inherit;color:var(--dc-text)}
.fields{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,200px),1fr));max-height:240px;overflow:auto;padding:0 10px 12px;gap:4px}
.fields label{cursor:pointer;display:flex;align-items:center;gap:9px;padding:8px 4px;overflow-wrap:anywhere;border-radius:8px;font-size:12px}
.fields label:hover{background:var(--dc-surface-soft)}
.fields input{accent-color:var(--dc-primary)}
.fields code{display:block;color:var(--dc-text);font-size:13px;margin-bottom:3px}
.actions{padding:8px 12px}.actions b{color:var(--dc-text)}.actions span{margin-right:auto;font-size:12px}
pre,code{font-family:var(--dc-mono)}
pre{padding:16px;color:#e0efff;background:#122738;font-size:13px;margin:0;line-height:1.7;overflow:auto;max-height:420px;white-space:pre-wrap;overflow-wrap:anywhere}
.notice{font-size:12px}.feedback{color:var(--dc-primary-strong)}
</style>
