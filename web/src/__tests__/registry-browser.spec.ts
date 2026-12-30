import {afterEach,expect,it,vi} from 'vitest'
import {createApp,type App} from 'vue'
import AssetReferences from '@/components/AssetReferences.vue'
import {registryApi,type RecordDetail} from '@/api/referenceRegistry'
import {assetReferences} from '@/api/assetReferences'

const host=document.createElement('div')
let app:App
const nov='2026-11-10', asOf='2026-12-12T15:45:00Z'
function detail():RecordDetail{
  const version={id:'c2',version:2,validFrom:'2026-11-01',validTo:null,active:true,retirement:false,publishedAt:asOf}
  return {
    ...version,kind:'codes',code:'DC-AREA',name:'地区',department:'统计部',departmentId:'a',domain:'地区贷款',
    versions:[version,{...version,id:'c1',version:1,active:false,validFrom:'2026-01-01'}],previousVersion:1,
    previousValues:[{value:'01',name:'原称'},{value:'02',name:'旧区'}],
    spec:{...version,name:'地区',kind:'codes',code:'DC-AREA',domain:'地区贷款',source:'演练通知',
      scope:'月季报',definition:'按机构所在地填报',reason:'调整地区',dataType:'',codeTable:'',unit:'',
      values:[{value:'01',name:'新区'},{value:'03',name:'待分类'}],clauses:[]},
  }
}
function mount(row:RecordDetail){
  const navigate=vi.fn(),remember=vi.fn()
  const list=vi.spyOn(registryApi,'list').mockResolvedValue({data:[row],total:1,domains:[row.domain]})
  const get=vi.spyOn(registryApi,'detail').mockResolvedValue(row)
  const legacy=vi.spyOn(assetReferences,'index')
  app=createApp(AssetReferences,{mode:row.kind,initial:{registry:true,period:nov,asOf,withinDept:'a'},
    onNavigate:navigate,onRemember:remember})
  app.component('ElButton',{render:()=>null})
  app.mount(host)
  return {list,get,navigate,remember,legacy}
}
afterEach(()=>{app?.unmount();host.replaceChildren();vi.restoreAllMocks()})

it('compares published values without losing zeros and clears stale data when authorization changes',async()=>{
  const {list,get,legacy}=mount(detail())
  await vi.waitFor(()=>expect(host.textContent).toContain('改义 · 01'))
  expect(host.textContent).toContain('移除 · 02')
  expect(host.textContent).toContain('新增 · 03')
  expect(legacy).not.toHaveBeenCalled()
  expect(list.mock.calls[0]?.[0]).toMatchObject({departmentId:'a',period:nov,asOf})
  get.mockRejectedValueOnce({isAxiosError:true,response:{status:404}})
  host.querySelectorAll<HTMLButtonElement>('.history button')[1]!.click()
  await vi.waitFor(()=>expect(host.querySelector('[role="alert"]')).toBeTruthy())
  expect(get.mock.calls[1]?.[0]).toBe('c1')
  expect(host.textContent).not.toContain('演练通知')
  expect(host.textContent).not.toContain('原称')
})

it('keeps filters and field coordinates when drilling from standard differences',async()=>{
  const row=detail()
  row.kind=row.spec.kind='standards'
  row.spec.dataType='DECIMAL'
  row.bindings={total:4,different:1,fields:[{datasetId:'asset',columnId:'col',columnName:'amount',
    tableName:'loan',bizName:'贷款',dataType:'DECIMAL',unit:'万元',differences:[{attribute:'单位',expected:'元',actual:'万元'}]}]}
  const {get,navigate,remember}=mount(row)
  await vi.waitFor(()=>expect(host.textContent).toContain('登记为 万元'))
  host.querySelector<HTMLInputElement>('article input[type=checkbox]')!.dispatchEvent(new Event('change'))
  await vi.waitFor(()=>expect(get).toHaveBeenCalledTimes(2))
  await vi.waitFor(()=>expect(host.querySelector('.field button')).toBeTruthy())
  expect(get.mock.calls[1]?.[2]).toBe(true)
  host.querySelector<HTMLButtonElement>('.field button')!.click()
  expect(navigate).toHaveBeenCalledWith('assets',expect.objectContaining({assetId:'asset',fieldId:'col',period:nov,asOf}))
  expect(remember).toHaveBeenCalledWith(expect.objectContaining({registry:true,registryId:'c2',registryMismatches:true}))
})

it('follows an explicit clause to the visible dated form version',async()=>{
  const row=detail()
  row.kind=row.spec.kind='definitions'
  row.spec.clauses=[{number:'第二条',text:'按客户所在地'}]
  row.reports=[{number:'第二条',itemId:'i',versionId:'iv',datasetId:'d',position:'A2',reportCode:'M01',
    itemCode:'LOAN',name:'贷款余额',version:2,topic:'月报',citationMatches:false,underReview:false}]
  const {navigate}=mount(row)
  await vi.waitFor(()=>expect(host.textContent).toContain('来源或摘录有差异'))
  host.querySelector<HTMLButtonElement>('.clause button')!.click()
  expect(navigate).toHaveBeenCalledWith('reports',expect.objectContaining({itemId:'i',itemVersionId:'iv',period:nov,asOf}))
})
