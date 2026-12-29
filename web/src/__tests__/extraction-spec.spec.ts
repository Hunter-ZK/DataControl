import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, nextTick, type App } from 'vue'
import { http } from '@/api/client'
import type { GuidanceStatus } from '@/api/guidance'
import { agentMetricApi, metricApi, resultKey, type Metric, type MetricResult, type ReuseRequest } from '@/api/metricLibrary'
import { planApi, type ContractExplorer, type Plan, type PlanInput } from '@/api/contractPlans'
import { workApi, type WorkDetail } from '@/api/scopedWork'
import { resolveReference, specification, type Reference } from '@/api/extractionSpec'
import ScopedAgentPanel from '@/components/ScopedAgentPanel.vue'
import ExtractionSheet from '@/components/agent/ExtractionSheet.vue'
import MetricResults from '@/components/MetricResults.vue'

const day='2026-11-30'
const status:GuidanceStatus={v2:true,available:true,model:false,work:true,contracts:true,associationPlans:true,
  capabilities:['guidance','metric','technical','lineage','draft','sql_generate','sql_validate','task'],
  profiles:[{key:'business',label:'业务',instruction:'',version:1}]}
const signal=new AbortController().signal
const request:ReuseRequest={period:day,versionId:'v2',frequency:'MONTH',dimensions:['地区'],geography:'机构所在地',unit:'万元'}
const cell:MetricResult={formCode:'F1',formVersion:'2026',itemCode:'M1',position:'A1',frequency:'MONTH',dimensions:['地区'],
  datasetId:'source',columnId:'source.key',columnName:'approved_total',tableName:'ads',bizName:'合成',additiveDimensions:[],conditions:''}
const metric={id:'balance',versionId:'v2',version:2,code:'BAL',name:'贷款余额',unit:'万元',geography:'机构所在地',results:[cell],
  underReview:false,references:[{reportCode:'F1',formVersion:'2026',itemCode:'M1',position:'A01',
    itemId:'item1',versionId:'r1',datasetId:'report-source'}],definition:'合成口径'} as unknown as Metric
const ref:Reference={kind:'metric',id:'balance',period:day,request,key:resultKey(cell),decision:'DIRECT'}
const verdict={...cell,decision:'DIRECT' as const,reasons:['可用']}
const host=document.createElement('div')
const button=(label:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent?.includes(label))!
let app:App|undefined
function mount(view:App) {
  app=view
  document.body.append(host)
  return view.mount(host)
}
afterEach(()=>{
  app?.unmount()
  app=undefined
  host.remove()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('组织取数需求单',()=>{
  it('仅在服务端复用判断后记录确认的目标条件，输入变化清除原判定',async()=>{
    const collect=vi.fn()
    vi.spyOn(agentMetricApi,'assess').mockResolvedValue([verdict])
    mount(createApp(MetricResults,{metric,period:day,agentScope:true,technical:true,onCollect:collect}))
    expect(button('加入需求单')).toBeUndefined()
    host.querySelector('form')!.dispatchEvent(new Event('submit'))
    await vi.waitFor(()=>expect(button('加入需求单')).toBeTruthy())
    button('加入需求单').click()
    expect(collect).toHaveBeenCalledWith(ref)
    const unit=host.querySelector<HTMLInputElement>('.criteria input')!
    unit.value='亿元'
    unit.dispatchEvent(new Event('input'))
    await nextTick()
    expect(button('加入需求单')).toBeUndefined()
    expect(collect.mock.calls[0][0].request.unit).toBe('万元')
  })
  it('核对版本、受限结果和复用结论，禁用普通指标接口回退',async()=>{
    const ordinary=vi.spyOn(metricApi,'detail')
    const get=vi.spyOn(agentMetricApi,'detail').mockResolvedValue(metric)
    const check=vi.spyOn(agentMetricApi,'assess').mockResolvedValue([verdict])
    const section=await resolveReference(ref,day,status,signal)
    expect(section.field).toEqual({datasetId:'source',columnId:'source.key',columnName:'approved_total'})
    expect(section.facts.join(' ')).toContain('地区')
    expect(section.report).toEqual({itemId:'item1',versionId:'r1'})
    get.mockResolvedValueOnce({...metric,references:[...metric.references,...metric.references]})
    expect((await resolveReference(ref,day,status,signal)).report).toBeUndefined()
    const business=await resolveReference(ref,day,{...status,capabilities:['guidance','metric']},signal)
    expect(JSON.stringify(business)).not.toContain('approved_total')
    check.mockResolvedValue([{...verdict,decision:'REJECT'}])
    await expect(resolveReference(ref,day,status,signal)).rejects.toThrow()
    const rejected=await resolveReference({...ref,decision:'REJECT'},day,status,signal)
    expect(rejected.field).toBeUndefined()
    expect(rejected.gaps).toHaveLength(1)
    get.mockResolvedValue({...metric,versionId:'v3'})
    await expect(resolveReference(ref,day,status,signal)).rejects.toThrow()
    await expect(resolveReference(ref,'2026-11-29',status,signal)).rejects.toThrow()
    expect(ordinary).not.toHaveBeenCalled()
  })
  it('跨页保留口径，但统计日改变立即移除，导出前重验撤权且不落盘',async()=>{
    let allowed=true
    const answer={id:'guide1',state:'ready',revision:1,label:'口径核对',summary:'报表口径',period:day,rightPeriod:day,
      perspective:{key:'business',label:'业务',version:1,lines:[],focus:'依据'},
      evidence:[{...cell,itemId:'item1',reportCode:'F1',name:'合成口径',version:2,versionId:'v2',sourceTitle:'依据'}],
      choices:[],dimensions:[],related:[],notes:[]}
    const packet=(data:unknown)=>({data:{code:'OK',data}})
    vi.spyOn(http,'get').mockImplementation(async path=>{
      if(path.endsWith('/status'))return packet(allowed?status:{...status,capabilities:[]})
      return packet(path.endsWith('/guide1')?answer:[])
    })
    vi.spyOn(http,'post').mockResolvedValue(packet(answer))
    const createURL=vi.fn()
    vi.stubGlobal('URL',Object.assign(class extends URL {},{createObjectURL:createURL}))
    mount(createApp(ScopedAgentPanel,{itemId:'item1',initialPeriod:day,metricsEnabled:true}))
    await vi.waitFor(()=>expect(button('加入需求单')).toBeTruthy())
    button('加入需求单').click()
    await vi.waitFor(()=>expect(host.querySelector('.sheet')?.textContent).toContain('ads.approved_total'))
    button('指标复用').click()
    await vi.waitFor(()=>expect(host.querySelector('.metric-agent')).not.toBeNull(),{timeout:4000})
    expect(host.querySelector('.sheet')?.textContent).toContain('ads.approved_total')
    allowed=false
    button('重验并导出').click()
    await vi.waitFor(()=>expect(host.querySelector('.sheet')?.textContent).toContain('未通过复核'))
    expect(host.textContent).not.toContain('approved_total')
    expect(createURL).not.toHaveBeenCalled()
    expect(JSON.stringify(localStorage)).not.toContain('合成口径')
    const date=host.querySelector<HTMLInputElement>('.metric-agent input[type=date]')!
    date.value='2026-12-01'
    date.dispatchEvent(new Event('input'))
    date.dispatchEvent(new Event('change'))
    await nextTick()
    expect(host.querySelector('.sheet')?.textContent).toContain('原需求单已清空')
  })
  it('带入来源前再次核对，按本人授权传递字段标识，禁止旧请求回写',async()=>{
    const carry=vi.fn()
    vi.spyOn(http,'get').mockResolvedValue({data:{data:status}})
    const get=vi.spyOn(agentMetricApi,'detail').mockResolvedValue(metric)
    vi.spyOn(agentMetricApi,'assess').mockResolvedValue([verdict])
    const sheet=mount(createApp(ExtractionSheet,{day,canInspect:true,canWork:true,onCarry:carry})) as unknown as {add:(entry:Reference)=>void}
    sheet.add(ref)
    await vi.waitFor(()=>expect(button('带入字段定位')).toBeTruthy())
    button('带入字段定位').click()
    await vi.waitFor(()=>expect(carry).toHaveBeenCalledWith('work',{datasetId:'source',columnId:'source.key',columnName:'approved_total'}))
    expect(get).toHaveBeenCalledTimes(2)
    let resolve!:(m:Metric)=>void
    get.mockReturnValue(new Promise(done=>{resolve=done}))
    sheet.add(ref)
    await vi.waitFor(()=>expect(get).toHaveBeenCalledTimes(3))
    button('移除').click()
    resolve(metric)
    await new Promise(done=>setTimeout(done,0))
    expect(host.textContent).not.toContain('approved_total')
  })
  it('关联核验通过才以批准的字段和规则编写说明，排除 SQL 与过期凭证',async()=>{
    const input:PlanInput={period:day,mode:'fields',datasetId:'a',contractId:'contract',relationId:'edge',profile:'business',
      fieldIds:['f1'],targetFieldIds:['f2']}
    const plan:Plan={request:input,id:'plan1',status:'ready',receipt:'receipt',sql:'SELECT secret',sqlExecuted:false,period:day,
      profile:'business',evidence:['已批关联'],checks:[{status:'passed',label:'范围',detail:'通过'}],summary:'单跳',
      expiresAt:new Date(Date.now()+60_000).toISOString()}
    const binding:Reference={kind:'plan',id:'plan1',period:day,receipt:'receipt',input}
    vi.spyOn(planApi,'explore').mockResolvedValue({asset:{datasetId:'a',tableName:'table_a',fields:[{id:'f1',name:'key_one'}]},
      contract:{id:'contract',status:'approved'},relations:[{id:'edge',status:'approved',cardinality:'one_to_one',targetContract:{status:'approved'},
        target:{tableName:'table_b',fields:[{id:'f2',name:'key_two'}]},pairs:[{left:'f1',right:'f2',role:'日期'}]}]} as unknown as ContractExplorer)
    const restored=vi.spyOn(planApi,'restore').mockResolvedValue(plan)
    const row=await resolveReference(binding,day,status,signal)
    const text=specification(day,'核对期末余额',[row])
    expect(text).toContain('key_one = key_two')
    expect(text).not.toContain('SELECT secret')
    expect(()=>specification(day,'核对期末余额',[{...row,expires:0}])).toThrow()
    restored.mockResolvedValue({...plan,receipt:'replaced'})
    await expect(resolveReference(binding,day,status,signal)).rejects.toThrow()
    restored.mockResolvedValue({...plan,sqlExecuted:true})
    await expect(resolveReference(binding,day,status,signal)).rejects.toThrow()
  })
  it('任务只带入已复核的映射与条件缺口，待本人复核的结果不导出',async()=>{
    const task={id:'t',version:2,revision:1,kind:'extraction',status:'completed',period:null,question:'private request',
      result:{sqlExecuted:false,reviewScope:'fields_only',mappings:[{name:'合成字段',field:'unit'}],sql:'SELECT secret',
        evidence:['元数据表'],reviewChecklist:[{label:'日期',gap:'未设置统计日'}]}} as WorkDetail
    const receipt:Reference={kind:'work',id:'t',version:2,period:day}
    const get=vi.spyOn(workApi,'detail').mockResolvedValue(task)
    const row=await resolveReference(receipt,day,status,signal)
    const text=specification(day,'核对',[row])
    expect(text).toContain('合成字段')
    expect(text).toContain('未设置统计日')
    expect(text).not.toMatch(/SELECT secret|private request/)
    expect(()=>specification(day,'客户明细',[row])).toThrow()
    get.mockResolvedValue({...task,status:'awaiting_review'})
    await expect(resolveReference(receipt,day,status,signal)).rejects.toThrow()
  })
})
