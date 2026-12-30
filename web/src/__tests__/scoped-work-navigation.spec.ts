import { afterEach, expect, it, vi } from 'vitest'
import { createApp, type App } from 'vue'
import { http } from '@/api/client'
import { workApi, type WorkDetail } from '@/api/scopedWork'
import ScopedAgentPanel from '@/components/ScopedAgentPanel.vue'

const host=document.createElement('div')
let app:App
const mockTask:WorkDetail={
  id:'notification-target',kind:'extraction',datasetId:'synthetic',question:'合成字段定位',status:'completed',
  revision:1,version:1,updatedAt:'2026-01-08T00:00:00Z',attempt:1,fields:[],events:[],
  sqlBefore:null,sqlAfter:null,error:null,itemId:null,period:null,result:null,
}
function mount(capabilities:string[], asOf?:string){
  vi.spyOn(http,'get').mockImplementation(async path=>({data:{code:'OK',data:path.endsWith('/status')?
    {v2:true,available:true,model:false,work:true,capabilities}:[]}}))
  vi.spyOn(workApi,'list').mockImplementation(async (_offset,bucket)=>{
    const pending:WorkDetail={...mockTask,id:'second',question:'另一条任务',status:'awaiting_input'}
    return {code:'OK',data:bucket==='todo'?[pending]:[mockTask,pending],nextOffset:null}
  })
  vi.spyOn(workApi,'detail').mockResolvedValue(mockTask)
  document.body.append(host)
  app=createApp(ScopedAgentPanel,{initialWork:true,initialWorkId:mockTask.id,asOf})
  app.component('el-button',{template:'<button><slot/></button>'})
  app.mount(host)
}
afterEach(()=>{app.unmount();host.remove();vi.restoreAllMocks()})
it('通知中的任务经身份和详情接口复核后打开，筛选请求带上待处理状态',async()=>{
  mount(['guidance','technical','task'])
  await vi.waitFor(()=>expect(host.querySelector('.workspace h3')?.textContent).toBe(mockTask.question),{timeout:4000})
  expect(workApi.detail).toHaveBeenCalledWith(mockTask.id)
  expect(host.querySelectorAll('.job')).toHaveLength(2)
  host.querySelectorAll<HTMLButtonElement>('.job-filters button')[1].click()
  await vi.waitFor(()=>expect(host.querySelectorAll('.job')).toHaveLength(1))
  expect(host.querySelector('.job')?.textContent).toContain('另一条任务')
  expect(workApi.list).toHaveBeenLastCalledWith(0,'todo',undefined)
  host.querySelector<HTMLButtonElement>('nav button')!.click()
  await vi.waitFor(()=>expect(host.querySelector('.welcome')).not.toBeNull())
})
it.each([
  {capabilities:['guidance','task'],asOf:undefined},
  {capabilities:['guidance','technical'],asOf:undefined},
  {capabilities:['guidance','task','technical'],asOf:'2026-01-02T00:00:00Z'},
])('仅有任务入口不能越过授权或历史截止日 $capabilities $asOf',async({capabilities,asOf})=>{
  mount(capabilities,asOf)
  await vi.waitFor(()=>expect(host.querySelector('.welcome')).not.toBeNull())
  expect(workApi.list).not.toHaveBeenCalled()
  expect(workApi.detail).not.toHaveBeenCalled()
})
