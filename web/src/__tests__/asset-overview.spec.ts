import { createApp, nextTick } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import { http } from '@/api/client'
import { calendarRange, chartBuckets, type AssetOverview } from '@/api/assetOverview'
import ScopedOverview from '@/components/ScopedOverview.vue'

const initialRange={from:'2026-12-01',to:'2026-12-31'}
function response(label='月度汇总'){
  const data:AssetOverview={
    catalogs:[{code:'green',name:'绿色贷款',pending:false,tables:7,fields:83,
      active:1,added:1,changed:1,changes:2,missing:1,unknown:0}],
    layers:[{code:'DWS',total:7}],trend:[{day:'2026-12-01',added:1,changed:1}],
    lastKnown:'2026-12-03',total:1,items:[{assetId:'ref',tableName:'DWS_GREEN',bizName:label,
      catalog:'green',layer:'DWS',registered:'2026-12-01',firstChange:'2026-12-01',
      changes:2,lastDate:'2026-12-03',lastType:'口径修订'}]
  }
  return {data:{data}}
}
function start(){
  const host=document.createElement('div'), onRange=vi.fn(),onAsset=vi.fn()
  const app=createApp(ScopedOverview,{initialRange,onRange,onAsset})
  app.mount(host)
  const click=(selector:string)=>host.querySelector<HTMLButtonElement>(selector)!.click()
  return {app,host,onRange,onAsset,click}
}
afterEach(()=>vi.restoreAllMocks())

it('calculates inclusive ranges in Beijing, includes quiet days and preserves unique totals',()=>{
  const instant=Date.parse('2024-02-29T16:00:00Z')
  expect(calendarRange('last',instant)).toEqual({from:'2024-02-01',to:'2024-02-29'})
  expect(calendarRange(7,instant)).toEqual({from:'2024-02-24',to:'2024-03-01'})
  const buckets=chartBuckets(initialRange,[{day:initialRange.from,added:5,changed:1},{day:initialRange.to,added:2,changed:3}])
  expect(buckets[0]).toMatchObject({from:initialRange.from,added:5})
  expect(buckets[1].added).toBe(0)
  expect(buckets[buckets.length-1]).toMatchObject({to:initialRange.to,changed:3})
  expect(buckets.reduce((n,b)=>n+b.changed,0)).toBe(4)
})

it('links a business and a period to distinct tables and their history by stable ID',async()=>{
  const get=vi.spyOn(http,'get').mockResolvedValue(response())
  const {app,host,onRange,onAsset,click}=start()
  try{
    await vi.waitFor(()=>expect(host.textContent).toContain('其中 1 张既新增又变更'))
    expect(host.textContent).toContain('1 张表缺首次登记凭证')
    expect(host.textContent).toContain('共修订 2 次')
    click('.business .changed.row-bar')
    await vi.waitFor(()=>expect(onRange).toHaveBeenLastCalledWith({...initialRange,catalog:'green',kind:'changed',offset:0}))
    expect(get).toHaveBeenLastCalledWith('/scoped/overview',expect.objectContaining({
      params:{...initialRange,catalog:'green',kind:'changed',limit:10,offset:0}
    }))
    click('.ledger td button')
    expect(onAsset).toHaveBeenCalledWith('ref')
    const from=host.querySelector<HTMLInputElement>('[aria-label="开始日期"]')!
    from.value='2027-01-01'
    from.dispatchEvent(new Event('input'))
    await nextTick()
    expect(host.querySelector<HTMLButtonElement>('button.primary')?.disabled).toBe(true)
    expect(get).toHaveBeenCalledTimes(2)
  }finally{app.unmount()}
})

it('restores the business, filter and page from a table and retries if that page no longer exists',async()=>{
  const empty=response()
  empty.data.data.items=[]
  const get=vi.spyOn(http,'get').mockResolvedValueOnce(empty).mockResolvedValueOnce(response())
  const selection={...initialRange,catalog:'green',kind:'changed' as const,offset:10}
  const host=document.createElement('div')
  const onRange=vi.fn()
  const app=createApp(ScopedOverview,{initialRange:selection,onRange})
  app.mount(host)
  try{
    await vi.waitFor(()=>expect(host.textContent).toContain('月度汇总'))
    expect(get.mock.calls.map(([,config])=>config?.params)).toEqual([
      {...selection,limit:10},{...selection,limit:10,offset:0}
    ])
    expect(onRange).toHaveBeenLastCalledWith({...selection,offset:0})
  }finally{app.unmount()}
})

it('drops out-of-order responses and clears the previous projection on revocation',async()=>{
  let done!:(value:unknown)=>void
  const delayed=new Promise(resolve=>{done=resolve})
  const get=vi.spyOn(http,'get').mockReturnValueOnce(delayed as ReturnType<typeof http.get>)
    .mockResolvedValueOnce(response('当前范围')).mockRejectedValueOnce(Error('unavailable'))
  const {app,host,click}=start()
  try{
    click('.preset button')
    await vi.waitFor(()=>expect(host.textContent).toContain('当前范围'))
    done(response('过期资产'))
    await delayed
    await nextTick()
    expect(host.textContent).not.toContain('过期资产')
    window.dispatchEvent(new Event('focus'))
    await vi.waitFor(()=>expect(host.textContent).toContain('暂时无法读取'))
    expect(host.textContent).not.toContain('当前范围')
    expect(get).toHaveBeenCalledTimes(3)
  }finally{app.unmount()}
})
