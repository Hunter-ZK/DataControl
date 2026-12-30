import { expect, test, type Page } from '@playwright/test'

async function directory(page: Page) {
  const seen: URL[] = []
  let withdrawn = false
  const reference = { departmentId:'a1', department:'统计部', bindings:1 }
  const field = {
    assetId:'C', ordinalNo:1, columnName:'currency', cnName:'币种', dataType:'STRING',
    standardNo:'S-CURRENCY', codeTableNo:'C01', description:'报送使用的货币',
  }
  const table = { assetId:'A', tableName:'ads.loan', bizName:'信贷月报', layerCode:'ADS', status:'ONLINE' }
  const item = {
    ...reference, itemId:'m', versionId:'v1', version:1, datasetId:'A', columnId:'C',
    topic:'信贷统计', position:'C03', reportCode:'M01', itemCode:'LOAN', reportName:'信贷月报', clause:'第七条 按币种汇总。',
    name:'贷款余额', validFrom:'2025-01-01', validTo:null, underReview:true, formVersion:'2025',
  }
  const policy = '信贷统计办法'
  await page.route('**/health',route=>route.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**',route=>{
    const url = new URL(route.request().url())
    seen.push(url)
    const {pathname:p,searchParams:params}=url
    const ok=(data:unknown,extra={})=>route.fulfill({json:{code:'OK',data,...extra}})
    const one=(data:unknown,extra={})=>ok([data],{total:1,nextOffset:null,...extra})
    if(p.endsWith('/auth/me'))return ok({id:27,role:'SCOPED',scopedPilot:true})
    if(p.endsWith('/guidance/status'))return ok({available:false,work:false})
    if(p.endsWith('/permissions'))return ok({tenantId:'a',grants:[]})
    if(p.endsWith('/catalogs'))return ok([],{layers:[],fields:1,datasets:1})
    if(p.endsWith('/datasets/A'))return ok({...table,columns:[field]})
    if(p.endsWith('/references/standards')||p.endsWith('/references/codes')){
      const key = p.endsWith('/standards') ? field.standardNo : field.codeTableNo
      return one({...reference, key, name:'币种', types:1, codeTables:1, tables:1, names:1, units:0})
    }
    if(p.endsWith('/references/bindings')){
      if(withdrawn)return route.fulfill({status:404})
      const codes=params.get('kind')==='codes'
      const values=codes?[{value:'CNY',name:'人民币'},{value:'USD',name:'美元'}]:[]
      return one({...field,...table,columnId:'C',datasetId:'A'},{values})
    }
    if(p.endsWith('/references/definitions'))return one({...reference,key:policy,clauses:1,reports:1})
    if(p.endsWith('/references/clauses'))return one(item)
    const detail={...item,sourceTitle:policy,sourceClause:item.clause,columnName:'currency',tableName:'ads.loan'}
    if(p.endsWith('/reports/items/m'))return ok(detail)
    if(p.endsWith('/reports/items'))return one(detail)
    return ok([],{total:0,nextOffset:null})
  })
  return { seen, withdraw:()=>{withdrawn=true} }
}

test('标准与码表反查到字段详情，返回后保留条件，撤权后不保留旧值',async({page})=>{
  const { seen, withdraw } = await directory(page)
  await page.goto('/scoped/standards')
  await expect(page.locator('.references .detail h2')).toHaveText('S-CURRENCY')
  await page.getByLabel('字段特征').selectOption('coded')
  await expect.poll(()=>seen.some(u=>u.pathname.endsWith('/standards') && u.searchParams.get('feature')==='coded')).toBeTruthy()
  await page.getByRole('button',{name:'码表 C01'}).click()
  await expect(page.getByRole('heading',{name:'码值与含义'})).toBeVisible()
  await expect(page.locator('.value-list')).toContainText('美元')
  await page.getByLabel('筛选码值').fill('cny')
  await expect(page.locator('.value-list')).toContainText('人民币')
  await expect(page.locator('.value-list')).not.toContainText('美元')
  await page.getByText('批量核对编码或含义',{exact:true}).click()
  await page.getByLabel('待核对的编码或含义').fill('USD,人民币,cny')
  const checks=page.locator('.bulk li')
  await expect(checks).toHaveCount(3)
  await expect(checks.nth(0)).toContainText('USD · 美元')
  await expect(checks.nth(1)).toContainText('CNY · 人民币')
  await expect(checks.nth(2)).toContainText('本码表未匹配')
  await page.getByLabel('筛选绑定字段').fill('ads.loan')
  await page.getByLabel('筛选绑定字段').press('Enter')
  await expect.poll(()=>seen.some(u=>u.pathname.endsWith('/bindings') && u.searchParams.get('q')==='ads.loan'
    && u.searchParams.get('key')==='C01' && u.searchParams.get('departmentId')==='a1')).toBeTruthy()
  expect(seen.some(u=>u.pathname.includes('/reports/items'))).toBe(false)
  await page.locator('.field-list .field').click()
  await expect(page.locator('.field-profile')).toContainText('currency')
  await page.goBack()
  await expect(page.getByLabel('筛选码值')).toHaveValue('cny')
  await expect(page.getByLabel('筛选绑定字段')).toHaveValue('ads.loan')
  withdraw()
  await page.locator('.entries button').first().click()
  await expect(page.locator('.references [role="alert"]')).toContainText('权限')
  await expect(page.locator('.references')).not.toContainText('人民币')
})

test('制度按统计日和截止时间查条款，进入引用表项沿用已提交条件',async({page})=>{
  const { seen } = await directory(page)
  await page.goto('/scoped/definitions')
  await expect(page.locator('.clause')).toContainText('第七条')
  await page.getByLabel('查找制度').fill('第七条')
  await page.getByLabel('统计日期').fill('2025-09-30')
  await page.getByLabel('按当时已知的资料回看').check()
  await page.getByLabel('记录截止时间').fill('2025-10-01T12:00')
  await page.locator('.filter button[type=submit]').click()
  await expect(page.locator('.caption')).toContainText('2025-09-30')
  await expect(page.locator('.clause-items')).toContainText('正在核定')
  const cutoff = seen.find(u=>u.pathname.endsWith('/references/clauses') && u.searchParams.has('asOf'))
  expect(cutoff?.searchParams.get('key')).toBe('信贷统计办法')
  await page.getByRole('button',{name:'按专题查条款'}).click()
  await expect(page.getByRole('heading',{name:/报送专题 · 信贷统计/})).toBeVisible()
  await expect(page.locator('.clause-items')).toContainText('第七条')
  const byTopic=seen.find(u=>u.pathname.endsWith('/references/clauses') && u.searchParams.get('groupBy')==='topic')
  expect(byTopic?.searchParams.get('period')).toBe('2025-09-30')
  expect(byTopic?.searchParams.get('asOf')).toBe(cutoff?.searchParams.get('asOf'))
  await page.getByLabel('统计日期').fill('2025-12-01')
  const detail=page.waitForRequest(req=>new URL(req.url()).pathname.endsWith('/reports/items/m'))
  await page.getByRole('button',{name:/查看表项/}).click()
  const params = new URL((await detail).url()).searchParams
  expect(params.get('period')).toBe('2025-09-30')
  expect(params.get('asOf')).toBe(cutoff?.searchParams.get('asOf'))
  await page.goBack()
  await expect(page.getByRole('button',{name:'按专题查条款'})).toHaveAttribute('aria-pressed','true')
  await expect(page.getByLabel('查找制度')).toHaveValue('第七条')
  await expect(page.getByLabel('统计日期')).toHaveValue('2025-09-30')
  await expect(page.locator('.clause')).toContainText('第七条')
})
