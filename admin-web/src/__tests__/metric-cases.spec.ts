import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, nextTick, type App } from 'vue'
import { http } from '@/api/client'
import MetricCaseReview from '../components/MetricCaseReview.vue'

const path='/admin/organization/metric-cases'
const row={id:'c1',title:'机构余额月报',departmentId:'a1',departmentName:'信贷部',revision:2,status:'PENDING',period:'2026-09-30',
  target:{period:'2026-09-30',timeBehavior:'SNAPSHOT',frequency:'MONTH',dimensions:['机构'],geography:'机构所在地',unit:'元'},
  rollup:[],flags:[] as string[],events:[],excluded:[],reasons:[],mine:false,scope:'仅包含月末在账贷款。',rationale:'符合月末时点需求。'}
let app:App
const host=document.createElement('div')
const button=(name:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent?.trim()===name)!
async function mount(overrides:Partial<typeof row>={},actions=['review']){
  const current={...row,...overrides}
  const get=vi.spyOn(http,'get').mockResolvedValueOnce({data:{data:[current],nextOffset:null}})
    .mockResolvedValueOnce({data:{data:current}}).mockResolvedValue({data:{data:[],nextOffset:null}})
  const post=vi.spyOn(http,'post').mockResolvedValue({data:{code:'OK'}})
  const unavailable=vi.fn()
  document.body.append(host)
  app=createApp(MetricCaseReview,{department:'a1',userId:42,actions,onUnavailable:unavailable})
  app.mount(host)
  if(actions.includes('review'))await vi.waitFor(()=>expect(host.textContent).toContain(row.rationale))
  return {get,post,unavailable}
}
const note='按月末时点，原有机构粒度可以沿用。'
async function write(){
  const box=host.querySelector('textarea')!
  box.value=note
  box.dispatchEvent(new Event('input'))
  await nextTick()
}
afterEach(()=>{
  app.unmount()
  host.remove()
  vi.restoreAllMocks()
})
describe('部门审核复用案例',()=>{
  it('审核人按部门检索，填写要求并绑定版本，提交后刷新队列',async()=>{
    const {get,post}=await mount()
    expect(get).toHaveBeenCalledWith(path,expect.objectContaining({
      params:{departmentId:'a1',status:'PENDING',q:'',offset:0,limit:10}}))
    expect(button('核准共享').disabled).toBe(true)
    await write()
    const send=button('核准共享')
    send.click()
    send.click()
    await vi.waitFor(()=>expect(host.textContent).toContain('无待审核案例'))
    expect(post).toHaveBeenCalledOnce()
    expect(post).toHaveBeenCalledWith(path+'/c1/decision',{action:'approve',note,revision:2},
      expect.objectContaining({params:{departmentId:'a1'}}))
    expect(host.textContent).toContain('已核准')
  })
  it('变更时只可退回，权限撤销后清空详情和意见',async()=>{
    const {post,unavailable}=await mount({flags:['版本有调整']})
    post.mockRejectedValueOnce({isAxiosError:true,response:{status:403}})
    await write()
    expect(button('核准共享').disabled).toBe(true)
    button('退回补充').click()
    await vi.waitFor(()=>expect(unavailable).toHaveBeenCalledOnce())
    expect(host.textContent).not.toContain(row.title)
    expect(host.querySelector('textarea')).toBeNull()
  })
  it('禁止本人审核',async()=>{
    await mount({mine:true})
    expect(button('核准共享')).toBeUndefined()
    expect(host.textContent).toContain('本人提交')
  })
  it('无审核权不发请求',async()=>{
    const {get}=await mount({},['author'])
    expect(get).not.toHaveBeenCalled()
  })
})
