import { afterEach, expect, it, vi } from 'vitest'
import { createApp, h, nextTick, type App, type SetupContext } from 'vue'
import { assetReferences, type PolicyItem, type ReferenceMode, type ReferenceSummary } from '@/api/assetReferences'
import AssetReferences from '@/components/AssetReferences.vue'

const host=document.createElement('div')
let app:App
function mount(mode:ReferenceMode,initial:Record<string,unknown>={}){
  const remember=vi.fn(), navigate=vi.fn()
  app=createApp(AssetReferences,{mode,initial,onRemember:remember,onNavigate:navigate})
  app.component('ElButton',{setup:(_:unknown,ctx:SetupContext)=>()=>h('button',{type:'button'},ctx.slots.default?.())})
  app.mount(host)
  return {remember,navigate}
}
const summary:ReferenceSummary={key:'DC-REF',name:'地市',departmentId:'a1',department:'统计部',bindings:2,tables:2}
const field={datasetId:'green',tableName:'DWS_GREEN',bizName:'绿色贷款',layerCode:'DWS',
  columnId:'col',columnName:'region',cnName:'客户地区',dataType:'STRING'}
function mockIndex(row:ReferenceSummary){
  return vi.spyOn(assetReferences,'index').mockResolvedValue({
    data:[row],nextOffset:null,total:1,domains:[{code:'green',name:'绿色贷款'}],
  })
}
function findButton(text:string){
  return Array.from(host.querySelectorAll('button')).find(el=>el.textContent?.includes(text))!
}
function fill(el:HTMLInputElement | HTMLTextAreaElement,value:string){
  el.value=value
  el.dispatchEvent(new Event('input'))
}
afterEach(()=>{app?.unmount();host.replaceChildren();vi.restoreAllMocks()})

it('filters standards by actual usage then drills into a variant without treating differences as violations',async()=>{
  const index=mockIndex({...summary,units:2,domains:2})
  const bindings=vi.spyOn(assetReferences,'bindings').mockResolvedValue({
    data:[field],total:1,nextOffset:null,values:[],profile:{
      unit:{count:2,items:[{value:'元',fields:1},{value:'万元',fields:1}]},
      definition:{count:1,items:[{value:'核对统计日的归属地。',fields:2}]},
    },
  })
  const {remember,navigate}=mount('standards')
  await vi.waitFor(()=>expect(host.textContent).toContain('核对统计日的归属地'))
  expect(host.textContent).toContain('计量单位存在差异')
  const domain=host.querySelector<HTMLSelectElement>('.directory-options select')!
  domain.value='green'
  domain.dispatchEvent(new Event('change'))
  await vi.waitFor(()=>expect(bindings).toHaveBeenCalledTimes(2))
  expect(index.mock.calls.slice(-1)[0]?.[6]).toMatchObject({domain:'green',facets:true})
  host.querySelector<HTMLButtonElement>('[aria-label="筛选计量单位为万元"]')!.click()
  await vi.waitFor(()=>expect(host.textContent).toContain('当前筛选'))
  expect(bindings.mock.calls.slice(-1)[0]?.[5]).toEqual({attribute:'unit',variant:'万元'})
  host.querySelector<HTMLButtonElement>('.field-list .field')!.click()
  expect(remember).toHaveBeenCalledWith(expect.objectContaining({
    referenceDomain:'green',referenceFocus:{attribute:'unit',variant:'万元'},
  }))
  expect(navigate).toHaveBeenCalledWith('assets',{assetId:'green',fieldId:'col',returnTo:'standards'})
})

it('uses the selected codebook for exact local batch checks, preserving case and leading zeros',async()=>{
  mockIndex({...summary,valueCount:3,valueMatches:1})
  const bindings=vi.spyOn(assetReferences,'bindings').mockResolvedValue({
    data:[field],total:1,nextOffset:null,values:[
      {value:'01',name:'东部'},{value:'02',name:'东部'},{value:'CNY',name:'人民币'},
    ],
  })
  mount('codes',{q:'人民币',referenceKey:'DC-REF',referenceDept:'a1'})
  await vi.waitFor(()=>expect(host.querySelector('.value-list')?.textContent).toContain('CNY'))
  expect(host.querySelector('.value-list')?.textContent).not.toContain('东部')
  const batch=host.querySelector('textarea')!
  fill(batch,'01,1,东部，CNY,cny,01')
  await nextTick()
  expect(host.textContent).toContain('核对 5 项 · 未匹配 2 项 · 多项匹配 1 项')
  expect(host.textContent).toContain('01 · 东部 / 02 · 东部')
  fill(batch,Array.from({length:51},(_,i)=>String(i)).join(','))
  await nextTick()
  expect(host.textContent).toContain('已暂停核对')
  expect(bindings).toHaveBeenCalledTimes(1)
})

it('keeps the applied date and historical cutoff when switching perspectives or opening a topic and report',async()=>{
  const period='2026-11-30',asOf='2026-12-01T00:00:00Z'
  mockIndex({...summary,key:'合成制度',clauses:1,reports:2,topics:1})
  const item:PolicyItem={itemId:'m',itemCode:'LOAN',versionId:'v1',datasetId:'green',version:1,
    name:'地区贷款余额',reportCode:'M01',reportName:'月报',position:'B12',formVersion:'2026.1',
    clause:'第一条 按所在地归集。',validFrom:'2026-01-01',validTo:null,underReview:false,topic:'金融统计'}
  const clauses=vi.spyOn(assetReferences,'clauses').mockResolvedValue({
    data:[item,{...item,reportCode:'Q01',reportName:'季报',itemId:'q',versionId:'v2',underReview:true}],
    total:2,nextOffset:null,
  })
  const {navigate}=mount('definitions',{period,asOf})
  await vi.waitFor(()=>expect(host.querySelector('.clause')).not.toBeNull())
  expect(host.querySelectorAll('.clause')).toHaveLength(1)
  fill(host.querySelector('input[type=date]')!,'2026-12-31')
  findButton('按专题查条款').click()
  await vi.waitFor(()=>expect(findButton('查看完整专题')).toBeDefined())
  expect(clauses.mock.calls.slice(-1)[0]?.[4]).toBe('topic')
  expect(host.textContent).toContain('正在核定')
  findButton('查看完整专题').click()
  expect(navigate).toHaveBeenCalledWith('reports',{period,asOf,topic:'金融统计'})
  findButton('查看表项').click()
  expect(navigate).toHaveBeenCalledWith('reports',expect.objectContaining({period,asOf,itemId:'m',originVersionId:'v1'}))
})

it('drops old names, code mappings and details when focus recheck loses access',async()=>{
  mockIndex(summary)
  vi.spyOn(assetReferences,'bindings').mockResolvedValueOnce({
    data:[field],total:1,nextOffset:null,values:[{value:'CNY',name:'人民币'}],
  }).mockRejectedValueOnce({isAxiosError:true,response:{status:404}})
  mount('codes')
  await vi.waitFor(()=>expect(host.textContent).toContain('人民币'))
  window.dispatchEvent(new Event('focus'))
  await vi.waitFor(()=>expect(host.textContent).toContain('权限'))
  expect(host.textContent).not.toContain('人民币')
  expect(host.textContent).not.toContain('DC-REF')
})
