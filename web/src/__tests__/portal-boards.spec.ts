import {createApp,defineComponent,h,nextTick,ref,type App} from 'vue'
import {it,expect,vi,afterEach} from 'vitest'
import InventoryBoard from '@/components/InventoryBoard.vue'
import MetricBoard from '@/components/MetricBoard.vue'
import CodeTree from '@/components/references/CodeTree.vue'
import {metricApi} from '@/api/metricLibrary'
import {assetReferences} from '@/api/assetReferences'
import type {AssetOverview} from '@/api/assetOverview'

const host=document.createElement('div')
let app:App
afterEach(()=>{app?.unmount();vi.restoreAllMocks()})
const button=(label:string)=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent?.trim()===label)!

it('跨页定位多级码值，按显式父级显示路径并限制渲染数量',async()=>{
  const items=[...Array.from({length:10400},(_,i)=>({value:'R'+i,name:'节点'+i})),
    {value:'01',name:'市',parentValue:'R9999'},{value:'0002',name:'目标区',parentValue:'01'}]
  const query=ref('目标区')
  app=createApp(defineComponent({setup:()=>()=>h(CodeTree,{items,query:query.value,onClear:()=>{query.value=''}})}))
  app.mount(host)
  expect(host.querySelectorAll('.entry')).toHaveLength(1)
  expect(host.textContent).toContain('节点9999 / 市')
  button('定位').click()
  await nextTick()
  expect(host.querySelector('.highlight')?.textContent).toContain('0002')
  expect(host.querySelectorAll('.entry').length).toBeLessThanOrEqual(20)
  button('全部收起').click()
  await nextTick()
  expect(host.textContent).not.toContain('目标区')
})

it('按字段量查看矩阵，点击后同时保留业务和层级，未启用指标不发请求',async()=>{
  vi.spyOn(assetReferences,'index').mockResolvedValue({data:[],total:4,nextOffset:null})
  const list=vi.spyOn(metricApi,'list')
  const navigate=vi.fn()
  const report={catalogs:[{code:'loan',name:'贷款',tables:2,fields:17}],
    matrix:[{catalog:'loan',layer:'DWS',tables:2,fields:17}]} as AssetOverview
  app=createApp(InventoryBoard,{report,metricsEnabled:false,onNavigate:navigate})
  app.mount(host)
  button('字段').click()
  await nextTick()
  const cell=host.querySelector<HTMLButtonElement>('td button')!
  expect(cell.textContent).toBe('17')
  cell.click()
  expect(navigate).toHaveBeenCalledWith('assets',{catalog:'loan',listLayer:'DWS'})
  expect(list).not.toHaveBeenCalled()
})

it('驾驶舱按天切换、频次筛选和主题下钻共用统计日期',async()=>{
  const period='2026-09-30'
  vi.spyOn(metricApi,'list').mockResolvedValue({data:[],total:0,topics:[],nextOffset:null})
  vi.spyOn(metricApi,'discovery').mockImplementation(async(_,days)=>({
    days,total:3,withResults:2,rankings:[],recent:[],kinds:{BASE:3},
    systems:[{code:'S1',name:'金融',count:3,topics:[{name:'信贷',count:3}]}],
    activity:Array.from({length:days},(_,i)=>({day:String(i),uses:i,views:i*2}))
  }))
  const browse=vi.fn()
  app=createApp(MetricBoard,{period,days:7,onBrowse:browse})
  app.mount(host)
  await vi.waitFor(()=>expect(host.querySelectorAll('.plot button')).toHaveLength(7))
  button('近 30 天').click()
  await vi.waitFor(()=>expect(host.querySelectorAll('.plot button')).toHaveLength(30))
  const select=host.querySelector('select')!
  select.value='COPY'
  select.dispatchEvent(new Event('change'))
  await vi.waitFor(()=>expect(metricApi.list).toHaveBeenLastCalledWith(
    {period,days:30,sort:'uses',usage:'COPY'},0,10,expect.any(AbortSignal)))
  host.querySelector<HTMLButtonElement>('details button')!.click()
  expect(browse).toHaveBeenCalledWith({period,days:30,usage:'COPY',systemCode:'S1',topic:'信贷'})
})
