import { createApp, nextTick } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import { http } from '@/api/client'
import type { Ledger, Snapshot } from '@/api/inventoryHistory'
import ScopedOverview from '@/components/ScopedOverview.vue'

const at='2026-12-30T08:00:00+08:00'
const totals={opening:3,closing:4,openingFields:3,closingFields:4,registered:1,assigned:0,retired:0,restored:0,
  inbound:0,outbound:0,changed:1,revisions:2,baseline:0,balance:0}
const result:Ledger={totals,groups:[{...totals,code:'green',name:'绿色贷款'}],at,total:1,earliest:'2025-10-01',
  missing:0,incompleteOpening:0,incompleteClosing:0,drift:0,rows:[{pointId:'v3',action:'字典修订',category:'changed',
    tableName:'DWS_GREEN',bizName:'绿色贷款余额',catalog:'绿色贷款',previous:null,fieldCount:1,at}]}
const detail:Snapshot={stamp:at,period:'2026-12-30',tableName:'DWS_GREEN',bizName:'绿色贷款余额',revision:3,
  action:'字典修订',category:'changed',assetId:'table',before:at,tableChanges:[],
  fields:[{name:'green_balance',cnName:'余额',state:'修改',changes:[{label:'单位',before:'万元',after:'元'}],facts:[]}],
  impact:{tables:[{assetId:'out',bizName:'贷款汇总',tableName:'SUM',columns:['amt'],depth:1}],
    metrics:[{id:'m',name:'绿色余额',code:'GREEN',evidence:'字段链路',underReview:false}],
    reports:[{itemId:'i',versionId:'v',name:'绿色贷款',reportCode:'G01',position:'A3',evidence:'字段链路',underReview:false}],
    metricsEnabled:true,truncated:false}}
const initialRange={from:'2026-12-01',to:'2026-12-31',history:{kind:'events',offset:0}}
const path='/scoped/overview/history'
afterEach(()=>vi.restoreAllMocks())

it('retains business drilldown and resolves only authorized targets at the effective cutoff',async()=>{
  const get=vi.spyOn(http,'get').mockImplementation(async url=>({data:{data:url===path?result:detail}}))
  const host=document.createElement('div'),onRange=vi.fn(),onAsset=vi.fn(),onNavigate=vi.fn()
  const app=createApp(ScopedOverview,{initialRange,onAsset,onRange,onNavigate})
  app.mount(host)
  const button=(part:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent?.includes(part))!
  try{
    await vi.waitFor(()=>expect(host.textContent).toContain('期初期末已核平'))
    host.querySelector<HTMLButtonElement>('[aria-label="绿色贷款 变更 1"]')!.click()
    await vi.waitFor(()=>expect(host.textContent).toContain('绿色贷款 · 变更'))
    expect(get).toHaveBeenLastCalledWith(path,expect.objectContaining({params:expect.objectContaining({catalog:'green',kind:'changed'})}))
    host.querySelector<HTMLButtonElement>('.inspect')!.click()
    await vi.waitFor(()=>expect(host.textContent).toContain('green_balance'))
    expect(host.textContent).toContain('万元')
    expect(get).toHaveBeenLastCalledWith(path+'/v3',expect.objectContaining({params:{period:'2026-12-30'}}))
    expect(onRange).toHaveBeenLastCalledWith({...initialRange,history:{pointId:'v3',kind:'changed',catalog:'green',offset:0}})
    button('贷款汇总').click()
    expect(onAsset).toHaveBeenCalledWith('out')
    button('绿色余额').click()
    expect(onNavigate).toHaveBeenCalledWith('metrics',{metricId:'m',period:detail.period})
    button('G01').click()
    expect(onNavigate).toHaveBeenCalledWith('reports',{itemId:'i',itemVersionId:'v',period:detail.period})
    get.mockRejectedValue(new Error('revoked'))
    window.dispatchEvent(new Event('focus'))
    await vi.waitFor(()=>expect(host.textContent).toContain('无法读取历史快照'))
    expect(host.textContent).not.toContain('green_balance')
    expect(host.textContent).not.toContain('DWS_GREEN')
  }finally{app.unmount()}
})

it('labels unknown coverage and suppresses identities for offline rows',async()=>{
  const get=vi.spyOn(http,'get').mockResolvedValue({data:{data:{...result,incompleteOpening:2,rows:[
    {...result.rows[0],tableName:null,bizName:null,pointId:null,fieldCount:null}]}}})
  const app=createApp(ScopedOverview,{initialRange:{from:initialRange.from,to:initialRange.to}})
  const host=document.createElement('div')
  app.mount(host)
  try{
    await nextTick()
    host.querySelectorAll<HTMLButtonElement>('.overview-modes button')[1].click()
    await vi.waitFor(()=>expect(host.textContent).toContain('2 张缺期初基线'))
    expect(host.textContent).toContain('仅维护岗可查')
    expect(host.textContent).not.toContain('期初期末已核平')
    expect(host.querySelector('.inspect')).toBeNull()
    expect(get).toHaveBeenLastCalledWith(path,expect.anything())
  }finally{app.unmount()}
})
