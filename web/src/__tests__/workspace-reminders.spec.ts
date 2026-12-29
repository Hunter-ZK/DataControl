import { afterEach, expect, it, vi } from 'vitest'
import { createApp, ref, type App } from 'vue'
import { reportApi, type Issue, type IssueReminder } from '@/api/scopedReports'
import { workApi, type WorkReminder } from '@/api/scopedWork'
import PortalAttention from '@/components/PortalAttention.vue'
import ReportWorkspace from '@/components/reports/ReportWorkspace.vue'

const access=ref({work:true,available:true})
vi.mock('@/api/portalCapabilities',()=>({useCapabilities:()=>({access,state:ref('ready')})}))
const host=document.createElement('div')
const button=(label:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent?.includes(label))!
const ticket:IssueReminder={id:'a',name:'合成口径',updatedAt:'2026-12-01T00:00:00Z',period:'2026-11-30',status:'OPEN'}
let app:App
afterEach(()=>{app.unmount();host.remove();access.value={work:true,available:true};vi.restoreAllMocks()})
function mount(view:App){
  app=view
  document.body.append(host)
  app.component('el-button',{template:'<button><slot/></button>'})
  app.component('el-tag',{template:'<span><slot/></span>'})
  app.component('el-input',{template:'<input/>'})
  app.directive('loading',{})
  view.mount(host)
}
it('按状态分别加载工单与待办，后续页有效，打开回执仅传 ID，撤销权限后移除任务',async()=>{
  const navigate=vi.fn()
  const tasks:WorkReminder[]=Array.from({length:21},(_,i)=>({id:'task'+i,kind:'extraction',status:'awaiting_input',revision:i+1,
    updatedAt:'2026-12-02T00:00:00Z'}))
  const jobs=vi.spyOn(workApi,'reminders').mockImplementation(async offset=>tasks.slice(offset,offset+21))
  vi.spyOn(reportApi,'reminders').mockImplementation(async status=>({
    code:'OK',total:1,nextOffset:null,data:[status==='OPEN'?ticket:{...ticket,id:'b',status,stage:'CORRECTED'}],
  }))
  mount(createApp(PortalAttention,{onNavigate:navigate}))
  await vi.waitFor(()=>expect(host.textContent).toContain('待处理 21+'))
  button('展开').click()
  await vi.waitFor(()=>expect(button('加载更多')).toBeTruthy())
  button('加载更多').click()
  await vi.waitFor(()=>expect(host.textContent).toContain('待处理 22'))
  expect(jobs).toHaveBeenLastCalledWith(20)
  button('纠错结果').click()
  await vi.waitFor(()=>expect(host.textContent).toContain('已更正'))
  button('已更正').click()
  expect(navigate).toHaveBeenCalledWith('home',{issueId:'b'})
  access.value={work:false,available:true}
  await vi.waitFor(()=>expect(host.textContent).toContain('待处理 1'))
  expect(jobs).toHaveBeenCalledTimes(2)
  expect(host.textContent).not.toContain('取数草案')
})
it('打开工单时按本人权限重读，回执 ID 错位时清除原内容',async()=>{
  const item:Issue={...ticket,reason:'需人工核实的口径',versionId:'v1',itemId:'x',resolution:'核实完成',revision:2,createdAt:ticket.updatedAt}
  const get=vi.spyOn(reportApi,'issues').mockResolvedValue({code:'OK',data:[item],total:1,nextOffset:null})
  mount(createApp(ReportWorkspace,{mode:'home',initial:{issueId:'a'}}))
  await vi.waitFor(()=>expect(host.querySelector('.target')?.textContent).toContain(item.reason))
  expect(get).toHaveBeenCalledWith(0,'a')
  expect(document.activeElement).toBe(host.querySelector('.target'))
  get.mockResolvedValue({code:'OK',data:[{...item,id:'wrong'}],total:1,nextOffset:null})
  button('刷新').click()
  await vi.waitFor(()=>expect(host.querySelector('[role="alert"]')).not.toBeNull())
  expect(host.textContent).not.toContain(item.reason)
})
