import { createApp, nextTick } from 'vue'
import { describe, it, expect, vi } from 'vitest'
import type { Report } from '@/api/scopedReports'
import FixedForms from '@/components/reports/FixedForms.vue'

describe('表样内定位', () => {
  it('按可见单元格顺序定位，不请求详情，不改变既有选择，字段搜索仅在映射视图生效', async () => {
    const rows = ['C06', 'A03', 'B04'].map((position, i) => ({
      reportCode:'G01', reportName:'月报', topic:'信贷', formVersion:'2026.1', departmentId:'A',
      versionId:'v'+i, itemCode:'item'+i, position, name:'贷款余额'+i, version:1,
      tableName:'dws.loan', columnName:'amount_'+i,
    })) as Report[]
    const inspect=vi.fn()
    const host=document.createElement('div')
    const app=createApp(FixedForms,{items:rows,offset:0,total:rows.length,selected:'v0',onInspect:inspect})
    app.component('ElButton',{template:'<button><slot/></button>'})
    const original=Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView=vi.fn()
    try {
      app.mount(host)
      const input=host.querySelector<HTMLInputElement>('.find input')!
      const find=async(value:string)=>{
        input.value=value
        input.dispatchEvent(new Event('input'))
        await nextTick()
      }
      const match=()=>host.querySelector('.in-page-match')?.getAttribute('aria-label')
      await find('贷款')
      expect(match()).toBe('查看 G01 · item1')
      host.querySelector<HTMLButtonElement>('[aria-label="上个匹配表项"]')!.click()
      await nextTick()
      expect(match()).toBe('查看 G01 · item0')
      await find('amount_2')
      expect(match()).toBeUndefined()
      host.querySelector<HTMLButtonElement>('.switch button:last-child')!.click()
      await nextTick()
      expect(match()).toBe('查看 G01 · item2')
      expect(host.querySelector('.inspect[aria-pressed=true]')?.textContent).toContain('C06')
      expect(inspect).not.toHaveBeenCalled()
    } finally {
      app.unmount()
      Element.prototype.scrollIntoView=original
    }
  })
})
