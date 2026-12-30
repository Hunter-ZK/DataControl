import type { ScopedColumn, ScopedDatasetDetail } from '@/api/client'
import { safeIdentifier } from './assetExport'

export type ScopedDraftKind = 'fields' | 'missing' | 'duplicates'
export const dialects = { ansi: 'ANSI SQL', maxcompute: 'MaxCompute', hive: 'Hive', postgres: 'PostgreSQL' } as const
export type Dialect = keyof typeof dialects
export type DateFormat = 'DATE' | 'YYYY-MM-DD' | 'YYYYMMDD' | 'YYYYMM' | 'YYYY' | 'MM' | 'DD'
export type Predicate = 'isNull' | 'notNull' | 'zero' | 'nonzero' | 'positive'
export interface ScopedDraftOptions {
  dialect?: Dialect
  day?: string
  businessDate?: { fieldId: string; format: DateFormat }
  partition?: { fieldId: string; format: DateFormat }
  partitions?: { fieldId: string; format: DateFormat; day: string }[]
  condition?: { fieldId: string; predicate: Predicate }
}

export function formatsFor(col?: Pick<ScopedColumn,'dataType'>): DateFormat[] {
  const type = col?.dataType?.trim().toUpperCase() || ''
  if (type === 'DATE') return ['DATE']
  if (/^(?:INTEGER|INT|BIGINT|INT4|INT8)$/.test(type)) return ['YYYYMMDD', 'YYYYMM', 'YYYY', 'MM', 'DD']
  const match = /^(?:STRING|TEXT|CHAR|VARCHAR|VARCHAR2|CHARACTER VARYING)(?:\((\d+)\))?$/.exec(type)
  if (!match) return []
  const size = match[1] ? Number(match[1]) : Infinity
  return (['YYYY-MM-DD', 'YYYYMMDD', 'YYYYMM', 'YYYY', 'MM', 'DD'] as const).filter(fmt => fmt.length <= size)
}

const predicates = [
  { id: 'notNull', name: '非空', sql: 'IS NOT NULL' },
  { id: 'isNull', name: '为空', sql: 'IS NULL' },
  { id: 'zero', name: '等于零', sql: '= 0' },
  { id: 'nonzero', name: '不等于零', sql: '<> 0' },
  { id: 'positive', name: '大于零', sql: '> 0' },
] as const
export function conditionsFor(col?: ScopedColumn) {
  const numeric = /^(?:TINYINT|SMALLINT|INTEGER|INT[248]?|BIGINT|DECIMAL|NUMERIC|REAL|DOUBLE|FLOAT)(?:\(\d+(?:,\s*\d+)?\))?$/i
  return numeric.test(col?.dataType?.trim() || '') ? predicates : predicates.slice(0, 2)
}

export function validDay(value: string): boolean {
  if (typeof value !== 'string' || !/^[1-9]\d{3}-\d{2}-\d{2}$/.test(value)) return false
  const parsed = new Date(value + 'T00:00:00Z')
  return Number.isFinite(parsed.valueOf()) && parsed.toISOString().slice(0, 10) === value
}

/** Static review text only. All references must resolve to registered fields. */
export function scopedSqlDraft(row: ScopedDatasetDetail, ids: string[], kind: ScopedDraftKind,
  options: ScopedDraftOptions = {}): string {
  if (row.status !== 'ONLINE' || !row.assetId || !row.columns.length) {
    throw new Error('请先确认表在用且字段已加载。')
  }
  const selection = new Set(ids)
  if (!selection.size) throw new Error('请至少选择一个字段。')
  const known = new Map<string, ScopedColumn>()
  const names = new Set<string>()
  for (const col of row.columns) {
    if (!col.assetId || known.has(col.assetId) || !col.columnName || names.has(col.columnName.toLowerCase())) {
      throw new Error('字段缺少标识或出现重名，请先核对表结构。')
    }
    known.set(col.assetId, col)
    names.add(col.columnName.toLowerCase())
    // Validate the complete schema, even when the suspect column has been deselected.
    if (col.columnName.includes('.')) throw new Error('字段名中不能包含表名前缀。')
    safeIdentifier(col.columnName)
  }
  const selected = row.columns.filter(c => selection.has(c.assetId)).sort((a, b) => a.ordinalNo - b.ordinalNo)
  if (selected.length !== ids.length) throw new Error('所选字段有变，请重新选择。')
  const dialect = options.dialect ?? 'maxcompute'
  if (typeof dialect !== 'string' || !Object.prototype.hasOwnProperty.call(dialects, dialect)) {
    throw new Error('请选择支持的 SQL 方言。')
  }
  const backticks = dialect === 'maxcompute' || dialect === 'hive'
  const mark = backticks ? '`' : '"'
  const quote = (name: string) => mark + name + mark
  const table = safeIdentifier(row.tableName).split('.').map(quote).join('.')
  const fields = selected.map(c => quote(c.columnName))
  const source = ['FROM ' + table, 'WHERE 1 = 0']
  const used = new Set<string>()
  function resolve(fieldId: string) {
    const col = known.get(fieldId)
    if (!col) throw new Error('条件字段有变，请重新选择。')
    if (used.has(fieldId)) throw new Error('同一字段不能重复设置条件。')
    used.add(fieldId)
    return col
  }
  for (const binding of [options.businessDate, options.partition, ...(options.partitions || [])]) {
    if (!binding) continue
    const col = resolve(binding.fieldId)
    const day = 'day' in binding ? String(binding.day) : options.day || ''
    if (!validDay(day)) throw new Error('请选择有效的统计日。')
    const formats = formatsFor(col)
    if (!formats.includes(binding.format)) throw new Error('请选择与字段类型匹配的日期格式。')
    let literal: string
    if (binding.format === 'DATE') {
      literal = backticks ? "CAST('" + day + "' AS DATE)" : "DATE '" + day + "'"
    } else {
      const date = binding.format === 'YYYY-MM-DD' ? day
        : binding.format === 'MM' ? day.slice(5, 7) : binding.format === 'DD' ? day.slice(8) : day.replace(/-/g, '').slice(0, binding.format.length)
      const numeric = /^(?:INTEGER|INT|BIGINT|INT4|INT8)$/i.test(col.dataType.trim())
      literal = numeric ? String(Number(date)) : "'" + date + "'"
    }
    source.push('  AND ' + quote(col.columnName) + ' = ' + literal)
  }
  if (options.condition) {
    const col = resolve(options.condition.fieldId)
    const filter = conditionsFor(col).find(item => item.id === options.condition!.predicate)
    if (!filter) throw new Error('请选择与字段类型匹配的筛选条件。')
    source.push('  AND ' + quote(col.columnName) + ' ' + filter.sql)
  }
  const intro = '-- ' + dialects[dialect] + ' 只读草案，未执行。1 = 0 阻止取数，须人工核对口径、统计期、权限和必选过滤条件。'
  const lines = [intro, 'SELECT']
  if (kind === 'fields') {
    lines.push('  ' + fields.join(',\n  '), ...source)
  } else if (kind === 'missing') {
    const counts = fields.map((field, i) =>
      '  CASE WHEN COUNT(*) = 0 THEN NULL ELSE COUNT(*) - COUNT(' + field + ') END AS missing_' + (i + 1))
    lines.push('  COUNT(*) AS total_rows,', counts.join(',\n'), ...source)
  } else if (kind === 'duplicates') {
    let alias = 'repeat_count'
    while (names.has(alias)) alias += '_n'
    lines.push('  ' + fields.join(',\n  ') + ',', '  COUNT(*) AS ' + alias, ...source,
      'GROUP BY ' + fields.join(', '), 'HAVING COUNT(*) > 1')
  } else {
    throw new Error('未识别的模板。')
  }
  return lines.join('\n') + ';'
}
