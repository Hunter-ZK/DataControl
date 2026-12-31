import {expect,it,vi} from 'vitest'
import {createApp, nextTick, h, ref} from 'vue'
import ReferenceSources from '../components/ReferenceSources.vue'
import {http} from '@/api/client'
import {api,facts,newSpec,parseCodes,type Version} from '../referenceGovernance'

it('validates a two-column codebook while keeping case and zero prefixes',()=>{
  expect(parseCodes('码值\t含义\r\n01\t甲\nA\t乙\na\t丙')).toEqual([
    {value:'01',name:'甲'},{value:'A',name:'乙'},{value:'a',name:'丙'},
  ])
  expect(()=>parseCodes('01\t甲\n01\t乙')).toThrow('重复')
  expect(()=>parseCodes('abc\tdef\textra')).toThrow('制表符')
  expect(()=>parseCodes('')).toThrow('20,000')
  expect(parseCodes('01\t省\n02\t市\t01')[1].parentValue).toBe('01')
  expect(()=>parseCodes('01\t省\t02\n02\t市\t01')).toThrow('循环')
})

it('copies clause coordinates into a revision without modifying the released definition',()=>{
  const original=newSpec('definitions')
  original.code='CK'
  original.validFrom='2099-01-01'
  original.validTo='2099-02-01'
  original.clauses=[{number:'第一条',text:'按客户',items:[{reportCode:'M01',itemCode:'LOAN'}]}]
  const revised=newSpec('definitions',original)
  revised.clauses[0]!.items![0]!.reportCode='Q01'
  expect(facts(revised)['条款 · 第一条']).toContain('Q01 / 表项 LOAN')
  expect(facts(original)['条款 · 第一条']).toContain('M01 / 表项 LOAN')
  const retired=newSpec('definitions',original,true)
  expect(retired).toMatchObject({retirement:true,validFrom:'2099-01-01',validTo:null,reason:''})
})

it('sends department scope, previous version and request revision for every review step',async()=>{
  const post=vi.spyOn(http,'post').mockResolvedValue({data:{data:{id:'v2'}}})
  try{
    const spec=newSpec('standards')
    await api.create('a1',spec,'v1')
    expect(post).toHaveBeenCalledWith('/admin/organization/registry',{departmentId:'a1',spec,baseVersionId:'v1'})
    await api.act({id:'v2',revision:4} as Version,'reject','条文与已发布的依据不相符')
    expect(post).toHaveBeenLastCalledWith('/admin/organization/registry/v2/actions',
      {revision:4,action:'reject',note:'条文与已发布的依据不相符'})
  }finally{post.mockRestore()}
})

it('clears the previous period and only permits a confirmed item in the selected department',async()=>{
  const sources=vi.spyOn(api,'sources').mockResolvedValue({total:2,data:[
    {name:'月报余额',version:2,reportCode:'M01',itemCode:'LOAN',underReview:true},
    {name:'季报余额',version:1,reportCode:'Q01',itemCode:'LOAN',underReview:false},
  ]})
  const host=document.createElement('div'),period=ref('2026-11-15'),select=vi.fn()
  const app=createApp({render:()=>h(ReferenceSources,{kind:'definitions',department:'a1',period:period.value,onSelect:select})})
  app.mount(host)
  try{
    host.querySelector('button')!.click()
    await vi.waitFor(()=>expect(host.querySelectorAll('.pick')).toHaveLength(2))
    expect(sources.mock.calls[0]?.[0]).toMatchObject({departmentId:'a1',period:'2026-11-15'})
    host.querySelector<HTMLButtonElement>('.pick')!.click()
    expect(select).not.toHaveBeenCalled()
    period.value='2026-10-20'
    await nextTick()
    expect(host.textContent).not.toContain('季报余额')
    host.querySelector('button')!.click()
    await vi.waitFor(()=>expect(host.querySelectorAll('.pick')).toHaveLength(2))
    host.querySelectorAll<HTMLButtonElement>('.pick')[1]!.click()
    expect(select).toHaveBeenCalledWith(expect.objectContaining({reportCode:'Q01',itemCode:'LOAN'}))
  }finally{sources.mockRestore();app.unmount()}
})
