import { afterEach, expect, it, vi } from 'vitest'
import { createApp, nextTick, ref, type App } from 'vue'
import { corrections, enabledKey, type Ticket } from '@/api/corrections'
import CorrectionForm from '@/components/CorrectionForm.vue'
import MyCorrections from '@/components/MyCorrections.vue'

const row:Ticket={id:'abc',kind:'metric',label:'贷款余额',targetId:'m',period:'2026-11-30',versionId:'mv',
  description:'口径未登记',proposal:'登记机构范围',attribute:'统计范围',revision:1,
  status:'OPEN',updatedAt:'2026-12-01T00:00:00Z',events:[]}
const host=document.createElement('div')
let app: App
function change(el:HTMLInputElement|HTMLTextAreaElement,value:string){
  el.value=value
  el.dispatchEvent(new Event('input'))
}
afterEach(()=>{app?.unmount();host.replaceChildren();vi.restoreAllMocks()})
it('requires a live scoped flag, prevents sensitive text and submits the exact displayed metric version',async()=>{
  const submit=vi.spyOn(corrections,'submit').mockResolvedValue(row)
  const enabled=ref(false)
  const target={kind:row.kind,targetId:'m',period:row.period,versionId:'mv'}
  app=createApp(CorrectionForm,{target,name:row.label})
  app.provide(enabledKey,enabled)
  app.mount(host)
  expect(host.querySelector('button')).toBeNull()
  enabled.value=true
  await nextTick()
  const fields=host.querySelectorAll('textarea')
  change(host.querySelector('input')!,'统计范围')
  change(fields[0],'客户明细')
  change(fields[1],row.proposal)
  await nextTick()
  const send=()=>host.querySelector('form')!.dispatchEvent(new Event('submit',{cancelable:true}))
  send()
  expect(submit).not.toHaveBeenCalled()
  change(fields[0],row.description)
  await nextTick()
  send()
  send()
  await vi.waitFor(()=>expect(host.textContent).toContain('已提交给所在部门'))
  expect(submit).toHaveBeenCalledExactlyOnceWith({...target,attribute:row.attribute,description:row.description,proposal:row.proposal})
})
it('shows only answered tickets in reminders and re-reads after an objection',async()=>{
  const answered:Ticket={...row,status:'ANSWERED',revision:2,
    events:[{action:'reply',note:'已登记机构范围',at:row.updatedAt}]}
  const mine=vi.spyOn(corrections,'mine').mockResolvedValueOnce({data:[answered],nextOffset:null})
    .mockResolvedValue({data:[],nextOffset:null})
  const decide=vi.spyOn(corrections,'decide').mockResolvedValue({...row,revision:3})
  app=createApp(MyCorrections,{reminders:true})
  app.mount(host)
  await vi.waitFor(()=>expect(host.textContent).toContain('已登记机构范围'))
  expect(mine).toHaveBeenCalledWith('ANSWERED',0)
  const button=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='提出异议')!
  expect(button.disabled).toBe(true)
  change(host.querySelector('input')!,'仍缺少清单')
  await nextTick()
  button.click()
  await vi.waitFor(()=>expect(mine).toHaveBeenCalledTimes(2))
  expect(decide).toHaveBeenCalledWith(answered,'reopen','仍缺少清单')
  expect(host.textContent).not.toContain('已登记机构范围')
})
