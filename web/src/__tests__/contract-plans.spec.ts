import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, nextTick, type App } from 'vue'
import { deliverable, planApi, sameBinding, type ContractExplorer, type Plan, type PlanInput } from '@/api/contractPlans'
import ScopedContractPanel from '@/components/ScopedContractPanel.vue'
import ScopedAgentPanel from '@/components/ScopedAgentPanel.vue'
import { http } from '@/api/client'

const input:PlanInput={period:'2026-11-30',profile:'business',datasetId:'left',contractId:'grain',relationId:'link',mode:'fields',
  fieldIds:['left.day'],targetFieldIds:['right.day']}
const field=(id:string)=>({id,name:id,label:'统计日期',type:'date'})
const asset=(id:string)=>({datasetId:id,bizName:id+'台账',tableName:id+'_dict',departmentId:'d',fields:[field(id+'.day')],hasRelations:id==='left'})
const grain:NonNullable<ContractExplorer['contract']>={datasetId:'left',status:'approved',authorId:1,reviewerId:2,
  validTo:null,windowStart:null,windowEnd:null,requiredPartition:false,id:'grain',version:1,kind:'dataset',grain:'机构月末',keys:input.fieldIds,roles:{'left.day':'统计日'},
  businessDate:'left.day',snapshotCycle:'month',partitionState:'none',partitionKeys:[],tableType:'snapshot',
  source:'合成规则',unique:true,validFrom:'2026-01-01',snapshotMeasures:[],distinctKeys:['left.day']}
const explorer:ContractExplorer={asset:asset('left'),contract:grain,relations:[{datasetId:'left',targetId:'right',status:'approved',
  authorId:1,reviewerId:2,validTo:null,source:'合成规则',direction:'left_to_right',preserve:'left',aggregateSide:'left',
  nullPolicy:'no_match',timeAlignment:'same_day',id:'link',version:1,kind:'join',target:asset('right'),
  cardinality:'one_to_one',validFrom:'2026-01-01',targetContract:grain,pairs:[{left:'left.day',right:'right.day',role:'统计日'}]}],
  lineage:[{...asset('next'),source:'加工血缘',direction:'upstream'}]}
const result=(change:Partial<Plan>={}):Plan=>({id:'save',period:input.period,profile:input.profile,request:input,status:'ready',
  checks:[{label:'静态核对',status:'passed',detail:'通过'}],summary:'仅供复核',evidence:['合成'],
  sql:'SELECT field FROM synthetic_dictionary',sqlExecuted:false,receipt:'a'.repeat(64),
  expiresAt:new Date(Date.now()+120000).toISOString(),...change})
const host=document.createElement('div')
let active:App
afterEach(()=>{active?.unmount();host.remove();vi.restoreAllMocks();vi.unstubAllGlobals()})
const profiles=[{key:'business',label:'业务',version:1,instruction:'说明口径'}]
async function mount(allowDrafts=true,detail=explorer){
  vi.spyOn(planApi,'catalog').mockResolvedValue({data:[asset('left')],total:1,nextOffset:null})
  vi.spyOn(planApi,'explore').mockResolvedValue(detail)
  vi.spyOn(planApi,'recent').mockResolvedValue([{...input,id:'save',createdAt:new Date().toISOString()}])
  document.body.append(host)
  active=createApp(ScopedContractPanel,{initialPeriod:input.period,initialProfile:input.profile,allowDrafts,profiles})
  active.mount(host)
  await vi.waitFor(()=>expect(host.textContent).toContain('机构月末'))
}
const button=(text:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent?.includes(text))!
async function produce(value:Plan){
  vi.spyOn(planApi,'create').mockResolvedValue(value)
  await mount()
  expect(button('生成并静态核验').disabled).toBe(true)
  button('选用两侧关联键').click()
  host.querySelector<HTMLInputElement>('.agree input')!.click()
  await nextTick()
  button('生成并静态核验').click()
  await vi.waitFor(()=>expect(planApi.create).toHaveBeenCalledWith(input))
}
describe('授权字典关联核对',()=>{
  it('可一键选择全部 32 对已批字段',async()=>{
    const detail=structuredClone(explorer)
    const link=detail.relations[0]!
    for(let i=1;i<32;i++){
      const left='left.key'+i,right='right.key'+i
      detail.asset.fields.push(field(left))
      link.target.fields.push(field(right))
      link.pairs.push({left,right,role:'联合键'+i})
    }
    await mount(true,detail)
    button('选用两侧关联键').click()
    host.querySelector<HTMLInputElement>('.agree input')!.click()
    await nextTick()
    expect(host.querySelectorAll('.field-list input:checked')).toHaveLength(64)
    expect(button('生成并静态核验').disabled).toBe(false)
  })
  it('筛选不丢失已选字段，修改选择后需要重新确认',async()=>{
    await mount()
    button('选用两侧关联键').click()
    const agreed=host.querySelector<HTMLInputElement>('.agree input')!
    agreed.click()
    await nextTick()
    const search=host.querySelector<HTMLInputElement>('[aria-label="筛选左侧字段"]')!
    search.value='missing'
    search.dispatchEvent(new Event('input'))
    await nextTick()
    expect(host.textContent).toContain('没有匹配字段')
    expect(button('生成并静态核验').disabled).toBe(false)
    host.querySelector<HTMLInputElement>('.field-list input[type=checkbox]')!.click()
    await nextTick()
    expect(agreed.checked).toBe(false)
    expect(button('生成并静态核验').disabled).toBe(true)
  })
  it('回到页面重新核验授权，保留同版已授权字段但撤回勾选确认',async()=>{
    await mount()
    button('选用两侧关联键').click()
    host.querySelector<HTMLInputElement>('.agree input')!.click()
    await nextTick()
    window.dispatchEvent(new Event('focus'))
    await vi.waitFor(()=>expect(planApi.explore).toHaveBeenCalledTimes(2))
    await vi.waitFor(()=>expect(host.querySelectorAll('.field-list input:checked')).toHaveLength(2))
    expect(host.querySelector<HTMLInputElement>('.agree input')!.checked).toBe(false)
  })
  it('按独立开关、技术资料与血缘权限同时开放',async()=>{
    for(const [contracts,capabilities,canSee] of [[false,['technical','lineage'],false],[true,['technical'],false],
      [true,['lineage'],false],[true,['technical','lineage'],true]] as const){
      vi.spyOn(http,'get').mockImplementation(async path=>({data:{code:'OK',data:path.endsWith('status')
        ?{profiles,v2:true,available:true,work:false,model:false,contracts,capabilities:['guidance',...capabilities]}:[]}}))
      document.body.append(host)
      active=createApp(ScopedAgentPanel,{initialPeriod:input.period})
      active.mount(host)
      // Wait for the actual permission-dependent UI, independent of welcome copy.
      await vi.waitFor(()=>expect(host.querySelector('form[aria-label="核对报送依据"]')).not.toBeNull())
      expect(!!button('关联核对')).toBe(canSee)
      active.unmount()
      vi.restoreAllMocks()
    }
  })
  it.each([true,false])('从资产页进入时复核原表、日期和关联权限 %s',async contracts=>{
    const capabilities=['guidance','lineage','technical']
    vi.spyOn(http,'get').mockImplementation(async path=>({data:{code:'OK',data:path.endsWith('status')
      ?{profiles,v2:true,available:true,work:false,model:false,contracts,capabilities}:[]}}))
    vi.spyOn(planApi,'catalog').mockResolvedValue({data:[asset('other')],total:1,nextOffset:null})
    const get=vi.spyOn(planApi,'explore').mockResolvedValue(explorer)
    document.body.append(host)
    active=createApp(ScopedAgentPanel,{datasetId:'left',initialContract:true,initialPeriod:input.period})
    active.mount(host)
    if(contracts){
      await vi.waitFor(()=>expect(host.textContent).toContain('机构月末'))
      expect(get).toHaveBeenCalledWith('left',input.period)
    }else{
      await vi.waitFor(()=>expect(host.textContent).toContain('当前账号无法核对该表的关联'))
      expect(get).not.toHaveBeenCalled()
    }
  })
  it('分散在不同部门的权限不能拼接成生成权限',async()=>{
    const capabilities=['guidance','lineage','technical','draft','sql_generate','sql_validate']
    vi.spyOn(http,'get').mockImplementation(async path=>({data:{code:'OK',data:path.endsWith('status')
      ?{profiles,v2:true,available:true,work:false,model:false,contracts:true,associationPlans:false,capabilities}:[]}}))
    vi.spyOn(planApi,'catalog').mockResolvedValue({data:[asset('left')],total:1,nextOffset:null})
    vi.spyOn(planApi,'explore').mockResolvedValue(explorer)
    document.body.append(host)
    active=createApp(ScopedAgentPanel,{initialPeriod:input.period})
    active.mount(host)
    await vi.waitFor(()=>expect(button('关联核对')?.disabled).toBe(false))
    button('关联核对').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('生成和校验草案需额外授权'))
    expect(button('生成并静态核验')).toBeUndefined()
  })
  it('浏览者可按需核对一跳，加工血缘不生成关联，禁用检查点与交付',async()=>{
    await mount(false)
    expect(planApi.recent).not.toHaveBeenCalled()
    expect(button('生成并静态核验')).toBeUndefined()
    expect(planApi.explore).toHaveBeenCalledTimes(1)
    button('上游').click()
    expect(planApi.explore).toHaveBeenLastCalledWith('next',input.period)
  })
  it('静态检查逐项通过，复制前重验绑定和回执',async()=>{
    const writeText=vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator',{clipboard:{writeText}})
    vi.spyOn(planApi,'copy').mockResolvedValue(result({receipt:'b'.repeat(64)}))
    await produce(result())
    await vi.waitFor(()=>expect(button('重新核验并复制')?.disabled).toBe(false))
    button('重新核验并复制').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('检查结果已变化'))
    expect(writeText).not.toHaveBeenCalled()
    expect(host.textContent).not.toContain('SELECT field')
  })
  it('阻断响应即使含有文本也不交付，正常显示阻断依据',async()=>{
    await produce(result({status:'blocked',checks:[{label:'统计日',status:'blocked',detail:'需选择月末'}]}))
    await vi.waitFor(()=>expect(host.textContent).toContain('需选择月末'))
    expect(host.textContent).not.toContain('SELECT field')
    expect(button('重新核验并复制')).toBeUndefined()
  })
  it('恢复时不能沿用已换版依据或重复执行规范化',async()=>{
    const saved=vi.spyOn(planApi,'restore').mockResolvedValue(result({normalized:true}))
    await mount()
    button('字段映射').click()
    await vi.waitFor(()=>expect(button('规范化并重验')?.disabled).toBe(true))
    saved.mockResolvedValue(result({request:{...input,relationId:'expired'}}))
    button('字段映射').click()
    await vi.waitFor(()=>expect(host.textContent).toContain('当前资料已变化'))
    expect(host.textContent).not.toContain('SELECT field')
  })
  it('回执过期、已执行、检验缺失或字段不一致时不能交付',()=>{
    expect(deliverable(result())).toBe(true)
    for(const change of [{sqlExecuted:true},{checks:[]},{receipt:undefined},{expiresAt:new Date(0).toISOString()}])
      expect(deliverable(result(change))).toBe(false)
    expect(sameBinding(input,{...input,fieldIds:[]})).toBe(false)
    expect(sameBinding(input,{...input,profile:'auditor'})).toBe(false)
  })
})
