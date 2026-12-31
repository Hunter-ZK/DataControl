import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick, ref, type App } from 'vue'
import type { ScopedDatasetDetail } from '@/api/client'
import ScopedSqlTemplates from '@/components/ScopedSqlTemplates.vue'
import { dateBindings, normalizeDay } from '@/utils/fieldUsage'
import { scopedSqlDraft, type ScopedDraftOptions } from '@/utils/scopedSqlDraft'

const row: ScopedDatasetDetail = {
  assetId: 't', tableName: 'dws.loan', bizName: '贷款', description: null, layerCode: 'DWS', status: 'ONLINE',
  columns: [
    { assetId:'b', columnName:'balance', ordinalNo:2, cnName:'余额', description:null, dataType:'DECIMAL(18,2)' },
    { assetId:'t', columnName:'stat_date', ordinalNo:1, cnName:'统计日', description:null, dataType:'DATE' },
  ],
}

describe('scoped SQL templates', () => {
  it('projects registered fields in ordinal order without placeholder predicates or quoted names', () => {
    for (const kind of ['fields', 'missing', 'duplicates'] as const) {
      const sql = scopedSqlDraft(row, ['b','t'], kind)
      expect(sql.indexOf('stat_date')).toBeLessThan(sql.indexOf('balance'))
      expect(sql).toContain('FROM dws.loan')
      expect(sql).not.toMatch(/WHERE|1 = 0|\x60/)
      expect(sql).not.toContain('余额')
      expect(sql.split(';')).toHaveLength(2)
    }
    expect(scopedSqlDraft(row,['b'],'fields')).not.toContain('stat_date')
    expect(scopedSqlDraft(row,['b'],'missing')).toContain('WHEN COUNT(*) = 0 THEN NULL')
    expect(scopedSqlDraft(row,['b'],'duplicates')).toContain('GROUP BY balance\nHAVING COUNT(*) > 1')
  })

  it('starts with the first real predicate and uses type-safe date and partition expressions', () => {
    const detail = { ...row, columns: [...row.columns,
      { ...row.columns[1], assetId: 'p', columnName: 'dt', dataType: 'VARCHAR(8)', ordinalNo: 3 }] }
    for (const kind of ['fields','missing','duplicates'] as const) {
      const sql = scopedSqlDraft(detail, ['b'], kind, {
        dialect: 'maxcompute', day: '2024-02-29',
        businessDate: { fieldId: 't', format: 'DATE' },
        partition: { fieldId: 'p', format: 'YYYYMMDD' },
        condition: { fieldId: 'b', predicate: 'positive' },
      })
      expect(sql).toContain("FROM dws.loan\nWHERE stat_date = CAST('2024-02-29' AS DATE)")
      expect(sql).toContain("AND dt = '20240229'\n  AND balance > 0")
      expect(sql.split(';')).toHaveLength(2)
    }
    detail.columns[2].dataType = 'BIGINT'
    const pg = scopedSqlDraft(detail, ['t'], 'fields', {
      day: '2026-12-31', dialect: 'postgres',
      businessDate: { fieldId: 't', format: 'DATE' },
      partition: { fieldId: 'p', format: 'YYYYMM' },
      condition: { fieldId: 'b', predicate: 'isNull' },
    })
    expect(pg).toContain(`WHERE "stat_date" = DATE '2026-12-31'`)
    expect(pg).toContain('AND "dt" = 202612\n  AND "balance" IS NULL')
  })

  it('rejects invalid calendar dates, condition fields, literals, formats and arbitrary syntax', () => {
    const day = '2025-02-28'
    const businessDate = { fieldId: 't', format: 'DATE' }
    for (const options of [
      { day: '2025-02-29', businessDate }, { day: '', businessDate },
      { day: "2026-01-01' OR 'x'='x", businessDate },
      { day, businessDate, partition: businessDate },
      { day, businessDate: { fieldId: 'b', format: 'DATE' } },
      { day, partition: { fieldId: 't', format: 'YYYYMM' } },
      { dialect: '__proto__' }, { dialect: 'ANSI; SELECT' },
      { condition: { fieldId: 'b', predicate: 'IS NULL OR 1=1' } },
      { condition: { fieldId: 't', predicate: 'positive' } },
      { condition: { fieldId: 'unknown', predicate: 'isNull' } },
    ]) expect(() => scopedSqlDraft(row, ['b'], 'fields', options as ScopedDraftOptions)).toThrow()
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
    asset.value.queryProfile={state:'approved',partitionState:'ordered',requiredPartition:true}
    Object.assign(asset.value.columns[1],{isBusinessDate:true,partitionOrder:1,dateFormat:'DATE',fieldKind:'time'})
    const readOnly = ref(false)
    const period = ref('2026-10-31')
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    app = createApp({ render: () => h(ScopedSqlTemplates, {row:asset.value, period: period.value, readOnly:readOnly.value, validate}) })
    app.mount(target)
    const button = (name: string) => Array.from(target.querySelectorAll('button')).find(b => (b.getAttribute('aria-label') || b.textContent?.trim()) === name)!
    const change = async (label: string, value: string) => {
      const item = target.querySelector<HTMLSelectElement>('select[aria-label="' + label + '"]')!
      item.value = value
      item.dispatchEvent(new Event('change'))
      await nextTick()
    }
    return { target, button, writeText, asset, readOnly, period, change }
  }
  afterEach(() => {
    app.unmount()
    document.body.replaceChildren()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })
  it('preserves exact preview text through highlighting, copy and SQL file download', async () => {
    const {target,button,writeText} = mount(async()=>true)
    const sql = target.querySelector('pre')!.textContent!
    expect(target.querySelector('pre .keyword')?.textContent).toBe('SELECT')
    expect(sql).toContain('2026-10-31')
    const create = vi.fn((_blob:Blob) => 'blob:preview')
    vi.stubGlobal('URL', {createObjectURL:create,revokeObjectURL:vi.fn()})
    const click = vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{})
    button('复制 SQL').click()
    await vi.waitFor(()=>expect(writeText).toHaveBeenCalledWith(sql))
    vi.useFakeTimers()
    try {
      button('下载 SQL').click()
      await vi.advanceTimersByTimeAsync(1100)
      expect(click).toHaveBeenCalledOnce()
    } finally { vi.useRealTimers() }
    const blob = create.mock.calls[0][0]
    const reader = new FileReader()
    const output = new Promise((resolve,reject)=>{
      reader.onload=()=>resolve(reader.result)
      reader.onerror=()=>reject(reader.error)
      reader.readAsText(blob)
    })
    expect(await output).toBe(sql)
  })

  it('rechecks each action, blocks both unauthorized outputs and hides historical SQL', async () => {
    const validate = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(false).mockRejectedValueOnce(Error('offline'))
    const clicked = vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(() => {})
    const { target, button, writeText, readOnly } = mount(validate)
    await vi.waitFor(() => expect(target.querySelector('input[type=checkbox]')).not.toBeNull())
    button('清空').click()
    await nextTick()
    expect(target.querySelector('pre')).toBeNull()
    target.querySelector<HTMLInputElement>('input[type=checkbox]')!.click()
    button('空值检查').click()
    await nextTick()
    const sql = target.querySelector('pre')!.textContent
    expect(sql).toContain('missing_1')
    expect(sql!.split('FROM')[0]).not.toContain('stat_date')
    expect(sql!.match(/WHERE stat_date/g)).toHaveLength(1)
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

  it('binds approved metadata without user selectors and resets on table changes', async () => {
    const validate = vi.fn().mockResolvedValue(true)
    const { target, change, button, writeText, asset } = mount(validate)
    expect(target.querySelector('pre')!.textContent).toContain('2026-10-31')
    expect(target.querySelector('[aria-label="SQL 方言"],[aria-label="统计日期字段"],[aria-label="分区字段"]')).toBeNull()
    asset.value.columns[1].partitionOrder=null
    asset.value.columns.push({ ...row.columns[1], assetId:'p', columnName:'dt', dataType:'CHAR(8)', ordinalNo:3,partitionOrder:1,dateFormat:'YYYYMMDD' })
    await nextTick()
    await change('附加筛选字段', 'b')
    await change('筛选条件', 'nonzero')
    const sql = target.querySelector('pre')!.textContent
    expect(sql).toContain("WHERE stat_date = CAST('2026-10-31' AS DATE)")
    expect(sql).toContain("AND dt = '20261031'")
    expect(sql).toContain("AND balance <> 0")
    button('复制 SQL').click()
    await vi.waitFor(() => expect(writeText).toHaveBeenCalledWith(sql))
    expect(validate).toHaveBeenCalledOnce()
    asset.value = {...row,assetId:'other'}
    await nextTick()
    expect(target.querySelector('pre')!.textContent).toContain('MaxCompute')
    expect(target.querySelector('pre')!.textContent).not.toContain('AND ')
  })

  it('revokes a pending copy when the reporting context changes and blocks an unbound date', async () => {
    let resolve!: (result: boolean) => void
    const {button, period, writeText, target} = mount(() => new Promise<boolean>(done => { resolve = done }))
    button('复制 SQL').click()
    period.value = ''
    await nextTick()
    resolve(true)
    await nextTick()
    expect(writeText).not.toHaveBeenCalled()
    expect(target.querySelector('pre')!.textContent).toContain('仅供结构核对')
    expect(button('复制 SQL').disabled).toBe(true)
    expect(target.querySelector('[role="alert"]')!.textContent).toContain('输入统计日')
    const input=target.querySelector<HTMLInputElement>('input[type=text][aria-label=统计日]')!
    for(const value of ['20260229','20260228']){
      input.value=value
      input.dispatchEvent(new Event('input'))
      await nextTick()
      expect(button('复制 SQL').disabled).toBe(value.endsWith('29'))
    }
    expect(target.querySelector('pre')!.textContent).toContain("CAST('2026-02-28' AS DATE)")
  })

  it('distinguishes long names, keeps filtered selections and rejects ambiguous replacement lists',async()=>{
    const {asset,target,button}=mount(async()=>true)
    const prefix='reporting_organization_cross_region_credit_balance_converted_to_cny_'
    asset.value.columns=['current_period','previous_period'].map((suffix,index)=>({
      ...row.columns[0],assetId:'period'+index,columnName:prefix+suffix,ordinalNo:index+1,
    }))
    await nextTick()
    expect(target.querySelectorAll('.picker .fields label')).toHaveLength(2)
    button('清空').click()
    button('显示全名').click()
    await nextTick()
    const names=target.querySelectorAll<HTMLElement>('.fields.full .names code')
    expect(names[1].textContent).toBe(prefix+'previous_period')
    names[1].click()
    await nextTick()
    button('只看已选').click()
    await nextTick()
    expect(target.querySelectorAll('.fields label')).toHaveLength(1)
    const preview=()=>target.querySelector('pre')?.textContent
    expect(preview()).toContain(prefix+'previous_period')
    expect(preview()).not.toContain(prefix+'current_period')
    button('粘贴列').click()
    await nextTick()
    const paste=target.querySelector('textarea')!
    paste.value='余额'
    paste.dispatchEvent(new Event('input'))
    await nextTick()
    expect(button('用清单替换已选').disabled).toBe(true)
    expect(preview()).toContain(prefix+'previous_period')
    paste.value=prefix+'current_period'
    paste.dispatchEvent(new Event('input'))
    await nextTick()
    button('用清单替换已选').click()
    await nextTick()
    expect(preview()).toContain(prefix+'current_period')
    expect(preview()).not.toContain(prefix+'previous_period')
  })

  it('paginates wide tables, selects across page boundaries and isolates a literal legacy field',async()=>{
    const {asset,target,button}=mount(async()=>true)
    asset.value.columns=[...asset.value.columns,...Array.from({length:600},(_,i)=>({...row.columns[0],
      assetId:'x'+i,ordinalNo:3+i,fieldKind:'measure' as const,columnName:'amount_'+i})),
      {...row.columns[0],assetId:'historic',columnName:'rate%growth',ordinalNo:603}]
    await nextTick()
    expect(target.textContent).toContain('已排除 1 列')
    expect(target.querySelector('pre')!.textContent).not.toContain('rate%growth')
    await vi.waitFor(()=>expect(target.querySelectorAll('input[type=checkbox]')).toHaveLength(50))
    button('下一页').click()
    await nextTick()
    const search=target.querySelector<HTMLInputElement>('input[aria-label=搜索待选字段]')!
    search.value='amount_599, unknown_name, 余额'
    search.dispatchEvent(new Event('input'))
    await nextTick()
    expect(target.textContent).toContain('未匹配 1 项')
    expect(target.textContent).toContain('同名多列 1 项')
    expect(button('仅保留匹配项').disabled).toBe(true)
    search.select()
    const paste=new Event('paste',{cancelable:true})
    Object.defineProperty(paste,'clipboardData',{value:{getData:()=> 'amount_599\r\namount_0\r\n'}})
    search.dispatchEvent(paste)
    await nextTick()
    expect(paste.defaultPrevented).toBe(true)
    expect(button('仅保留匹配项').disabled).toBe(false)
    button('仅保留匹配项').click()
    await nextTick()
    const sql=target.querySelector('pre')!.textContent!
    expect(sql).toContain('amount_0,\n  amount_599')
    expect(sql).not.toContain('amount_1')
    expect(sql).toContain('WHERE stat_date')
    const extra=target.querySelector<HTMLInputElement>('[aria-label=查找附加筛选字段]')!
    extra.value='amount_599'
    extra.dispatchEvent(new Event('input'))
    await nextTick()
    expect(target.querySelectorAll('[aria-label=附加筛选字段] option')).toHaveLength(2)
    asset.value.queryProfile!.state='withdrawn'
    await nextTick()
    expect(button('下载 SQL').disabled).toBe(true)
    expect(target.querySelector('pre')!.textContent).not.toContain('WHERE stat_date')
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

it('projects date parts across year-end only inside the approved effective interval',()=>{
  expect(normalizeDay('20240229')).toBe('2024-02-29')
  expect(normalizeDay('2023-02-29')).toBe('')
  const table:ScopedDatasetDetail={...row,queryProfile:{state:'approved',validFrom:'2026-01-01',validTo:'2027-01-01',
    partitionState:'ordered',partitionDayOffset:1,requiredPartition:true},columns:[
    {...row.columns[1],isBusinessDate:true,dateFormat:'DATE'},
    ...['YYYY','MM','DD'].map((fmt,i)=>({...row.columns[1],assetId:'k'+i,columnName:'key_'+i,ordinalNo:2+i,
      dataType:i===2?'BIGINT':'STRING',partitionOrder:i+1,dateFormat:fmt}))]}
  const date=dateBindings(table,'20261231')
  expect(date.warning).toBe('')
  expect(scopedSqlDraft(table,['t'],'fields',date.options)).toContain(
    "AND key_0 = '2027'\n  AND key_1 = '01'\n  AND key_2 = 1")
  expect(dateBindings(table,'20270101').warning).toContain('有效期')
  table.columns[1].dateFormat='manual'
  expect(dateBindings(table,'20261231').warning).toContain('非日期分区')
  table.columns[1].dateFormat=null
  expect(dateBindings(table,'20261231').warning).toContain('格式缺失')
  table.queryProfile!.state='missing'
  expect(dateBindings(table,'20261231').warning).toContain('尚未核准')
})

it('uses a single date, keeps required groups and computes weighted rates and unique customers',()=>{
  const table:ScopedDatasetDetail={...row,columns:[
    {...row.columns[0],fieldKind:'measure',fieldInfo:{aggregation:'sum',additive:'半可加',groupBy:'ccy'}},
    {...row.columns[1],fieldKind:'technical',isBusinessDate:true,dateFormat:'DATE'},
    {...row.columns[0],assetId:'r',ordinalNo:3,columnName:'loan_rate',fieldKind:'measure',fieldInfo:{aggregation:'weighted',weight:'b'}},
    {...row.columns[1],assetId:'c',ordinalNo:4,columnName:'customer_id',dataType:'STRING',fieldInfo:{aggregation:'distinct'}},
    {...row.columns[1],assetId:'ccy',ordinalNo:5,columnName:'currency',dataType:'STRING',fieldKind:'code'},
  ]}
  const options:ScopedDraftOptions={day:'2026-11-30',businessDate:{fieldId:'t',format:'DATE'}}
  const sql=scopedSqlDraft(table,['b','r','c'],'aggregate',options)
  expect(sql).toContain('SUM(balance) AS sum_balance')
  expect(sql).toContain('SUM(CASE WHEN loan_rate IS NOT NULL AND balance > 0 THEN loan_rate * balance END)')
  expect(sql).toContain('SUM(CASE WHEN loan_rate IS NOT NULL AND balance > 0 THEN balance END) > 0')
  expect(sql).toContain('COUNT(DISTINCT customer_id)')
  expect(sql).toContain('GROUP BY currency;')
  expect(sql).not.toMatch(/1 = 0|\x60|SUM\(loan_rate\)/)
  expect(()=>scopedSqlDraft(table,['b'],'aggregate')).toThrow('统计日')
  expect(()=>scopedSqlDraft(table,['ccy'],'aggregate')).toThrow('聚合口径')
  table.columns[2].fieldInfo!.weight='c'
  expect(()=>scopedSqlDraft(table,['r'],'aggregate',options)).toThrow('权重')
  expect(()=>scopedSqlDraft({...row,tableName:'select'},['b'],'fields')).toThrow('关键字')
})
