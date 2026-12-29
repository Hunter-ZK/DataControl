import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, createSSRApp, nextTick, type App } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import { http } from '@/api/client'
import type { Ticket } from '../corrections'
import { currentAdmin } from '../session'
import AdminHome from '../views/AdminHomeView.vue'
import CorrectionsView from '../views/CorrectionsView.vue'

const root='/admin/organization/corrections'
const ticket:Ticket={
  id:'t1',kind:'field',label:'统计时点',targetId:'d.signup_day',attribute:'字段说明',departmentId:'A',
  description:'字段说明与月度口径不一致',proposal:'按制度修订说明',status:'OPEN',revision:4,
  updatedAt:'2026-12-29T12:00:00Z',canReply:true,
  events:[{action:'reopen',note:'请核对最新制度',at:'2026-12-29T12:00:00Z'}],
}
const answered:Ticket={...ticket,status:'ANSWERED',revision:5,canReply:false,
  events:[...ticket.events,{action:'reply',note:'已复核，请看本期制度。',at:'2026-12-29T13:00:00Z'}]}
const page=(data:Ticket[],nextOffset:number|null=null)=>({data:{code:'OK',data,nextOffset}})
const failure=(status:number)=>({isAxiosError:true,response:{status}})
let app:App|undefined
const host=document.createElement('div')
const button=(label:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent?.includes(label))!
const textarea=()=>host.querySelector('textarea')
async function type(note:string){
  const box=textarea()!
  box.value=note
  box.dispatchEvent(new Event('input',{bubbles:true}))
  await nextTick()
}
async function mount(rows=[ticket],nextOffset:number|null=null){
  const get=vi.spyOn(http,'get').mockResolvedValue(page(rows,nextOffset))
  const post=vi.spyOn(http,'post').mockResolvedValue({data:{code:'OK',data:answered}})
  document.body.append(host)
  app=createApp(CorrectionsView)
  app.mount(host)
  await vi.waitFor(()=>expect(host.textContent).toContain(rows[0].label))
  return {get,post}
}
afterEach(()=>{
  app?.unmount()
  app=undefined
  currentAdmin.value=null
  host.remove()
  vi.restoreAllMocks()
})
describe('资产纠错管理',()=>{
  it('维护员独立进入纠错，平台管理员和无权账户不展示入口',async()=>{
    async function render(role:string,correctionManage:boolean,orgManage=false){
      currentAdmin.value={id:1,username:'test',displayName:'甲',role,scopedPilot:true,orgManage,correctionManage}
      const router=createRouter({history:createMemoryHistory(),routes:[{path:'/',component:AdminHome}]})
      return renderToString(createSSRApp(AdminHome).use(router).use(ElementPlus))
    }
    const maintainer=await render('SCOPED',true)
    expect(maintainer).toContain('资产纠错筛选')
    expect(maintainer).not.toContain('组织与权限管理')
    expect(maintainer).not.toContain('部门业务知识治理')
    expect(await render('SCOPED',false,true)).not.toContain('资产纠错')
    expect(await render('ADMIN',true)).not.toContain('资产纠错')
  })
  it('答复绑定当前版本，提交后重新获取待办，禁止重复提交',async()=>{
    const {get,post}=await mount()
    expect(get).toHaveBeenCalledWith(root,{params:{status:'OPEN',offset:0,limit:20}})
    expect(host.textContent).toContain('请核对最新制度')
    expect(button('提交答复').disabled).toBe(true)
    await type('   已复核，请看本期制度。 ')
    get.mockResolvedValueOnce(page([]))
    const send=button('提交答复')
    send.click()
    send.click()
    await vi.waitFor(()=>expect(host.textContent).toContain('当前没有待答复'))
    expect(post).toHaveBeenCalledOnce()
    expect(post).toHaveBeenCalledWith(root+'/t1/reply',{revision:4,note:'已复核，请看本期制度。'})
    expect(host.textContent).toContain('答复已提交')
  })
  it('按记录和版本暂存，自己提交及已答复记录均不可处理',async()=>{
    const {get,post}=await mount([ticket,{...ticket,id:'own',label:'本人提交',canReply:false}])
    await type('核对中')
    button('本人提交').click()
    await nextTick()
    expect(textarea()).toBeNull()
    button(ticket.label).click()
    await nextTick()
    expect(textarea()?.value).toBe('核对中')
    get.mockResolvedValueOnce(page([{...answered,canReply:true}]))
    button('已答复').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('已复核，请看本期制度。'))
    expect(textarea()).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })
  it('翻页使用服务端偏移量，切换全部时重置并省略状态参数，忽略迟到响应',async()=>{
    const {get}=await mount([ticket],20)
    let resolve!:(v:ReturnType<typeof page>)=>void
    get.mockReturnValueOnce(new Promise(r=>{resolve=r}))
    button('下一页').click()
    expect(get).toHaveBeenCalledWith(root,{params:{status:'OPEN',offset:20,limit:20}})
    get.mockResolvedValueOnce(page([answered]))
    button('全部记录').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('已复核，请看本期制度。'))
    expect(get).toHaveBeenLastCalledWith(root,{params:{offset:0,limit:20}})
    resolve(page([{...ticket,label:'旧筛选结果'}]))
    await nextTick()
    await nextTick()
    expect(host.textContent).not.toContain('旧筛选结果')
    expect(button('下一页').disabled).toBe(true)
  })
  it('处理冲突自动重读，无权后清空详情，网络错误不丢草稿',async()=>{
    const {get,post}=await mount()
    await type('等待确认')
    post.mockRejectedValueOnce(failure(500))
    button('提交答复').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('提交结果未确认'))
    expect(textarea()?.value).toBe('等待确认')
    post.mockRejectedValueOnce(failure(409))
    get.mockResolvedValueOnce(page([{...ticket,revision:6}]))
    button('提交答复').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('本次答复未提交'))
    expect(textarea()?.value).toBe('')
    await type('重新核对')
    post.mockRejectedValueOnce(failure(403))
    button('提交答复').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('权限或记录已变化'))
    expect(host.textContent).not.toContain(ticket.description)
    expect(textarea()).toBeNull()
    button('重新加载').click()
    await vi.waitFor(()=>expect(textarea()?.value).toBe(''))
  })
})
