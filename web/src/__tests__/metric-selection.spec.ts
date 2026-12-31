import { createApp, nextTick, type App } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { metricApi, type Metric, type MetricResult, type MetricDecision, type ReuseRequest } from '@/api/metricLibrary'
import MetricLibrary from '@/components/MetricLibrary.vue'
import MetricSelection from '@/components/MetricSelection.vue'

const day='2026-09-30'
const cell:MetricResult={datasetId:'ads',columnId:'end',tableName:'ADS_DEPOSIT',columnName:'end',bizName:'存款报表',
  formCode:'M02',itemCode:'END',position:'B03',formVersion:'1',frequency:'MONTH',
  dimensions:['机构','存款类型'],additiveDimensions:['机构','存款类型'],conditions:'剔除合计'}
const end:Metric={id:'end',code:'DEPOSIT_END',name:'期末存款余额',version:1,versionId:'end-v1',
  systemName:'存款业务',topic:'存款结构',departmentName:'统计部',kind:'BASE',unit:'元',timeBehavior:'SNAPSHOT',
  geography:'机构所在地',definition:'最后一日存款余额',filters:'剔除保证金',formula:'',aggregation:'按机构汇总',
  sourceClause:'第六条',sourceTitle:'存款报送说明',nullPolicy:'缺报核实',validFrom:'2026-01-01',validTo:null,
  dependencies:[],results:[cell],references:[],inputs:[],dependents:[],underReview:false,blockedReasons:[]}
const avg:Metric={...end,id:'avg',code:'DEPOSIT_AVG',name:'月日均存款余额',versionId:'avg-v1',timeBehavior:'AVERAGE',
  definition:'按日历天数计算日均余额',aggregation:'按日期加权',filters:'含节假日',
  results:[{...cell,itemCode:'AVG',position:'B04',columnId:'avg',dimensions:['机构'],additiveDimensions:[]}]}
const quarter:Metric={...end,id:'quarter',code:'DEP_Q',name:'季末存款余额',versionId:'q-v1',
  results:[{...cell,formCode:'Q01',position:'C02',frequency:'QUARTER'}]}
const ratio:Metric={...end,id:'ratio',code:'DEPOSIT_RATIO',name:'月末与日均存款比',versionId:'ratio-v1',
  timeBehavior:'RATIO',results:[],formula:'期末存款余额 ÷ 月日均存款余额',kind:'COMPOSITE'}
const examples=[end,avg,quarter,ratio]
const verdict=(c:MetricResult,decision:MetricDecision['decision']):MetricDecision=>({...c,decision,reasons:['已按该项核对']})
const root=document.createElement('div')
let app:App
const button=(name:string)=>Array.from(root.querySelectorAll('button')).find(b=>b.textContent?.trim()===name)!
const input=(name:string)=>root.querySelector<HTMLInputElement>('input[aria-label="'+name+'"]')!
const tray=()=>root.querySelector('[aria-label="已选指标"]')
const compare=()=>root.querySelector('[aria-label="指标口径对照"]')
const outcomes=()=>root.querySelector('[aria-label="各结果复用判断"]')
function set(field:HTMLInputElement,value:string){
  field.value=value
  field.dispatchEvent(new Event('input'))
}
beforeEach(()=>{
  document.body.append(root)
  vi.spyOn(window,'scrollTo').mockImplementation(()=>{})
  vi.spyOn(metricApi,'discovery').mockResolvedValue({days:7,total:4,withResults:3,systems:[],rankings:[],recent:[]})
  vi.spyOn(metricApi,'list').mockImplementation(async query=>{
    const data=examples.filter(m=>!query.q || m.code===query.q)
    return {total:data.length,data,topics:[],nextOffset:null}
  })
  vi.spyOn(metricApi,'detail').mockImplementation(async id=>examples.find(m=>m.id===id)!)
  vi.spyOn(metricApi,'recordUsage').mockResolvedValue({} as never)
  vi.spyOn(metricApi,'recordView').mockResolvedValue({} as never)
})
afterEach(()=>{
  app.unmount()
  root.remove()
  vi.restoreAllMocks()
})
async function library(){
  app=createApp(MetricLibrary,{initial:{period:day}})
  app.mount(root)
  await vi.waitFor(()=>expect(input('对比 期末存款余额 DEPOSIT_END')).toBeTruthy())
}
async function pair(){
  input('对比 期末存款余额 DEPOSIT_END').click()
  input('对比 月日均存款余额 DEPOSIT_AVG').click()
  await nextTick()
  button('对比口径与复用条件').click()
}
async function assess(){
  root.querySelector<HTMLButtonElement>('[aria-label="按 DEPOSIT_END M02 B03 填入目标"]')!.click()
  await nextTick()
  button('逐项核对复用条件').click()
}
describe('指标选用',()=>{
  it('可跨关键词选择当期指标，显示不同口径与报表坐标，重新核对不计访问量',async()=>{
    await library()
    expect(root.textContent).toContain('时点数不能跨期相加')
    input('对比 期末存款余额 DEPOSIT_END').click()
    set(input('搜索指标'),'DEPOSIT_AVG')
    await nextTick()
    button('查询指标').click()
    await vi.waitFor(()=>expect(root.querySelectorAll('.candidate')).toHaveLength(1))
    expect(tray()?.textContent).toContain('DEPOSIT_END')
    input('对比 月日均存款余额 DEPOSIT_AVG').click()
    await nextTick()
    button('对比口径与复用条件').click()
    await vi.waitFor(()=>expect(compare()?.textContent).toContain('按日历天数计算日均余额'))
    expect(compare()?.textContent).toContain('M02 · B03')
    expect(compare()?.textContent).toContain('M02 · B04')
    expect(metricApi.recordView).not.toHaveBeenCalled()
    expect(metricApi.detail).toHaveBeenCalledWith('end',day,expect.any(AbortSignal))
    compare()!.querySelector<HTMLInputElement>('input[type=checkbox]')!.click()
    await nextTick()
    expect(compare()?.querySelector('tbody')?.textContent).not.toContain('地区归属')
    expect(compare()?.querySelector('tbody')?.textContent).toContain('含节假日')
    set(root.querySelector<HTMLInputElement>('input[type=date]')!,'2026-12-31')
    await nextTick()
    button('查询指标').click()
    await vi.waitFor(()=>expect(input('对比 月日均存款余额 DEPOSIT_AVG')).toBeTruthy())
    expect(tray()).toBeNull()
    expect(compare()).toBeNull()
  })
  it('允许选三项，待核定和无结果时不能生成肯定的复用结论',async()=>{
    await library()
    for(const m of examples.slice(0,3))input('对比 '+m.name+' '+m.code).click()
    await nextTick()
    expect(input('对比 月末与日均存款比 DEPOSIT_RATIO').disabled).toBe(true)
    input('对比 期末存款余额 DEPOSIT_END').click()
    await nextTick()
    input('对比 月末与日均存款比 DEPOSIT_RATIO').click()
    vi.mocked(metricApi.detail).mockImplementation(async id=>({...examples.find(m=>m.id===id)!,underReview:id!=='ratio'}))
    await nextTick()
    button('对比口径与复用条件').click()
    await vi.waitFor(()=>expect(compare()?.textContent).toContain('均无可核验的当期结果'))
    expect(compare()?.textContent).toContain(ratio.formula)
    expect(compare()?.textContent).toContain('暂停复用')
    expect(button('逐项核对复用条件')).toBeUndefined()
  })
  it('任一候选越过生效期或版本变更，整组失效',async()=>{
    await library()
    vi.mocked(metricApi.detail).mockResolvedValueOnce({...end,validTo:day})
    await pair()
    await vi.waitFor(()=>expect(root.textContent).toContain('访问权限已变化'))
    expect(tray()).toBeNull()
    expect(root.textContent).not.toContain(end.definition)
    button('重新加载').click()
    await vi.waitFor(()=>expect(input('对比 期末存款余额 DEPOSIT_END')).toBeTruthy())
    vi.mocked(metricApi.detail).mockResolvedValueOnce({...end,versionId:'end-v2'})
    await pair()
    await vi.waitFor(()=>expect(root.textContent).toContain('访问权限已变化'))
    expect(compare()).toBeNull()
  })
  it('仅按相同时间属性逐项核对，四项一致也保留服务端复核结论；清空维度须显式选合计',async()=>{
    const api=vi.spyOn(metricApi,'assess').mockResolvedValueOnce([verdict(cell,'REVIEW')])
    await library()
    await pair()
    await vi.waitFor(()=>expect(compare()).toBeTruthy())
    expect(metricApi.recordUsage).toHaveBeenCalledTimes(2)
    expect(metricApi.recordUsage).toHaveBeenCalledWith(end.id,day,end.versionId,'COMPARE')
    await assess()
    await vi.waitFor(()=>expect(outcomes()?.textContent).toContain('需要复核'))
    expect(outcomes()?.textContent).toContain('平均值不能替代时点值')
    expect(api).toHaveBeenCalledTimes(1)
    expect(api.mock.calls[0][1]).toEqual({versionId:end.versionId,frequency:'MONTH',geography:end.geography,
      period:day,unit:end.unit,dimensions:cell.dimensions})
    button('机构').click()
    button('存款类型').click()
    await nextTick()
    expect(outcomes()).toBeNull()
    expect(button('逐项核对复用条件').disabled).toBe(true)
    button('全部合计').click()
    await nextTick()
    expect(button('逐项核对复用条件').disabled).toBe(false)
    vi.mocked(metricApi.detail).mockRejectedValueOnce({isAxiosError:true,response:{status:403}})
    window.dispatchEvent(new Event('focus'))
    await vi.waitFor(()=>expect(root.textContent).toContain('访问权限已变化'))
    expect(tray()).toBeNull()
  })
  it('保留不同结果的独立判定和位置，多指标用相同需求但各自版本；坐标不完整时整组撤回',async()=>{
    const sum={...cell,formCode:'ALL',position:'C04',dimensions:[],additiveDimensions:[]}
    const api=vi.spyOn(metricApi,'assess').mockImplementation(async id=>id==='end'?
      [verdict(sum,'REJECT'),verdict(cell,'DIRECT')]:[verdict(quarter.results[0],'REVIEW')])
    const stale=vi.fn()
    app=createApp(MetricSelection,{period:day,rows:[{...end,results:[cell,sum]},quarter],onStale:stale})
    app.mount(root)
    await assess()
    await vi.waitFor(()=>expect(outcomes()?.textContent).toContain('ALL · C04'))
    expect(outcomes()?.textContent).toMatch(/可直接复用.*M02.*不可复用.*ALL.*需要复核.*Q01/)
    const bodies=api.mock.calls.map(call=>call[1])
    expect(bodies[1]).toEqual({...bodies[0],versionId:quarter.versionId})
    api.mockResolvedValueOnce([])
    button('逐项核对复用条件').click()
    await vi.waitFor(()=>expect(stale).toHaveBeenCalledOnce())
    expect(outcomes()).toBeNull()
  })
  it('目标变化撤销未完成的请求，迟到的肯定结论不渲染',async()=>{
    let finish!:(decisions:MetricDecision[])=>void
    const api=vi.spyOn(metricApi,'assess').mockImplementation((_id:string,_request:ReuseRequest)=>
      new Promise<MetricDecision[]>(resolve=>{finish=resolve}))
    app=createApp(MetricSelection,{period:day,rows:[end,avg]})
    app.mount(root)
    await assess()
    button('机构').click()
    expect(api.mock.calls[0][2].aborted).toBe(true)
    finish([verdict(cell,'DIRECT')])
    await nextTick()
    expect(outcomes()).toBeNull()
  })
})
