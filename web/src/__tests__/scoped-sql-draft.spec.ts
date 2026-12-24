import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick, ref, type App } from 'vue'
import type { ScopedDatasetDetail } from '@/api/client'
import ScopedSqlTemplates from '@/components/ScopedSqlTemplates.vue'
import { scopedSqlDraft } from '@/utils/scopedSqlDraft'

const row: ScopedDatasetDetail = {
  assetId: 't', tableName: 'dws.loan', bizName: '贷款', description: null, layerCode: 'DWS', status: 'ONLINE',
  columns: [
    { assetId:'b', columnName:'balance', ordinalNo:2, cnName:'余额', description:null, dataType:'DECIMAL(18,2)' },
    { assetId:'t', columnName:'stat_date', ordinalNo:1, cnName:'统计日', description:null, dataType:'DATE' },
  ],
}

describe('scoped SQL templates', () => {
  it('projects registered fields in ordinal order and keeps the non-returning filter in all templates', () => {
    for (const kind of ['fields', 'missing', 'duplicates'] as const) {
      const sql = scopedSqlDraft(row, ['b','t'], kind)
      expect(sql.indexOf('"stat_date"')).toBeLessThan(sql.indexOf('"balance"'))
      expect(sql).toContain('FROM "dws"."loan"\nWHERE 1 = 0')
      expect(sql).not.toContain('余额')
      expect(sql.split(';')).toHaveLength(2)
    }
    expect(scopedSqlDraft(row,['b'],'fields')).not.toContain('stat_date')
    expect(scopedSqlDraft(row,['b'],'missing')).toContain('WHEN COUNT(*) = 0 THEN NULL')
    expect(scopedSqlDraft(row,['b'],'duplicates')).toContain('GROUP BY "balance"\nHAVING COUNT(*) > 1')
  })

  it('rejects invalid selections or metadata, even when the invalid column was deselected', () => {
    for (const ids of [[], ['b','b'], ['unknown']]) expect(() => scopedSqlDraft(row,ids,'fields')).toThrow()
    for (const columnName of ['amt; DELETE', 'STAT_DATE', 'other.amt', '']) {
      const columns = [{...row.columns[0], columnName}, row.columns[1]]
      expect(() => scopedSqlDraft({...row,columns},['t'],'fields')).toThrow()
    }
    expect(() => scopedSqlDraft({...row,tableName:'bad name'},['b'],'fields')).toThrow()
    expect(() => scopedSqlDraft({...row,status:'OFFLINE'},['b'],'fields')).toThrow()
  })
})

describe('authorized draft delivery', () => {
  let app: App
  const mount = (validate: () => Promise<boolean>) => {
    const target = document.createElement('div')
    document.body.appendChild(target)
    const asset = ref(structuredClone(row))
    const readOnly = ref(false)
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    app = createApp({ render: () => h(ScopedSqlTemplates, {row:asset.value, readOnly:readOnly.value, validate}) })
    app.mount(target)
    const button = (name: string) => Array.from(target.querySelectorAll('button')).find(b => b.textContent?.trim() === name)!
    return { target, button, writeText, asset, readOnly }
  }
  afterEach(() => {
    app.unmount()
    document.body.replaceChildren()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })
  it('rechecks each action, blocks both unauthorized outputs and hides historical SQL', async () => {
    const validate = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(false).mockRejectedValueOnce(Error('offline'))
    const clicked = vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(() => {})
    const { target, button, writeText, readOnly } = mount(validate)
    target.querySelector('summary')!.click()
    await vi.waitFor(() => expect(target.querySelector('input[type=checkbox]')).not.toBeNull())
    button('清空').click()
    await nextTick()
    expect(target.querySelector('pre')).toBeNull()
    target.querySelector<HTMLInputElement>('input[type=checkbox]')!.click()
    button('空值检查').click()
    await nextTick()
    const sql = target.querySelector('pre')!.textContent
    expect(sql).toContain('missing_1')
    expect(sql).not.toContain('stat_date')
    button('复制 SQL').click()
    await vi.waitFor(() => expect(writeText).toHaveBeenCalledWith(sql))
    button('下载 SQL').click()
    await vi.waitFor(() => expect(target.textContent).toContain('已停止操作'))
    expect(clicked).not.toHaveBeenCalled()
    button('复制 SQL').click()
    await vi.waitFor(() => expect(button('复制 SQL').disabled).toBe(false))
    expect(validate).toHaveBeenCalledTimes(3)
    expect(writeText).toHaveBeenCalledTimes(1)
    readOnly.value = true
    await nextTick()
    expect(target.querySelector('pre')).toBeNull()
    expect(target.querySelector('button')).toBeNull()
  })

  it('invalidates a pending permission check when fields change', async () => {
    let resolve!: (result: boolean) => void
    const {button, asset, writeText, target} = mount(() => new Promise<boolean>(done => { resolve = done }))
    button('复制 SQL').click()
    asset.value.columns[0].columnName = 'renamed'
    await nextTick()
    resolve(true)
    await nextTick()
    expect(target.textContent).toContain('renamed')
    expect(writeText).not.toHaveBeenCalled()
  })
})
