import {afterEach, expect, it, vi} from 'vitest'
import {createApp, h, nextTick, reactive, type App} from 'vue'
import TemporaryCodebook from '@/components/references/TemporaryCodebook.vue'
import {http} from '@/api/client'

const host=document.createElement('div')
let app:App
const book={key:'C01',department:'统计部',departmentId:'a1'}
async function mount(){
  const state=reactive<{book?:typeof book;verifying:boolean}>({book,verifying:false})
  app=createApp({render:()=>h(TemporaryCodebook,{book:state.book,verifying:state.verifying})})
  app.mount(host)
  host.querySelector('button')!.click()
  await nextTick()
  return state
}
async function fill(i:number,value:string){
  const el=host.querySelectorAll('textarea')[i]
  el.value=value
  el.dispatchEvent(new Event('input'))
  await nextTick()
}
afterEach(()=>{app?.unmount();host.replaceChildren();vi.restoreAllMocks()})
it('validates Excel pairs locally, retaining zeroes and rejecting conflicting or malformed rows',async()=>{
  const request=vi.spyOn(http,'request')
  await mount()
  await fill(0,'编码\t含义\r\n01\t甲\nA\t甲\n01\t甲')
  await fill(1,'01,1,a,甲')
  expect(host.textContent).toContain('未匹配 2 项 · 多项匹配 1 项')
  expect(host.textContent).toContain('合并 1 个重复项')
  await fill(0,'01\t甲\n01\t乙')
  expect(host.textContent).toContain('同码异义')
  expect(host.querySelector('ul')).toBeNull()
  await fill(0,'01甲')
  expect(host.textContent).toContain('需要两列非空文本')
  await fill(0,'01\t密码: private')
  expect(host.textContent).toContain('仅可输入元数据描述')
  expect(request).not.toHaveBeenCalled()
})
it('compares pasted dictionaries by code and clears on close',async()=>{
  await mount()
  await fill(0,'01\t甲\n02\t乙')
  const toggle=host.querySelector('input')!
  toggle.checked=true
  toggle.dispatchEvent(new Event('change'))
  await nextTick()
  await fill(2,'01\t新甲\n03\t丙')
  expect(host.textContent).toContain('3 项差异')
  for(const label of ['改义','新增','移除'])expect(host.textContent).toContain(label)
  host.querySelector('footer button')!.dispatchEvent(new Event('click'))
  await nextTick()
  expect(host.querySelector('textarea')!.value).toBe('')
  expect(host.querySelector('ul')).toBeNull()
})
it.each(['department','code','revoked'])('hides temporary inputs on focus recheck and discards them on %s',async reason=>{
  const state=await mount()
  await fill(0,'01\t甲')
  state.verifying=true;state.book=undefined
  await nextTick()
  expect(host.querySelector('textarea')).toBeNull()
  state.book=book;state.verifying=false
  await nextTick()
  expect(host.querySelector('textarea')!.value).toBe('01\t甲')
  state.book=reason==='revoked'?undefined:reason==='code'?{...book,key:'C02'}:{...book,departmentId:'a2'}
  await nextTick()
  state.book=book
  await nextTick()
  host.querySelector('button')!.click()
  await nextTick()
  expect(host.querySelector('textarea')!.value).toBe('')
})
