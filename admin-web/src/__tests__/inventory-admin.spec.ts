import { createApp, nextTick } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import { http } from '@/api/client'
import { currentAdmin } from '../session'
import AdminHome from '../views/AdminHomeView.vue'
import InventoryAdmin from '../components/InventoryAdmin.vue'

const endpoint='/admin/organization/inventory'
const row={id:'tbl',tableName:'LOAN',bizName:'贷款余额',status:'ONLINE',catalog:'group',revision:4,at:'2026-12-30T00:00:00Z'}
const directory={departments:[{id:'a',name:'贷款部'}],departmentId:'a',catalogs:{group:'余额',micro:'小微'},items:[row],more:false}
afterEach(()=>{vi.restoreAllMocks();currentAdmin.value=null})

it('opens inventory directly without giving the maintenance role any other admin features',async()=>{
  const get=vi.spyOn(http,'get').mockResolvedValue({data:{data:directory}})
  const router=createRouter({history:createMemoryHistory(),routes:[{path:'/',component:AdminHome}]})
  currentAdmin.value={id:1,username:'staff',displayName:'维护',role:'SCOPED',scopedPilot:true,inventoryManage:true,correctionManage:false}
  const host=document.createElement('div')
  const app=createApp(AdminHome).use(router).use(ElementPlus)
  app.mount(host)
  try{
    await vi.waitFor(()=>expect(host.textContent).toContain('贷款余额'))
    expect(host.textContent).toContain('目录归类与快照')
    expect(host.textContent).not.toMatch(/资产纠错|组织与权限|业务知识/)
    expect(get).toHaveBeenCalledWith(endpoint,expect.anything())
    currentAdmin.value.inventoryManage=false
    await nextTick()
    expect(host.textContent).not.toContain('贷款余额')
    expect(host.textContent).toContain('没有可用的管理权限')
  }finally{app.unmount();host.remove()}
})

it('sends the displayed revision for moves and performs reconciliation at department scope',async()=>{
  vi.spyOn(http,'get').mockResolvedValue({data:{data:directory}})
  const post=vi.spyOn(http,'post').mockResolvedValue({data:{data:{checked:5,recorded:1}}})
  const host=document.createElement('div')
  document.body.appendChild(host)
  const app=createApp(InventoryAdmin)
  app.mount(host)
  const click=(label:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent===label)!.click()
  try{
    await vi.waitFor(()=>expect(host.textContent).toContain('贷款余额'))
    click('调整业务')
    await nextTick()
    const choice=host.querySelector('select')!
    choice.value='micro'
    choice.dispatchEvent(new Event('change'))
    await nextTick()
    click('确认调整')
    await vi.waitFor(()=>expect(host.textContent).toContain('已转至「小微」'))
    expect(post).toHaveBeenCalledWith(endpoint+'/classify',{datasetId:'tbl',previous:'group',destination:'micro',revision:4,departmentId:'a'})
    click('核对当前快照')
    await vi.waitFor(()=>expect(host.textContent).toContain('新增 1 份观测记录'))
    expect(post).toHaveBeenCalledWith(endpoint+'/reconcile',{departmentId:'a'})
  }finally{app.unmount();host.remove()}
})
