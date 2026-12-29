import { afterEach, expect, it, vi } from 'vitest'
import { createApp, type App } from 'vue'
import { planApi, type JointPlan } from '@/api/contractPlans'
import type { Reference } from '@/api/extractionSpec'
import ComposePlans from '@/components/agent/ComposePlans.vue'
const day='2026-09-30'
function source(id:string):Reference {
  return {id,period:day,kind:'plan',receipt:id.repeat(64),input:{
    period:day,mode:'fields',profile:'developer',datasetId:'monthly',relationId:id,contractId:'1',fieldIds:['x'],targetFieldIds:['y']}}
}
const host=document.createElement('div')
const draft:JointPlan={sql:'SELECT synthetic',status:'ready',sqlExecuted:false,period:day,
  receipt:'c'.repeat(64),topology:'shared_source',summary:'未执行',expiresAt:new Date(Date.now()+60000).toISOString(),evidence:[]}
let app:App
afterEach(()=>{app.unmount();vi.restoreAllMocks();vi.unstubAllGlobals()})
it.each([true,false])('rechecks both bindings before copying and clears changed results, same=%s',async same=>{
  const writeText=vi.fn().mockResolvedValue(undefined)
  vi.stubGlobal('navigator',{clipboard:{writeText}})
  const items=[source('a'),source('b')]
  const api=vi.spyOn(planApi,'compose').mockResolvedValueOnce(draft).mockResolvedValueOnce(
    same?draft:{...draft,sql:'changed'})
  app=createApp(ComposePlans,{day,items})
  app.mount(host)
  host.querySelector('button')!.click()
  await vi.waitFor(()=>expect(host.querySelector('pre')).not.toBeNull())
  host.querySelectorAll('button')[1].click()
  await vi.waitFor(()=>expect(host.textContent).toContain(same?'已复制':'未通过'))
  expect(api).toHaveBeenLastCalledWith(items.map(x=>({id:x.id,receipt:x.kind==='plan'?x.receipt:''})),draft.receipt)
  expect(writeText).toHaveBeenCalledTimes(same?1:0)
  expect(host.textContent).not.toContain('changed')
})

it.each([
  {items:[source('a')],reason:'请再加入'},
  {items:[source('a'),source('a')],reason:'同一条关联'},
  {items:[source('a'),source('b'),source('c')],reason:'移除多余'},
])('explains how to fix the plan selection without sending a request ($reason)',({items,reason})=>{
  const api=vi.spyOn(planApi,'compose')
  app=createApp(ComposePlans,{day,items})
  app.mount(host)
  expect(host.textContent).toContain(reason)
  expect(host.querySelector('button')).toBeNull()
  expect(api).not.toHaveBeenCalled()
})
