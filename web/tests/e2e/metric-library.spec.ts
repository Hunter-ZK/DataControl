import {test, expect, type Page} from '@playwright/test'
import type {Metric, MetricDecision, MetricRef, MetricResult, ReuseRequest} from '../../src/api/metricLibrary'

const report:MetricRef = {
  itemId:'loan', versionId:'r1', reportCode:'G01', itemCode:'GREEN', position:'C06', formVersion:'2026.1',
  reportName:'绿色金融月报', datasetId:'source',
}
const cell:MetricResult = {
  datasetId:'ads', columnId:'balance', formCode:'G01', itemCode:'GREEN', position:'C06', formVersion:'2026.1',
  tableName:'ADS_GREEN_REPORT', bizName:'绿色贷款报送底表', columnName:'green_balance', frequency:'MONTH',
  dimensions:['机构','绿色分类'], additiveDimensions:['绿色分类'], conditions:'仅定位绿色贷款表项',
}
const green:Metric = {
  id:'green', versionId:'v1', version:1, code:'GREEN_BALANCE', name:'绿色贷款余额', topic:'绿色金融', kind:'BASE',
  definition:'月末符合绿色目录的贷款本金', unit:'元', geography:'机构所在地', timeBehavior:'SNAPSHOT', formula:'',
  dependencies:[], filters:'按主分类去重', aggregation:'月末余额不能跨期累加', nullPolicy:'缺失单列复核',
  sourceTitle:'绿色金融制度', sourceClause:'第五条', validFrom:'2026-01-01', validTo:null,
  results:[cell], references:[report], inputs:[], dependents:[{id:'rate',code:'GREEN_RATE',name:'绿色贷款占比'}],
  underReview:false, blockedReasons:[],
}
const share:Metric = {...green,id:'rate', versionId:'v2', name:'绿色贷款占比', code:'GREEN_RATE', kind:'COMPOSITE',
  timeBehavior:'RATIO',unit:'%',formula:'绿色贷款余额 / 各项贷款余额',dependencies:['GREEN_BALANCE','LOAN'],
  inputs:[{id:green.id,code:green.code,name:green.name},{id:'loan',code:'LOAN',name:'各项贷款余额'}],
  dependents:[],references:[],results:[]}

async function setup(page:Page,agent=false,enabled=true) {
  const state = {blocked:false, forbidden:false, needs:[] as ReuseRequest[], queries:[] as URLSearchParams[]}
  await page.route('**/health', r=>r.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**', r=>{
    const {pathname:p,searchParams:params}=new URL(r.request().url())
    const ok=(data:unknown,extra={})=>r.fulfill({json:{code:'OK',data,...extra}})
    if(p.endsWith('/auth/me'))return ok({id:27,role:'SCOPED',scopedPilot:true,metricsEnabled:enabled})
    if(p.endsWith('/guidance/status'))return ok({available:agent,work:false})
    if(p.endsWith('/permissions'))return ok({tenantId:'a',grants:[]})
    if(p.endsWith('/metrics')){
      state.queries.push(params)
      const candidates=agent?[{...share,name:green.name},green]:[green,share]
      const rows=candidates.filter(m=>(!params.has('kind') || params.get('kind')===m.kind) &&
        (!params.has('q') || m.name.includes(params.get('q')!)))
      return ok(rows,{topics:['绿色金融'],total:rows.length,nextOffset:null})
    }
    if(p.endsWith('/metrics/green'))return ok(state.blocked
      ? {...green, underReview:true, blockedReasons:['报表已换版，请复核指标绑定']} : green)
    if(p.endsWith('/metrics/rate'))return ok(share)
    if(p.endsWith('/metrics/green/assess')){
      const need:ReuseRequest=r.request().postDataJSON()
      state.needs.push(need)
      if(state.forbidden)return r.fulfill({status:403})
      const row:MetricDecision = need.dimensions.includes('地区')
        ? {...cell,decision:'REJECT',reasons:['缺少维度地区，不能从汇总结果还原明细。']}
        : {...cell,decision:'DIRECT',reasons:['月末粒度与口径匹配']}
      return ok([row])
    }
    if(p.endsWith('/datasets/ads'))return ok({assetId:'ads',tableName:cell.tableName,bizName:cell.bizName,layerCode:'ADS',
      status:'ONLINE',columns:[{assetId:'balance',ordinalNo:1,columnName:'green_balance',cnName:'余额',dataType:'DECIMAL'}]})
    if(p.endsWith('/reports/items') || p.endsWith('/reports/items/loan')){
      const row = {...report,version:1,topic:'绿色金融',name:green.name,definition:green.definition,columnName:'green_balance',
        tableName:'DWS_GREEN_MONTHLY',validFrom:'2026-01-01',sourceTitle:'报送制度',sourceClause:'报表第六条'}
      return p.endsWith('/loan')?ok(row):ok([row],{total:1,nextOffset:null})
    }
    return ok([])
  })
  if(agent){
    await page.goto('/scoped/agent')
    return state
  }
  await page.goto('/scoped/metrics')
  await expect(page.getByRole('heading',{name:'指标库',exact:true})).toBeVisible()
  return state
}
const action = (page:Page,name:string) => page.getByRole('button',{name,exact:true})
const openGreen = (page:Page)=>action(page,'查看指标 绿色贷款余额 GREEN_BALANCE').click()

test('按期筛选和定位固定报表，复用判断与当前需求、版本和权限一致',async({page})=>{
  const state=await setup(page)
  await page.getByLabel('统计日期').fill('2026-09-30')
  await page.getByLabel('搜索指标').fill('绿色贷款')
  await action(page,'查询指标').click()
  await action(page,'绿色金融').click()
  await action(page,'基础指标').click()
  await openGreen(page)
  const query=state.queries.at(-1)!
  expect(Object.fromEntries(query)).toMatchObject({q:'绿色贷款',period:'2026-09-30',topic:'绿色金融',kind:'BASE'})
  await expect(page.getByText('单元格 C06')).toBeVisible()
  await page.getByLabel('统计日期').fill('2026-11-30')
  await action(page,'判断能否复用').click()
  await expect(page.getByText('可直接复用',{exact:true})).toBeVisible()
  expect(state.needs[0]).toEqual({versionId:'v1',period:'2026-09-30',frequency:'MONTH',dimensions:['机构','绿色分类'],
    unit:'元',geography:'机构所在地'})
  await page.getByLabel('补充目标维度').fill('地区')
  await expect(page.getByText('可直接复用',{exact:true})).toHaveCount(0)
  await action(page,'判断能否复用').click()
  await expect(page.getByText(/缺少维度地区/)).toBeVisible()
  state.forbidden=true
  await action(page,'判断能否复用').click()
  await expect(page.getByRole('alert')).toContainText('访问权限已变化')
  await expect(page.getByText('单元格 C06')).toHaveCount(0)
  await expect(page.getByText(/缺少维度地区/)).toHaveCount(0)
})

test('指标连接 ADS 字段、引用报表与上游依赖，受阻时展示原因',async({page})=>{
  const state=await setup(page)
  await openGreen(page)
  await action(page,'green_balance').click()
  await expect(page.locator('.field-profile')).toContainText('DECIMAL')
  await page.goBack()
  await page.getByRole('button',{name:/绿色金融月报/}).click()
  await expect(page.getByText('报表第六条',{exact:true})).toBeVisible()
  await page.goBack()
  await action(page,'口径与制度').click()
  await expect(page.getByText('第五条',{exact:true})).toBeVisible()
  await action(page,'计算依赖').click()
  await page.getByRole('button',{name:/绿色贷款占比/}).click()
  await expect(page.getByText(/没有登记可用的 ADS/)).toBeVisible()
  await action(page,'计算依赖').click()
  await expect(page.getByText(share.formula,{exact:true})).toBeVisible()
  state.blocked=true
  await page.getByRole('button',{name:/绿色贷款余额/}).click()
  await expect(page.getByRole('alert')).toContainText('报表已换版')
  await expect(action(page,'判断能否复用')).toHaveCount(0)
  await action(page,'返回指标库').click()
  await expect(action(page,'查看指标 绿色贷款余额 GREEN_BALANCE')).toBeFocused()
})

test('窄屏下可定位单元格和操作复用条件',async({page})=>{
  await page.setViewportSize({width:390,height:844})
  await setup(page)
  await openGreen(page)
  await action(page,'判断能否复用').click()
  await expect(page.getByText('单元格 C06')).toBeVisible()
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
test('Data Agent 拆解需求并要求确认同名候选，再给出固定报表依据',async({page})=>{
  const state=await setup(page,true)
  await action(page,'指标复用').click()
  const prompt=page.getByLabel('指标取数需求')
  await prompt.fill('2026年9月末，绿色贷款余额，按机构和绿色分类统计，归属机构所在地，单位元')
  await expect(page.getByLabel('指标名称或编码')).toHaveValue('绿色贷款余额')
  await expect(page.getByLabel('统计日期')).toHaveValue('2026-09-30')
  expect(state.queries).toHaveLength(0)
  await action(page,'检索候选').click()
  await expect(page.getByText('选择口径 · 2')).toBeVisible()
  expect(state.queries[0].get('q')).toBe('绿色贷款余额')
  await expect(action(page,'判断能否复用')).toHaveCount(0)
  await page.getByRole('button',{name:/GREEN_BALANCE/}).click()
  await expect(page.getByText(/绿色金融制度 第五条/)).toBeVisible()
  expect(state.needs).toHaveLength(0)
  await action(page,'判断能否复用').click()
  await expect(page.getByText('可直接复用')).toBeVisible()
  expect(state.needs[0]).toEqual({versionId:'v1',period:'2026-09-30',frequency:'MONTH',dimensions:['机构','绿色分类'],
    unit:'元',geography:'机构所在地'})
  await prompt.fill('2026年第3季度末，按客户所在地统计各地区的绿色贷款余额')
  await expect(page.getByText('可直接复用')).toHaveCount(0)
  await action(page,'检索候选').click()
  await page.getByRole('button',{name:/GREEN_BALANCE/}).click()
  await expect(page.getByLabel('归属口径')).toHaveValue('客户所在地')
  await expect(page.getByLabel('目标频度')).toHaveValue('QUARTER')
  await expect(page.getByLabel('补充目标维度')).toHaveValue('地区')
  await action(page,'判断能否复用').click()
  await expect(page.getByText(/缺少维度地区/)).toBeVisible()
  await action(page,'在指标库查看').click()
  await expect(page).toHaveURL(/\/scoped\/metrics$/)
  await expect(page.getByText('单元格 C06')).toBeVisible()
  await expect(page.getByLabel('统计日期')).toHaveValue('2026-09-30')
})

test('Data Agent 日期和归属冲突需手动澄清，切回问答不保留指标判断',async({page})=>{
  const state=await setup(page,true)
  await action(page,'指标复用').click()
  await page.getByLabel('指标取数需求').fill('2026年9月和10月的绿色贷款余额，按机构所在地还是客户所在地？')
  await expect(action(page,'检索候选')).toBeDisabled()
  await expect(page.getByText(/涉及多个统计日/)).toBeVisible()
  await page.getByLabel('统计日期').fill('2026-09-30')
  await action(page,'检索候选').click()
  await page.getByRole('button',{name:/GREEN_BALANCE/}).click()
  await expect(page.getByLabel('归属口径')).toHaveValue('')
  await expect(action(page,'判断能否复用')).toBeDisabled()
  expect(state.needs).toHaveLength(0)
  await action(page,'口径问答').click()
  await expect(page.locator('.agent-workspace')).toBeVisible()
  await expect(page.getByText('单元格 C06')).toHaveCount(0)
})

test('指标库关闭时不提供 Agent 指标复用',async({page})=>{
  const state=await setup(page,true,false)
  await expect(page.locator('.agent-workspace')).toBeVisible()
  await expect(action(page,'指标复用')).toHaveCount(0)
  expect(state.queries).toHaveLength(0)
})
