import { createApp, nextTick, type App } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { metricApi, type Metric, type MetricResult } from '@/api/metricLibrary'
import { caseApi, caseText, type CaseDetails } from '@/api/metricCases'
import MetricLibrary from '@/components/MetricLibrary.vue'

const day='2026-09-30'
const cell:MetricResult={datasetId:'dep',columnId:'balance',tableName:'ADS_DEPOSIT',columnName:'bal',bizName:'月末存款',
  formCode:'M02',itemCode:'END',position:'B03',formVersion:'2026',frequency:'MONTH',
  dimensions:['机构','存款类型'],additiveDimensions:['存款类型'],conditions:'剔除合计'}
const end:Metric={id:'end',code:'DEPOSIT_END',name:'期末存款余额',version:1,versionId:'end-v1',
  systemName:'存款业务',topic:'存款结构',departmentName:'统计部',departmentId:'a1',kind:'BASE',unit:'元',timeBehavior:'SNAPSHOT',
  geography:'机构所在地',definition:'最后一日存款余额',filters:'剔除保证金',formula:'',aggregation:'按机构汇总',
  sourceClause:'第六条',sourceTitle:'存款报送说明',nullPolicy:'缺报核实',validFrom:'2026-01-01',validTo:null,
  dependencies:[],results:[cell],references:[],inputs:[],dependents:[],underReview:false,blockedReasons:[]}
const avg:Metric={...end,id:'avg',code:'AVG',name:'日均存款',versionId:'avg-v1',timeBehavior:'AVERAGE',results:[]}
const sample:CaseDetails={
  id:'r1',title:'核对月末机构余额',status:'APPROVED',revision:2,departmentId:'a1',departmentName:'统计部',period:day,
  target:{period:'2026-08-31',timeBehavior:'SNAPSHOT',unit:'元',dimensions:['机构'],geography:'机构所在地',frequency:'MONTH'},
  method:'AGGREGATE',code:end.code,name:end.name,flags:[],canUse:true,canCompare:true,mine:false,scope:'仅在账存款，剔除保证金。',
  rationale:'保留机构，沿存款类型汇总。',sourceId:null,metric:end,
  candidates:[{id:end.id,versionId:end.versionId},{id:avg.id,versionId:avg.versionId}],cell,rollup:['存款类型'],
  reasons:['仅沿可加维度汇总。'],excluded:[{id:avg.id,name:avg.name,code:avg.code,timeBehavior:avg.timeBehavior,
    definition:'自然日日均',filters:'含节假日',version:1,changed:false,reason:'日均不能代替时点值。'}],events:[]
}
const host=document.createElement('div')
let app:App
const button=(name:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent?.trim()===name)!
function input(field:HTMLInputElement|HTMLTextAreaElement,value:string){
  field.value=value
  field.dispatchEvent(new Event('input'))
}
beforeEach(async()=>{
  document.body.append(host)
  vi.spyOn(window,'scrollTo').mockImplementation(()=>{})
  vi.spyOn(metricApi,'discovery').mockResolvedValue({days:7,total:2,withResults:1,systems:[],rankings:[],recent:[]})
  vi.spyOn(metricApi,'list').mockResolvedValue({data:[end,avg],topics:[],total:2,nextOffset:null})
  vi.spyOn(metricApi,'detail').mockImplementation(async id=>id===end.id?end:avg)
  vi.spyOn(metricApi,'assess').mockResolvedValue([{...cell,decision:'AGGREGATE',reasons:['可按存款类型汇总']}])
  vi.spyOn(caseApi,'list').mockResolvedValue({data:[sample],nextOffset:null})
  vi.spyOn(caseApi,'detail').mockResolvedValue(sample)
  vi.spyOn(caseApi,'submit').mockResolvedValue({id:'new',status:'PENDING',revision:1})
  app=createApp(MetricLibrary,{initial:{period:day,metricView:'cases'}})
  app.mount(host)
  await vi.waitFor(()=>expect(button('带入当前需求')).toBeTruthy())
})
afterEach(()=>{
  app.unmount()
  host.remove()
  vi.restoreAllMocks()
})
describe('指标复用案例',()=>{
  it('带入后重取所有候选，核对目标统计日，重填选排理由，只提交版本坐标与需求',async()=>{
    expect(caseText(sample)).toContain('按存款类型汇总')
    button('带入当前需求').click()
    await vi.waitFor(()=>expect(button('逐项核对复用条件')).toBeTruthy())
    expect(metricApi.detail).toHaveBeenCalledTimes(2)
    expect(button('机构').getAttribute('aria-pressed')).toBe('true')
    expect(button('存款类型').getAttribute('aria-pressed')).toBe('false')
    button('逐项核对复用条件').click()
    await vi.waitFor(()=>expect(button('提交案例审核')).toBeTruthy())
    expect(metricApi.assess).toHaveBeenCalledTimes(1)
    const notes=host.querySelectorAll<HTMLTextAreaElement>('.proposal textarea')
    expect(notes[0].value).toBe(sample.scope)
    expect(notes[1].value).toBe('')
    input(notes[1],'新一月仍按存款类型汇总。')
    await nextTick()
    expect(button('提交案例审核').disabled).toBe(true)
    input(host.querySelector<HTMLInputElement>('[aria-label="排除 AVG 的理由"]')!,'期末时点有别于日均。')
    await nextTick()
    button('提交案例审核').click()
    await vi.waitFor(()=>expect(button('查看我的送审')).toBeTruthy())
    expect(caseApi.detail).toHaveBeenCalledTimes(2)
    const sent=vi.mocked(caseApi.submit).mock.calls[0][0]
    expect(sent).toMatchObject({sourceId:sample.id,title:sample.title,scope:sample.scope,
      target:{...sample.target,period:day},selected:{versionId:end.versionId,columnId:'balance',position:'B03'},
      excluded:[{id:avg.id,versionId:avg.versionId,reason:'期末时点有别于日均。'}]})
    expect(sent).not.toHaveProperty('method')
    expect(sent.selected).not.toHaveProperty('decision')
    button('查看我的送审').click()
    await vi.waitFor(()=>expect(caseApi.list).toHaveBeenLastCalledWith(day,'',true,0,expect.any(AbortSignal)))
    expect(caseApi.list).toHaveBeenCalledTimes(2)
  })
  it('复制前重新验证；排除项已更新时撤下复制并支持重核；权限撤销后清空',async()=>{
    const changed={...sample,flags:['日均存款版本已变化'],canUse:false}
    expect(()=>caseText(changed)).toThrow()
    vi.mocked(caseApi.detail).mockResolvedValueOnce(changed)
    button('重验并复制方案').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('日均存款版本已变化'))
    expect(button('重验并复制方案')).toBeUndefined()
    expect(button('用当期指标重新核对')).toBeTruthy()
    vi.mocked(caseApi.list).mockRejectedValueOnce({isAxiosError:true,response:{status:403}})
    window.dispatchEvent(new Event('focus'))
    await vi.waitFor(()=>expect(host.textContent).toContain('当前权限与版本'))
    expect(host.textContent).not.toContain(sample.title)
  })
  it('统计日尚未提交时阻止沿用；单指标可独立核对',async()=>{
    input(host.querySelector<HTMLInputElement>('input[type=date]')!,'2026-11-30')
    await nextTick()
    expect(button('带入当前需求').disabled).toBe(true)
    button('从指标新建案例').click()
    const choose=()=>host.querySelector<HTMLInputElement>('[aria-label="对比 期末存款余额 DEPOSIT_END"]')
    await vi.waitFor(()=>expect(choose()).toBeTruthy())
    input(host.querySelector<HTMLInputElement>('input[type=date]')!,day)
    choose()!.click()
    await nextTick()
    button('核对并登记案例').click()
    await vi.waitFor(()=>expect(button('逐项核对复用条件')).toBeTruthy())
    expect(metricApi.detail).toHaveBeenCalledOnce()
  })
})
