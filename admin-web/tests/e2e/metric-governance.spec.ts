import { test, expect, type Page } from '@playwright/test'
import type { Spec, Version, Action } from '../../src/metricGovernance'

const result = {
  datasetId:'asset', columnId:'column', formCode:'G01', itemCode:'GREEN', position:'C06', formVersion:'2026',
  frequency:'MONTH', dimensions:['机构','行业'], additiveDimensions:['机构'], conditions:'按月末批次剔除小计行',
} as const
const api = '/api/v1/admin/organization/metrics'

async function setup(page:Page, role:'author'|'review'|'publish', status:Version['status'], userId={author:1,review:2,publish:3}[role], override:Partial<Version>={}) {
  const details={tableName:'ads.loan',bizName:'贷款月报',columnName:'balance'}
  const item:Version={
    id:'m', departmentId:'d', versionId:'v', revision:4, version:1, authorId:1, reviewerId:status==='APPROVED'?2:null,
    publisherId:null, reviewNote:'', status, kind:'BASE', code:'BAL', name:'贷款余额', topic:'贷款', timeBehavior:'SNAPSHOT',
    unit:'元', geography:'客户所在地', definition:'客户贷款合计', validFrom:'2026-01-01', formula:'', dependencies:[],
    aggregation:'同一时点求和', filters:'仅贷款', sourceTitle:'贷款制度', sourceClause:'第一条', nullPolicy:'缺报须复核',
    results:[{...result, ...details, dimensions:[...result.dimensions], additiveDimensions:[...result.additiveDimensions]}],
  }
  Object.assign(item,override)
  const writes:{method:string;path:string;body:{spec:Spec;action:Action;note:string}}[]=[]
  const queries:string[]=[]
  await page.route('**/api/v1/**', route=>{
    const req=route.request(), {pathname:path,searchParams}=new URL(req.url()), method=req.method()
    const ok=(data:unknown)=>route.fulfill({json:{code:'OK',data,total:Array.isArray(data)?data.length:undefined}})
    if(path.endsWith('/auth/me'))return ok({id:userId,role:'SCOPED',scopedPilot:true,username:role,orgManage:false,knowledgeManage:true})
    if(path.endsWith('/knowledge/context'))return ok({userId,metricsEnabled:true,departments:[{id:'d',name:'合成部门',actions:[role]}]})
    if(path.endsWith('/knowledge/rules'))return ok([])
    if(method==='GET' && path.startsWith(api) && searchParams.get('departmentId')==='d'){
      if(path===api && searchParams.has('beforeVersion')){
        expect(searchParams.get('metricId')).toBe(item.id)
        expect(searchParams.get('status')).toBe('PUBLISHED')
        return ok([{...item,versionId:'previous',version:1,status:'PUBLISHED',results:item.results.map(r=>({...r,datasetId:'other-asset',columnId:'other-column'}))}])
      }
      if(path===api)return ok([item])
      if(path===api+'/assets'){
        queries.push(searchParams.get('q')||'')
        return ok([{datasetId:'asset',...details,columns:[{columnId:'column',columnName:'balance',cnName:'余额'}]}])
      }
    }
    if(path.startsWith(api) && ['POST','PUT'].includes(method)){
      const body=req.postDataJSON()
      writes.push({method,path,body})
      if(body.spec){
        Object.assign(item,body.spec,{
          results:body.spec.results.map((r:Spec['results'][number])=>({...r,...details})),status:'DRAFT',
          revision:method==='POST'?1:item.revision+1, versionId:method==='POST'?'new':item.versionId,
        })
      }else{
        const next:Record<Action,Version['status']>={submit:'PENDING_REVIEW',approve:'APPROVED',reject:'REJECTED',publish:'PUBLISHED',withdraw:'WITHDRAWN'}
        item.status=next[body.action as Action]
        item.revision++
      }
      return ok(item)
    }
    return route.fulfill({status:404})
  })
  await page.goto('/')
  const button=(name:string)=>page.getByRole('button',{name,exact:true})
  const click=(name:string)=>button(name).click()
  const confirm=async(name:string)=>{
    await click(name)
    await click('确认')
    await expect(page.getByText('操作成功 · '+name)).toBeVisible()
  }
  await click('指标治理')
  await expect(button('查看版本')).toBeEnabled()
  return {writes, queries, button, click, confirm}
}

test('author selects an approved ADS column and identifies a fixed report cell', async({page})=>{
  const {click,writes,queries}=await setup(page,'author','PUBLISHED')
  await click('新增指标')
  const field=(label:string)=>page.getByRole('dialog').getByLabel(label)
  for(const [label,value] of Object.entries({
    指标编码:'GREEN_BAL',指标名称:'绿色贷款余额',业务体系:'重点领域金融',业务主题:'绿色金融',计量单位:'元',地区归属:'客户所在地',指标定义:'合规绿色贷款余额',
  }))await field(label).fill(value)
  await click('添加结果绑定')
  await field('检索 ADS 表').fill('贷款')
  await click('检索 ADS 表')
  await expect.poll(()=>queries.at(-1)).toBe('贷款')
  await field('ADS 结果表').selectOption('asset')
  await field('结果字段').selectOption('column')
  for(const [label,value] of Object.entries({
    报表编号:'G01',表样版本:'2026',表项编码:'GREEN',行列位置:'c00',业务维度:'机构、行业',结果定位条件:result.conditions,
  }))await field(label).fill(value)
  await page.getByRole('checkbox',{name:'机构'}).check()
  await click('保存指标草稿')
  await expect(page.getByText(/位置应为列字母/)).toBeVisible()
  expect(writes).toHaveLength(0)
  await field('行列位置').fill('c06')
  await click('保存指标草稿')
  await expect(page.getByText('指标草稿已保存')).toBeVisible()
  expect(writes[0]).toMatchObject({method:'POST',path:api,body:{departmentId:'d',spec:{code:'GREEN_BAL',systemCode:'重点领域金融'}}})
  expect(writes[0].body.spec.results).toEqual([result])
})

test('version draft preserves original binding and submits its new revision',async({page})=>{
  const {click,confirm,writes}=await setup(page,'author','PUBLISHED')
  await click('查看版本')
  await click('编制新版本')
  await expect(page.getByLabel('指标编码')).toBeDisabled()
  await page.getByLabel('指标定义').fill('更新后的定义')
  await click('保存指标草稿')
  await confirm('送审')
  expect(writes[0]).toMatchObject({method:'POST',path:api,body:{baseVersionId:'v',spec:{definition:'更新后的定义'}}})
  expect(writes[0].body.spec.results).toEqual([result])
  expect(writes[1]).toEqual({method:'POST',path:api+'/new/actions',body:{action:'submit',revision:1,note:''}})
})

test('correct a rejected draft, validate dependencies and save a definition without results',async({page})=>{
  const {click,confirm,button,writes}=await setup(page,'author','REJECTED')
  await click('查看版本')
  await expect(button('送审')).toHaveCount(0)
  await click('编辑草稿')
  await click('移除结果')
  await page.getByLabel('指标类型').selectOption('COMPOSITE')
  await page.getByLabel('依赖指标编码').fill('BASE_A，BAL')
  await page.getByLabel('计算说明').fill('将两项贷款余额相加')
  await click('保存指标草稿')
  await expect(page.getByText(/不能重复或引用当前指标/)).toBeVisible()
  await page.getByLabel('依赖指标编码').fill('BASE_A，BASE_B')
  await click('保存指标草稿')
  await confirm('送审')
  expect(writes[0]).toMatchObject({method:'PUT',path:api+'/v',body:{revision:4,spec:{dependencies:['BASE_A','BASE_B'],results:[]}}})
  expect(writes[1].body).toEqual({action:'submit',revision:5,note:''})
})

test('independent reviewers must enter an opinion before accepting or rejecting',async({page})=>{
  const {click,button,confirm,writes}=await setup(page,'review','PENDING_REVIEW')
  await expect(button('新增指标')).toHaveCount(0)
  await click('查看版本')
  await expect(page.getByText('ads.loan.balance')).toBeVisible()
  for(const label of ['审核通过','退回'])await expect(button(label)).toBeDisabled()
  const note='已核对制度条款、计算口径与报表位置'
  await page.getByLabel('审核意见').fill(note)
  await confirm('审核通过')
  expect(writes[0].body).toEqual({action:'approve',note,revision:4})
  await expect(button('发布')).toHaveCount(0)
  await expect(button('审核通过')).toHaveCount(0)
  await expect(button('退回')).toBeDisabled()
  const reason='字段已经变更，发布前请重新核对绑定'
  await page.getByLabel('审核意见').fill(reason)
  await confirm('退回')
  expect(writes[1].body).toEqual({action:'reject',note:reason,revision:5})
  await expect(button('退回')).toHaveCount(0)
})

test('a reviewer cannot approve their own version',async({page})=>{
  const {click,button}=await setup(page,'review','PENDING_REVIEW',1)
  await click('查看版本')
  await expect(page.getByText('ads.loan.balance')).toBeVisible()
  await expect(button('审核通过')).toHaveCount(0)
  await expect(button('退回')).toHaveCount(0)
})

test('publisher releases and withdraws with an explicit reason',async({page})=>{
  const {click,confirm,button,writes}=await setup(page,'publish','APPROVED')
  await click('查看版本')
  await confirm('发布')
  await expect(button('撤回')).toBeDisabled()
  const note='新制度已取消此项报送要求'
  await page.getByLabel('撤回原因').fill(note)
  await confirm('撤回')
  expect(writes.map(w=>w.body)).toEqual([{action:'publish',revision:4,note:''},{action:'withdraw',revision:5,note}])
})

test('filtered list cannot hide a later draft or a same-name source change',async({page})=>{
  const {click,button}=await setup(page,'author','PUBLISHED',1,{version:2,isLatest:false})
  await click('查看版本')
  await expect(page.locator('.registry article')).toContainText('已有后续版本')
  await expect(button('编制新版本')).toHaveCount(0)
  const binding=page.locator('.registry article tr').filter({hasText:'结果绑定'})
  await expect(binding).toContainText('other-asset')
  await expect(binding).toContainText('other-column')
})
