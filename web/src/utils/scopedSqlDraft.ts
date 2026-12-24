import type { ScopedDatasetDetail } from '@/api/client'
import { safeIdentifier } from './assetExport'

export type ScopedDraftKind = 'fields' | 'missing' | 'duplicates'

/** Static review text only. Free text, field descriptions and business values never enter SQL. */
export function scopedSqlDraft(row: ScopedDatasetDetail, ids: string[], kind: ScopedDraftKind): string {
  if (row.status !== 'ONLINE' || !row.assetId || !row.columns.length) {
    throw new Error('请先确认表在用且字段已加载。')
  }
  const selection = new Set(ids)
  if (!selection.size) throw new Error('请至少选择一个字段。')
  const known = new Set<string>()
  const names = new Set<string>()
  for (const col of row.columns) {
    if (!col.assetId || known.has(col.assetId) || !col.columnName || names.has(col.columnName.toLowerCase())) {
      throw new Error('字段缺少标识或出现重名，请先核对表结构。')
    }
    known.add(col.assetId)
    names.add(col.columnName.toLowerCase())
    // Validate the complete schema, even when the suspect column has been deselected.
    if (col.columnName.includes('.')) throw new Error('字段名中不能包含表名前缀。')
    safeIdentifier(col.columnName)
  }
  const selected = row.columns.filter(c => selection.has(c.assetId)).sort((a, b) => a.ordinalNo - b.ordinalNo)
  if (selected.length !== ids.length) throw new Error('所选字段有变，请重新选择。')
  const table = safeIdentifier(row.tableName).split('.').map(s => '"' + s + '"').join('.')
  const fields = selected.map(c => '"' + c.columnName + '"')
  const source = ['FROM ' + table, 'WHERE 1 = 0']
  const intro = '-- 只读草案，未执行。1 = 0 阻止取数，须人工核对方言、统计期、权限和必选过滤条件。'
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
