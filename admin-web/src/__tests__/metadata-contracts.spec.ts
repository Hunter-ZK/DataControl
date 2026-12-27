import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, nextTick, type App } from 'vue'
import { http } from '@/api/client'
import ContractManager from '../components/ContractManager.vue'
import { ElMessage, ElMessageBox } from 'element-plus'

const unit={id:'u1',departments:[{id:'a1',name:'统计部'}],users:[{id:1,displayName:'甲'},{id:2,displayName:'乙'}]}
const asset=(datasetId:string)=>({datasetId,bizName:datasetId+'台账',tableName:datasetId+'_table',departmentId:'a1',hasContract:true,
  fields:[{id:datasetId+'.day',name:'day',label:'统计日',type:'date'}]})
const base=(id:string)=>({id,datasetId:id,version:3,kind:'dataset',status:'approved',authorId:1,reviewerId:2,grain:'每日',
  keys:[id+'.day'],roles:{[id+'.day']:'统计日'},unique:true,validFrom:'2026-01-01',validTo:null,source:'合成规范',
  businessDate:id+'.day',snapshotCycle:'day',tableType:'snapshot',partitionState:'unknown',partitionKeys:[],
  snapshotMeasures:[],distinctKeys:[],requiredPartition:false})
const proposal={datasetId:'left',targetId:'right',validFrom:'2026-01-01',validTo:null,source:'参考模板',templateId:'t1',
  direction:'left_to_right',cardinality:'unknown',baseVersion:0,pairs:[{left:'left.day',right:'right.day',role:'统计日'}],
  target:asset('right'),targetContract:base('right')}
const root='/admin/organization/tenants/u1/metadata-contracts/a1'
let app:App
const host=document.createElement('div')
const button=(label:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent?.includes(label))!
async function setup(rows:unknown[]=[]){
  const info={actorId:1,enabled:true,assets:[asset('left'),asset('right')],asset:asset('left'),contract:base('left'),
    relations:[],candidates:[proposal],history:rows,target:asset('right'),targetContract:base('right')}
  vi.spyOn(http,'get').mockResolvedValue({data:{code:'OK',data:info}})
  const post=vi.spyOn(http,'post').mockResolvedValue({data:{code:'OK'}})
  vi.spyOn(ElMessage,'success').mockImplementation(()=>({close:()=>undefined}))
  document.body.append(host)
  app=createApp(ContractManager,{unit})
  app.component('ElSelect',{render:()=>null})
  app.component('ElOption',{render:()=>null})
  app.mount(host)
  await vi.waitFor(()=>expect(host.textContent).toContain('每行代表'))
  return post
}
afterEach(()=>{app?.unmount();host.remove();vi.restoreAllMocks()})
describe('管理端粒度与关联',()=>{
  it('修订绑定部门和当前版本，未知分区不被静默改成非分区',async()=>{
    const post=await setup()
    button('修订定义').click()
    await nextTick()
    button('提交粒度复核').click()
    await vi.waitFor(()=>expect(post).toHaveBeenCalledWith(root+'/datasets',expect.objectContaining({
      datasetId:'left',baseVersion:3,partitionState:'unknown',businessDate:'left.day',roles:{'left.day':'统计日'}})))
  })
  it('提名保留模板证据，不自动核准未知基数',async()=>{
    const post=await setup()
    button('关联规则').click()
    await nextTick()
    button('提名关联').click()
    await nextTick()
    button('提交关联复核').click()
    await nextTick()
    expect(host.textContent).toContain('请确认基数')
    expect(post).not.toHaveBeenCalled()
    const select=host.querySelector<HTMLSelectElement>('form .grid select')!
    select.value='one_to_one'
    select.dispatchEvent(new Event('change',{bubbles:true}))
    await nextTick()
    button('提交关联复核').click()
    await vi.waitFor(()=>expect(post).toHaveBeenCalledWith(root+'/joins',expect.objectContaining({
      datasetId:'left',targetId:'right',pairs:proposal.pairs,cardinality:'one_to_one',templateId:'t1'})))
    const body=post.mock.calls[0][1] as Record<string,unknown>
    expect(body).not.toHaveProperty('target')
    expect(body).not.toHaveProperty('sql')
  })
  it('本人不能自审，依据变化后仅能驳回或撤销',async()=>{
    const post=await setup([{...base('left'),authorId:1,status:'pending',reviewerId:null},
      {...base('left'),id:'old',authorId:2,status:'stale',storedStatus:'pending',reviewerId:null},
      {...base('left'),id:'prior',status:'stale',storedStatus:'approved'}])
    button('版本复核').click()
    await nextTick()
    expect(host.textContent).toContain('本人提交，需他人复核')
    expect(button('批准发布')).toBeUndefined()
    expect(button('驳回')).toBeDefined()
    vi.spyOn(ElMessageBox,'confirm').mockResolvedValue('confirm' as Awaited<ReturnType<typeof ElMessageBox.confirm>>)
    button('撤回').click()
    await vi.waitFor(()=>expect(post).toHaveBeenCalledWith(root+'/decisions',{action:'revoke',ids:['prior']}))
  })
})
