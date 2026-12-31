import { test, expect, type Page } from '@playwright/test'

const first = {
  departmentId:'a1', itemId:'m', versionId:'vm', version:1, topic:'信贷', reportCode:'M01', reportName:'地区月报',
  itemCode:'LOAN', formVersion:'2026', position:'C2', name:'地区贷款余额', definition:'期末余额合计',
  geography:'开户地', unit:'元', grain:'地区', aggregation:'加总', sourceTitle:'统计制度',
  sourceClause:'第八条', datasetId:'A', tableName:'test.loan', columnName:'balance', validFrom:'2026-01-01',
  status:'PUBLISHED', citation:'M01 / LOAN · v1', standardNo:'STD01', codeTableNo:'REGION',
}
const second = { ...first, itemId:'q', versionId:'vq', reportCode:'Q01', reportName:'地区季报', geography:'注册地' }
async function setup(page: Page) {
  const auth = { id:27,role:'SCOPED', scopedPilot:true, mustChangePassword:false }
  const requests: { path:string; params:URLSearchParams; body?:any }[] = []
  const issue = { id:'case1', versionId:'vq', itemId:'q', name:second.name, period:'2026-11-30', reason:'请核对本期归属口径', status:'OPEN' }
  let revoke = false
  await page.route('**/health', route => route.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**', route => {
    const req = route.request(), { pathname:path, searchParams:params } = new URL(req.url())
    const body = req.postData() ? req.postDataJSON() : undefined
    requests.push({ path, params, body })
    const ok = (data: unknown) => route.fulfill({ json:{code:'OK',data,total:Array.isArray(data)?data.length:undefined,nextOffset:null} })
    if (path.endsWith('/auth/me')) return ok(auth)
    if (path.endsWith('/permissions')) return ok({tenantId:'a', grants:[]})
    if (path.endsWith('/datasets')) return ok([])
    const directory = {departmentId:'a1',department:'统计部',bindings:1}
    if (path.endsWith('/references/standards')) return ok([{...directory,key:first.standardNo,
      name:'余额',tables:1,types:1,names:1,codeTables:1}])
    if (path.endsWith('/references/bindings')) return route.fulfill({json:{code:'OK',data:[{
      datasetId:first.datasetId,columnId:'balance',tableName:first.tableName,bizName:first.reportName,
      columnName:first.columnName,dataType:'DECIMAL',standardNo:first.standardNo,codeTableNo:first.codeTableNo,
    }],total:1,nextOffset:null,values:[]}})
    if (path.endsWith('/references/definitions')) return ok([{...directory,key:first.sourceTitle,clauses:1,reports:1}])
    if (path.endsWith('/references/clauses')) return ok([{...first,clause:first.sourceClause}])
    if (path.endsWith('/items')) return ok([first,second])
    if (revoke) return route.fulfill({status:403})
    if (path.endsWith('/items/m')) return ok(first)
    if (path.endsWith('/items/q')) return ok(second)
    if (path.endsWith('/issues')) return ok(body ? issue : [issue])
    if (path.endsWith('/comparisons')) return ok({
      left:first,right:second,comparable:false,
      dimensions:[{key:'geography',label:'地区归属',left:'开户地',right:'注册地',status:'different'},
        {key:'unit',label:'单位',left:'元',right:'元',status:'same'}],
    })
    return route.fulfill({ status:404 })
  })
  await page.goto('/scoped/assets')
  const click = (name:string) => page.getByRole('button',{name,exact:true}).click()
  await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'首页'}).click()
  await page.locator('.recent-panel').getByRole('button',{name:'全部表项'}).click()
  return {click,requests,revoke:() => {revoke=true} }
}
test('switch periods, compare, check source, report a discrepancy and follow up', async ({ page }) => {
  const {click,requests} = await setup(page)
  await page.getByLabel('统计日期').fill('2026-09-30')
  await page.getByPlaceholder('表项、报表、制度或字段').fill('贷款')
  await click('查询表项')
  await click('查看 M01 · LOAN')
  await expect(page.getByText('第八条')).toBeVisible()
  await click('设为比较基准')
  await page.getByLabel('统计日期').fill('2026-11-30')
  await click('查询表项')
  await click('查看 Q01 · LOAN')
  await click('比较口径')
  await expect(page.getByText('不可直接比较')).toBeVisible()
  expect(requests.find(r => r.path.endsWith('/comparisons'))?.body).toEqual({
    leftId:'m',rightId:'q',period:'2026-09-30',rightPeriod:'2026-11-30',
  })
  await page.getByLabel('只看差异和未确认项').check()
  await expect(page.getByRole('region',{name:'口径比较结果'}).getByText('单位')).toHaveCount(0)
  await click('提交纠错')
  await page.getByLabel('纠错说明').fill('请核对本期归属口径')
  await click('提交工单')
  await expect(page.getByText(/已登记纠错工单/)).toBeVisible()
  expect(requests.find(r => r.path.endsWith('/issues'))?.body).toEqual({versionId:'vq',reason:'请核对本期归属口径',period:'2026-11-30'})
  await click('首页')
  await expect(page.getByText('请核对本期归属口径')).toBeVisible()
  await click('复核当期口径')
  await expect(page.getByText('统计日 2026-11-30')).toBeVisible()
  const beforeImpact = requests.length
  await click('查看影响')
  await expect(page.getByText('引用此表的已发布表项')).toBeVisible()
  await expect.poll(() => requests.slice(beforeImpact).find(r => r.path.endsWith('/items'))?.params.get('datasetId')).toBe('A')
})
test('historical results are read-only and revocation clears details before copying', async ({page}) => {
  const {click,requests,revoke} = await setup(page)
  await expect(page.getByRole('button',{name:'数据标准'})).toHaveCount(0)
  await click('统计制度')
  await page.getByLabel('按当时已知的资料回看').check()
  await page.getByLabel('记录截止时间').fill('2026-01-01T09:00')
  await click('检索')
  await expect(page.locator('.references .caption')).toContainText('历史回看')
  await page.getByRole('button',{name:/查看表项/}).click()
  await expect(page.getByText(/历史依据仅供复核/)).toBeVisible()
  expect(requests.find(r => r.path.endsWith('/items/m'))?.params.get('asOf')).toBe(new Date('2026-01-01T09:00').toISOString())
  await expect(page.getByRole('button',{name:'提交纠错'})).toHaveCount(0)
  await click('追溯统计制度')
  await expect(page.getByLabel('查找制度')).toHaveValue(first.sourceTitle)
  await expect(page.getByRole('region',{name:'制度引用关系'})).toContainText(first.sourceClause)
  const lookup=requests.filter(r=>r.path.endsWith('/references/clauses')).at(-1)?.params
  expect(lookup?.get('departmentId')).toBe(first.departmentId)
  expect(lookup?.get('asOf')).toBe(new Date('2026-01-01T09:00').toISOString())
  await page.getByRole('button',{name:'查看报送专题 信贷'}).click()
  await expect(page.getByPlaceholder('全部专题')).toHaveValue('信贷')
  await expect(page.getByLabel('记录截止时间')).toHaveValue('2026-01-01T09:00')
  await click('重置')
  await click('查看 Q01 · LOAN')
  await expect(page.getByText('期末余额合计')).toBeVisible()
  revoke()
  await click('核验并复制引用')
  await expect(page.getByText(/当前授权或表项状态已变化/)).toBeVisible()
  await expect(page.getByText('期末余额合计')).toHaveCount(0)
  await expect(page.locator('.preview').getByText('统计制度')).toHaveCount(0)
  await expect(page.getByText('第八条')).toHaveCount(0)
})

test('F03/F07 | disputed items remain readable without offering approval or implicit guidance', async ({page}) => {
  const disputed = {...first,underReview:true,citation:null}
  const pick = {...second,underReview:false}
  const click = (name:string) => page.getByRole('button',{name,exact:true}).click()
  const button = (name:string) => page.getByRole('button',{name,exact:true})
  await page.route('**/health', route => route.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**', route => {
    const req = route.request(), path = new URL(req.url()).pathname
    const ok = (data: unknown) => route.fulfill({json:{code:'OK',data,total:Array.isArray(data)?data.length:undefined,nextOffset:null}})
    if(path.endsWith('/auth/me'))return ok({role:'SCOPED',scopedPilot:true,mustChangePassword:false})
    if(path.endsWith('/permissions'))return ok({tenantId:'a',grants:[]})
    if(path.endsWith('/guidance/status'))return ok({available:true,work:false})
    if(path.endsWith('/items'))return ok([disputed,pick])
    if(path.endsWith('/items/m'))return ok(disputed)
    if(path.endsWith('/items/q'))return ok(pick)
    if(path.endsWith('/comparisons'))return ok({left:disputed,right:pick,comparable:false,dimensions:[]})
    if(path.endsWith('/guidance') && req.method()==='POST')return ok({
      id:'clarify',revision:1,label:'核对来源',period:'2026-09-30',rightPeriod:'2026-09-30',
      state:'clarify',summary:'确认报送依据',choices:[disputed,pick],evidence:[],dimensions:[],notes:[],related:[],
    })
    return ok([])
  })
  await page.goto('/scoped/reports')
  await page.getByLabel('统计日期').fill('2026-09-30')
  await click('查询表项')
  await click('查看 M01 · LOAN')
  await expect(page.getByText('第八条')).toBeVisible()
  await expect(button('提交纠错')).toBeEnabled()
  for(const name of ['智能指引','核验并复制引用','交给 Data Agent'])await expect(button(name)).toBeDisabled()
  await click('设为比较基准')
  await click('查看 Q01 · LOAN')
  await expect(button('核验并复制引用')).toBeEnabled()
  await click('比较口径')
  await expect(page.getByText(/核定中的口径暂不能引用/)).toBeVisible()
  await expect(page.getByText('不可直接比较')).toBeVisible()

  await page.goto('/scoped/agent')
  await page.getByLabel('统计日期').fill('2026-09-30')
  await page.getByLabel('问题或表项名称').fill('地区贷款余额')
  await click('核对依据')
  await expect(page.getByRole('button',{name:/M01 .*核定中，暂停引用/})).toBeDisabled()
  await expect(page.getByRole('button',{name:/Q01 .*地区季报/})).toBeEnabled()
})
