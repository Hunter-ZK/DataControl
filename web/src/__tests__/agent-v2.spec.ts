import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, nextTick, type App } from 'vue'
import { http, streamAgentTurn } from '@/api/client'
import { agentMetricApi, metricApi, type MetricVersion } from '@/api/metricLibrary'
import { sameEvidence, type GuidanceAnswer } from '@/api/guidance'
import { containsSensitiveInput } from '@/utils/metadataInput'
import { boundTable, safeMessage, sameDelivery } from '@/components/agent/receipt'
import { useAgentConversations } from '@/composables/useAgentConversations'
import ScopedAgentPanel from '@/components/ScopedAgentPanel.vue'
import ScopedMetricAgent from '@/components/ScopedMetricAgent.vue'
import MetricHistory from '@/components/MetricHistory.vue'

let app:App|undefined
const host=document.createElement('div')
const day='2026-09-30'
function mount(view:App){
  document.body.append(host)
  app=view
  view.mount(host)
}
afterEach(()=>{
  app?.unmount()
  app=undefined
  host.remove()
  localStorage.clear()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})
const packet=(data:unknown)=>({data:{code:'OK',data}})
const keys=['business','report','developer','governance','manager','auditor']
const profiles=keys.map(key=>({key,label:key+'岗位',instruction:'按已发布资料整理',version:3}))
const status={v2:true,available:true,model:false,work:false,profiles,capabilities:['guidance','metric']}
function guidance(profile='business'){
  return {id:'guidance1',state:'ready',revision:2,label:'核对来源',summary:'已核对发布记录',period:day,rightPeriod:day,
    perspective:{key:profile,label:profile+'岗位',version:3,focus:'按照岗位查看',
      layout:profile==='developer'?'steps':'summary',lines:[(profile==='developer'?'1. ':'')+profile+' 摘要']},
    assumptions:[{label:'统计日',value:day}],checks:['授权有效'],hints:[{label:'候选词根',detail:'示例别名'}],
    evidence:[{reportCode:'F01',itemCode:'M01',name:'合成口径',version:2,versionId:'v2',itemId:'i1',
      validFrom:'2026-03-01',sourceTitle:'合成制度',sourceClause:'一',tableName:'not_visible',columnName:'not_visible'}],
    choices:[],dimensions:[],related:[],notes:[]}
}
function mockGuidance(){
  const state={allowed:true,changed:false}
  const get=vi.spyOn(http,'get').mockImplementation(async(path,config)=>{
    if(path.endsWith('/status'))return packet(state.allowed?status:{...status,available:false,capabilities:[]})
    if(path.endsWith('/guidance1')){
      if(!state.allowed)throw Error('closed')
      const value=guidance((config?.params as {profile?: string}|undefined)?.profile)
      if(state.changed)value.evidence[0].versionId='new'
      return packet(value)
    }
    return packet([])
  })
  const post=vi.spyOn(http,'post').mockResolvedValue(packet(guidance()))
  return {state,get,post}
}
const start=()=>mount(createApp(ScopedAgentPanel,{itemId:'i1',itemVersionId:'v2',initialPeriod:day,metricsEnabled:true}))

describe('组织版岗位、证据与授权',()=>{
  it('切换六岗位时重验同一条记录，注意技术范围不随岗位变化',async()=>{
    const {get,post}=mockGuidance()
    start()
    await vi.waitFor(()=>expect(host.textContent).toContain('business 摘要'))
    expect(post.mock.calls[0][1]).toMatchObject({itemId:'i1',itemVersionId:'v2',period:day,profile:'business'})
    expect(get.mock.calls.some(c=>c[0]==='/scoped/agent/report-items')).toBe(true)
    expect(get.mock.calls.some(c=>c[0]==='/scoped/reports/items')).toBe(false)
    const selector=host.querySelector<HTMLSelectElement>('.profile-strip select')!
    expect(selector.options).toHaveLength(6)
    for(const key of keys.slice(1)){
      selector.value=key
      selector.dispatchEvent(new Event('change'))
      await vi.waitFor(()=>expect(host.textContent).toContain(key+' 摘要'))
      expect(host.querySelector('.brief-main ul')?.classList.contains('steps')).toBe(key==='developer')
      expect(host.textContent).not.toContain('not_visible')
      expect(host.textContent).toContain('适用性待核对')
      expect(host.textContent).toContain(day)
    }
    expect(get.mock.calls.filter(c=>c[0].endsWith('/guidance1'))).toHaveLength(5)
    host.querySelector<HTMLButtonElement>('.conditions button')!.click()
    await nextTick()
    expect(host.querySelector('.response')).toBeNull()
    expect(host.querySelector<HTMLTextAreaElement>('textarea')!.value).toBe('合成口径')
  })
  it('复制前版本变化则不写剪贴板，并移除旧答案',async()=>{
    const {state}=mockGuidance()
    const writeText=vi.fn()
    vi.stubGlobal('navigator',{clipboard:{writeText}})
    start()
    await vi.waitFor(()=>expect(host.querySelector('.receipt button')).toBeTruthy())
    state.changed=true
    host.querySelector<HTMLButtonElement>('.receipt button')!.click()
    await vi.waitFor(()=>expect(host.textContent).toContain('未复制'))
    expect(writeText).not.toHaveBeenCalled()
    expect(host.textContent).not.toContain('合成口径')
  })
  it('切回页面权限失效时不保留上一条回答',async()=>{
    const {state}=mockGuidance()
    start()
    await vi.waitFor(()=>expect(host.textContent).toContain('business 摘要'))
    state.allowed=false
    window.dispatchEvent(new Event('focus'))
    await vi.waitFor(()=>expect(host.textContent).toContain('暂未开放智能指引'))
    expect(host.textContent).not.toContain('合成口径')
  })
  it('历史依据绑定原统计日和截止时间，不进入任务或指标复用',async()=>{
    const {post}=mockGuidance()
    const asOf='2026-10-01T13:30:00.000Z'
    mount(createApp(ScopedAgentPanel,{itemId:'i1',itemVersionId:'v2',initialPeriod:day,asOf,metricsEnabled:true}))
    await vi.waitFor(()=>expect(host.textContent).toContain('历史依据'))
    expect(post.mock.calls[0][1]).toMatchObject({itemId:'i1',itemVersionId:'v2',asOf,period:day})
    expect(host.textContent).not.toContain('指标复用')
    expect(host.querySelector<HTMLInputElement>('input[type="date"]')!.disabled).toBe(true)
  })
  it('不能沿用不同岗位或日期的旧回执',()=>{
    const row=guidance() as unknown as GuidanceAnswer
    expect(sameEvidence(row,{...row})).toBe(true)
    expect(sameEvidence(row,{...row,period:'2026-10-01'})).toBe(false)
    expect(sameEvidence(row,guidance('manager') as unknown as GuidanceAnswer)).toBe(false)
  })
})

describe('指标复用与口径沿革',()=>{
  it('Agent 使用专用指标 API，权限拒绝不能退回普通目录',async()=>{
    const legacy=vi.spyOn(metricApi,'list')
    const scoped=vi.spyOn(agentMetricApi,'list').mockRejectedValue(Error('closed'))
    mount(createApp(ScopedMetricAgent,{initialQuery:'绿色贷款余额',initialPeriod:day,agentScope:true}))
    const date=host.querySelector<HTMLInputElement>('[type=date]')!
    expect(date.value).toBe(day)
    host.querySelector('form')!.dispatchEvent(new Event('submit'))
    await vi.waitFor(()=>expect(host.textContent).toContain('当前指标不可用'))
    expect(scoped.mock.calls[0][0]).toEqual({period:day,q:'绿色贷款余额'})
    expect(legacy).not.toHaveBeenCalled()
  })
  it('切换筛选时继续使用当期，多个日期则等待澄清',async()=>{
    mount(createApp(ScopedMetricAgent,{initialQuery:'',initialPeriod:day,agentScope:true}))
    const input=host.querySelector('textarea')!
    input.value='绿色贷款余额'
    input.dispatchEvent(new Event('input'))
    await nextTick()
    expect(host.querySelector<HTMLInputElement>('[type=date]')!.value).toBe(day)
    input.value='2026年9月和10月的绿色贷款余额'
    input.dispatchEvent(new Event('input'))
    await nextTick()
    expect(host.querySelector<HTMLInputElement>('[type=date]')!.value).toBe('')
    expect(host.querySelector<HTMLButtonElement>('.lookup')!.disabled).toBe(true)
  })
  it('list、detail、assess 均不会跨入普通指标目录',async()=>{
    const get=vi.spyOn(http,'get').mockResolvedValue(packet([]))
    const post=vi.spyOn(http,'post').mockResolvedValue(packet([]))
    const signal=new AbortController().signal
    await agentMetricApi.list({period:day},0,8,signal)
    await agentMetricApi.detail('M1',day,signal)
    await agentMetricApi.assess('M1',{period:day,versionId:'v1',frequency:'MONTH',dimensions:[],geography:'机构',unit:'元'},signal)
    expect(get.mock.calls.map(c=>c[0])).toEqual(['/scoped/agent/metrics','/scoped/agent/metrics/M1'])
    expect(post.mock.calls[0][0]).toBe('/scoped/agent/metrics/M1/assess')
  })
  it('只有过滤条件变化也明确提示统计范围变化',async()=>{
    const row={id:'m1',versionId:'v2',version:2,name:'余额',unit:'元',filters:'含本币'}
    vi.spyOn(metricApi,'history').mockResolvedValue([row,{...row,versionId:'v1',version:1,filters:'含本外币'}] as unknown as MetricVersion[])
    mount(createApp(MetricHistory,{id:'m1',period:day,versionId:'v2'}))
    await vi.waitFor(()=>expect(host.textContent).toContain('统计范围有变化'))
    expect(host.textContent).not.toContain('版本有效期有变化')
  })
})

describe('标准版绑定、回放和流式协议',()=>{
  it('不传会话令牌、表名或中文前缀，不把调试事件作为进展',async()=>{
    const seen:string[]=[]
    const fetch=vi.fn(async(_path:string,_init:RequestInit)=>new Response(
      '{"type":"activity","event":{"type":"debug_event"}}\n{"type":"answer_delta","text":"pending"}\n'+
      '{"type":"result","result":{"answer":"已核对"}}\n'))
    vi.stubGlobal('fetch',fetch)
    await streamAgentTurn('核对依据','provider','run',e=>seen.push(e.type),new AbortController().signal,
      'deepseek','conversation','核对依据','standard',false,256,
      boundTable({assetId:'T1',tableName:'hidden',bizName:'隐藏',versionId:'v3',period:day}))
    const body=JSON.parse(String(fetch.mock.calls[0][1].body))
    expect(body).toMatchObject({question:'核对依据',conversationId:'conversation',
      boundAssetRefs:[{type:'TABLE',id:'T1',versionId:'v3',period:day}]})
    expect(body.sessionId).toBeUndefined()
    expect(body.boundAssetRefs[0].tableName).toBeUndefined()
    expect(seen).toEqual(['result'])
  })
  it('仅缓存自己的业务会话标识，服务器撤回后从列表移除',()=>{
    localStorage.setItem('datacontrol_user',JSON.stringify({id:77}))
    const store=useAgentConversations(()=>true)
    const chat=store.create('未落盘的标题',null)
    store.attachServerId(chat.id,'server-id')
    store.syncActive([{role:'user',text:'未落盘的问题'}],null)
    expect(store.rememberedServerId()).toBe('server-id')
    expect(JSON.stringify(localStorage)).not.toContain('未落盘')
    store.mergeServer([])
    expect(store.conversations.value).toHaveLength(0)
    expect(store.rememberedServerId()).toBeNull()
  })
  it('缺少校验的 SQL、内部事件或不同的成果不能交付',()=>{
    const row=safeMessage({role:'assistant',text:'草案',sql:'select 1'})
    expect(row.sql).toBeUndefined()
    expect(safeMessage({role:'assistant',text:'说明',events:[{type:'debug_event'}]}).events).toEqual([])
    expect(sameDelivery(row,{...row,text:'其他'})).toBe(false)
  })
  it('仅拦截敏感输入，保留一般元数据描述',()=>{
    expect(containsSensitiveInput('人工样例密钥=blocked')).toBe(true)
    expect(containsSensitiveInput('贷款余额按机构汇总的字段定义')).toBe(false)
  })
})
