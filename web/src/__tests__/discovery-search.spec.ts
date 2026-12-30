import { afterEach, expect, it, vi } from 'vitest'
import { createApp, type App } from 'vue'
import { http } from '@/api/client'
import { groups } from '@/api/portalNavigation'
import DiscoverySearch from '@/components/DiscoverySearch.vue'

const host=document.createElement('div')
const day='2026-09-30'
let app:App
const go=vi.fn()
function mount(metricsEnabled=true){
  document.body.append(host)
  app=createApp(DiscoverySearch,{initial:{q:'贷款',period:day},metricsEnabled,onNavigate:go})
  app.mount(host)
}
afterEach(()=>{app?.unmount();host.remove();go.mockClear();vi.restoreAllMocks()})
const data:Record<string,unknown>={
  datasets:{assetId:'dataset',bizName:'月度汇总',tableName:'monthly',matchedFields:[{assetId:'field',columnName:'balance'}]},
  metrics:{id:'metric',name:'期末贷款余额',timeBehavior:'SNAPSHOT',unit:'元'},
  'reports/items':{itemId:'item',name:'季末金额',reportCode:'Q01',position:'C9',versionId:'v3'},
  'references/standards':{key:'STD01',departmentId:'d1',department:'业务部',tables:3,bindings:5},
  'references/codes':{key:'CUR',departmentId:'d1',department:'业务部',tables:2,bindings:2},
  'references/definitions':{key:'合成指引',departmentId:'d1',department:'业务部',bindings:4,clauses:2,reports:2},
}
const response=(path:string)=>({data:{data:[data[path.replace('/scoped/','')]],total:9}})
function click(text:string){
  const b=Array.from(host.querySelectorAll<HTMLButtonElement>('button')).find(x=>x.textContent?.includes(text))
  expect(b).toBeTruthy()
  b!.click()
}
it('侧栏只保留目录，全局搜索按业务对象分组并保留日期和定位标识',async()=>{
  expect(groups.flatMap(g=>g.items.map(i=>i.key))).not.toContain('search')
  const get=vi.spyOn(http,'get').mockImplementation(async path=>response(path))
  mount()
  await vi.waitFor(()=>expect(host.querySelectorAll('article')).toHaveLength(5))
  expect(get).toHaveBeenCalledTimes(5)
  expect(get.mock.calls.some(([url])=>url.includes('standards'))).toBe(false)
  for(const [url,options] of get.mock.calls){
    expect(url.startsWith('/scoped/')).toBe(true)
    expect((options?.params as {period?:string})?.period).toBe(/metrics|reports|definitions/.test(url)?day:undefined)
  }
  click('balance')
  expect(go).toHaveBeenLastCalledWith('assets',{assetId:'dataset',fieldId:'field',detailTab:'columns',period:day})
  click('季末金额')
  expect(go).toHaveBeenLastCalledWith('reports',{itemId:'item',itemVersionId:'v3',period:day})
  click('合成指引')
  expect(go).toHaveBeenLastCalledWith('definitions',{referenceKey:'合成指引',referenceDept:'d1',withinDept:'d1',q:'贷款',period:day})
  click('表与字段')
  expect(go).toHaveBeenLastCalledWith('search',expect.objectContaining({q:'贷款',tableResults:true}))
})
it('不请求关闭的指标库，单项服务故障不清空其他结果，迟到的响应不能覆盖新查询',async()=>{
  let release!:(value:unknown)=>void
  const old=new Promise(resolve=>{release=resolve})
  const get=vi.spyOn(http,'get').mockImplementation(async (path,options)=>{
    if(path.endsWith('/codes'))throw new Error()
    if(path.endsWith('/datasets') && (options?.params as {q:string})?.q==='贷款')return await old
    return response(path)
  })
  mount(false)
  const input=host.querySelector<HTMLInputElement>('input[type=search]')!
  input.value='月度'
  input.dispatchEvent(new Event('input'))
  host.querySelector('form')!.dispatchEvent(new Event('submit',{cancelable:true}))
  await vi.waitFor(()=>expect(host.textContent).toContain('月度汇总'))
  release({data:{data:[{assetId:'old',tableName:'已撤销'}],total:1}})
  await new Promise(r=>setTimeout(r,0))
  expect(host.textContent).not.toContain('已撤销')
  expect(host.textContent).toContain('暂不可用')
  expect(get.mock.calls.some(([url])=>url.endsWith('metrics'))).toBe(false)
})
