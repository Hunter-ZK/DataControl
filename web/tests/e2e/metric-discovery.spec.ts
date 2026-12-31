import { expect, test, type Page } from '@playwright/test'
import type { Metric, MetricResult, MetricVersion, ReuseRequest } from '../../src/api/metricLibrary'

const source:MetricResult = {
  datasetId:'ads', columnId:'loan', tableName:'ADS_LOAN_REPORT', columnName:'loan_balance', bizName:'贷款报送底表',
  formCode:'L01', formVersion:'2026.1', itemCode:'TOTAL', position:'B01', frequency:'MONTH', dimensions:['机构'],
  additiveDimensions:['机构'], conditions:'每月最后一日按机构取数',
}
const loan:Metric = {
  id:'loan', code:'LOAN_BALANCE', name:'各项贷款余额', version:2, versionId:'v2',
  systemCode:'credit', systemName:'信贷业务', topic:'信贷结构', departmentName:'信贷管理部', kind:'BASE',
  definition:'全行月末贷款本金余额', filters:'剔除核销项', unit:'元', geography:'机构所在地',
  timeBehavior:'SNAPSHOT', formula:'', aggregation:'按机构汇总，不得跨期相加', nullPolicy:'缺失须复核',
  validFrom:'2026-08-01', validTo:null, sourceTitle:'指标编制手册', sourceClause:'第三节', blockedReasons:[],
  dependencies:[], inputs:[], dependents:[], references:[], underReview:false,
  results:[source,{...source,formCode:'GL01',position:'D03',dimensions:[],additiveDimensions:[],conditions:'全行合计'}],
}
const active:MetricVersion = {
  name:loan.name, topic:loan.topic, systemName:'信贷业务', systemCode:'credit', definition:loan.definition, unit:loan.unit,
  version:2, versionId:'v2', effectiveFrom:loan.validFrom, effectiveTo:null, grain:'月 × 机构、月 × 合计',
}
const prior = {...active, version:1, versionId:'v1', effectiveFrom:'2026-01-01', effectiveTo:loan.validFrom,
  definition:'月末贷款本金与利息之和', grain:'月 × 合计'}
const action=(page:Page,name:string)=>page.getByRole('button',{name,exact:true})
const open=(page:Page)=>action(page,'查看指标 各项贷款余额 LOAN_BALANCE')

async function setup(page:Page,home=false) {
  const state={visits:[] as unknown[], queries:[] as URLSearchParams[], discovery:[] as URLSearchParams[],
    assessments:[] as ReuseRequest[], denied:false, historyDenied:false, replaced:false, offline:false}
  await page.route('**/health',r=>r.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**',r=>{
    const {pathname:path,searchParams:p}=new URL(r.request().url())
    const ok=(data:unknown,extra={})=>r.fulfill({json:{code:'OK',data,...extra}})
    if(path.endsWith('/auth/me'))return ok({id:27,role:'SCOPED',scopedPilot:true,metricsEnabled:true})
    if(path.endsWith('/guidance/status'))return ok({available:false,work:false})
    if(path.endsWith('/permissions'))return ok({tenantId:'a',grants:[]})
    if(path.endsWith('/catalogs'))return ok([{code:'credit',name:'信贷业务',total:1}],{datasets:1,fields:4,layers:[]})
    if(path.endsWith('/metrics')){
      state.queries.push(p)
      const rows = p.get('hasResult')==='no' ? [] :
        [{...loan,matchReasons:p.get('q')?['定义与口径','结果定位']:[]}]
      return ok(rows,{topics:['信贷结构'],total:rows.length,nextOffset:null})
    }
    if(path.endsWith('/metrics/discovery')){
      state.discovery.push(p)
      if(state.denied)return r.fulfill({status:403})
      if(state.offline)return r.fulfill({status:503})
      const days=Number(p.get('days'))
      const summary={...loan,views:days===7?7:31,visitors:4,lastViewedAt:null}
      return ok({total:1,withResults:1,days,systems:[{code:'credit',name:'信贷业务',count:1,topics:[{name:'信贷结构',count:1}]}],
        rankings:[summary],recent:state.visits.length?[{...summary,lastViewedAt:'2026-10-10T10:10:00Z'}]:[]})
    }
    if(path.endsWith('/metrics/loan'))return ok(loan)
    if(path.endsWith('/metrics/loan/views')){
      state.visits.push(r.request().postDataJSON())
      return state.replaced ? r.fulfill({status:409}) : ok({})
    }
    if(path.endsWith('/metrics/loan/history'))return state.historyDenied ? r.fulfill({status:403}) : ok([active,prior])
    if(path.endsWith('/metrics/loan/assess')){
      state.assessments.push(r.request().postDataJSON())
      return ok(loan.results.map(row=>({...row,decision:'DIRECT',reasons:['口径一致']})))
    }
    return ok([])
  })
  await page.goto(home?'/scoped':'/scoped/metrics')
  if(home)await expect(page.getByRole('region',{name:'常用指标'})).toBeVisible()
  else await expect(open(page)).toBeVisible()
  return state
}

test('首页指标库快捷入口沿用首页统计日，目录名称作为搜索建议展示',async({page})=>{
  await page.clock.setFixedTime(new Date('2026-10-15T12:00:00Z'))
  const state=await setup(page,true)
  const period=state.discovery[0].get('period')!
  await expect(page.locator('.hero-links .hot')).toContainText('常用检索')
  await expect(page.locator('.hero-links .hot')).toContainText('信贷业务')
  await page.getByRole('region',{name:'核心功能'}).getByRole('button',{name:/指标库/}).click()
  await expect(open(page)).toBeVisible()
  await expect(page.getByLabel('统计日期')).toHaveValue(period)
  expect(state.queries.at(-1)?.get('period')).toBe(period)
})

test('体系与主题分层筛选，跨字段搜索及粒度筛选在返回详情后恢复',async({page})=>{
  const state=await setup(page)
  await action(page,'收起信贷业务').click()
  await expect(action(page,'信贷结构')).toHaveCount(0)
  await action(page,'展开信贷业务').click()
  await action(page,'信贷结构').click()
  await action(page,'基础指标').click()
  await page.getByLabel('时间属性').selectOption('SNAPSHOT')
  await page.getByLabel('结果频度').selectOption('MONTH')
  await page.getByLabel('结果绑定').selectOption('yes')
  await page.getByLabel('统计日期').fill('2026-09-30')
  await page.getByLabel('搜索指标').fill('贷款 本金 GL01')
  await action(page,'查询指标').click()
  await expect(page.getByText('匹配依据 · 定义与口径、结果定位')).toBeVisible()
  await expect(open(page)).toContainText('GL01 · D03')
  expect(Object.fromEntries(state.queries.at(-1)!)).toMatchObject({q:'贷款 本金 GL01',period:'2026-09-30',kind:'BASE',
    systemCode:'credit',topic:'信贷结构',timeBehavior:'SNAPSHOT',frequency:'MONTH',hasResult:'yes'})
  expect(state.visits).toHaveLength(0)
  await open(page).click()
  await expect(page.getByText('信贷管理部')).toBeVisible()
  await expect.poll(()=>state.visits).toEqual([{period:'2026-09-30',versionId:'v2'}])
  await action(page,'采用 GL01 D03 的粒度').click()
  await action(page,'判断能否复用').click()
  await expect.poll(()=>state.assessments[0]?.dimensions).toEqual([])
  await action(page,'版本比较').click()
  await expect(page.getByText(prior.definition)).toBeVisible()
  await expect(page.getByText('有变更').first()).toBeVisible()
  await action(page,'返回指标库').click()
  await expect(open(page)).toBeFocused()
  await expect(page.getByLabel('搜索指标')).toHaveValue('贷款 本金 GL01')
  await expect(page.getByLabel('结果频度')).toHaveValue('MONTH')
  await page.getByLabel('结果绑定').selectOption('no')
  await expect(page.getByLabel('结果频度')).toHaveValue('')
  await expect(page.getByText(/没有匹配的已发布指标/)).toBeVisible()
  await action(page,'清除筛选').click()
  await expect(open(page)).toBeVisible()
  expect(Object.fromEntries(state.queries.at(-1)!)).toEqual({period:'2026-09-30',limit:'20',offset:'0',days:'7'})
  await page.getByLabel('搜索指标').fill('一 二 三 四 五 六 七 八 九')
  await expect(action(page,'查询指标')).toBeDisabled()
})

test('按业务体系查看真实访问窗口，打开指标后保留榜单与我的最近访问',async({page})=>{
  const state=await setup(page)
  await action(page,'最近访问').click()
  await expect(page.getByText(/尚未访问/)).toBeVisible()
  await action(page,'访问排名').click()
  await action(page,'业务体系 信贷业务').click()
  await expect(page.getByText('7 次',{exact:true})).toBeVisible()
  await action(page,'近 30 天').click()
  await expect(page.getByText('31 次',{exact:true})).toBeVisible()
  expect(Object.fromEntries(state.discovery.at(-1)!)).toMatchObject({days:'30',systemCode:'credit'})
  await open(page).click()
  await expect.poll(()=>state.visits.length).toBe(1)
  await action(page,'返回指标库').click()
  await expect(open(page)).toBeFocused()
  await expect(action(page,'近 30 天')).toHaveAttribute('aria-pressed','true')
  await action(page,'最近访问').click()
  await expect(page.locator('.activity-list time')).toHaveAttribute('datetime','2026-10-10T10:10:00Z')
  state.denied=true
  await action(page,'近 7 天').click()
  await expect(page.getByRole('alert')).toContainText('访问权限已变化')
  await expect(open(page)).toHaveCount(0)
  await expect(page.getByText('信贷业务',{exact:true})).toHaveCount(0)
})

test('记录访问时发现版本冲突，或查看历史时授权已撤回，清除整页指标信息',async({page})=>{
  const state=await setup(page)
  state.replaced=true
  await open(page).click()
  await expect(page.getByRole('alert')).toContainText('访问权限已变化')
  await expect(page.getByText('单元格 B01')).toHaveCount(0)
  state.replaced=false
  state.historyDenied=true
  await action(page,'重新加载').click()
  await action(page,'版本比较').click()
  await expect(page.getByRole('alert')).toContainText('访问权限已变化')
  await expect(page.getByText(loan.definition)).toHaveCount(0)
})

test('窄屏下目录、排行、结果对照和版本比较不越界，榜单故障不阻塞检索',async({page})=>{
  await page.setViewportSize({width:390,height:844})
  const state=await setup(page)
  const fits=()=>expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await fits()
  state.offline=true
  await action(page,'查询指标').click()
  await expect(page.getByText(/业务体系和访问记录暂时不可用/)).toBeVisible()
  await expect(open(page)).toBeVisible()
  state.offline=false
  await action(page,'访问排名').click()
  await expect(page.getByText('7 次',{exact:true})).toBeVisible()
  await fits()
  await open(page).click()
  await expect(action(page,'采用 GL01 D03 的粒度')).toBeVisible()
  await fits()
  await action(page,'版本比较').click()
  await expect(page.getByText(prior.definition)).toBeVisible()
  await fits()
})
