import {test, expect,type Page} from '@playwright/test'

const report = {
  departmentId:'a1', reportCode:'G01', reportName:'绿色金融月报', topic:'绿色金融', formVersion:'2025.1',
  version:1, itemId:'loan', versionId:'v1', itemCode:'LOAN', position:'C06', name:'绿色贷款余额',
  grain:'机构×绿色分类×月末', unit:'元', geography:'机构所在地', definition:'月末在账绿色贷款本金',
  datasetId:'A', tableName:'ads.green', columnName:'balance', validFrom:'2025-01-01',
  sourceTitle:'合成演练手册', sourceClause:'第一条', status:'PUBLISHED',
}
async function setup(page:Page) {
  const extra = [
    {position:'AA6'}, {position:'Z6'}, {position:'C10'}, {position:'C3'},
    {position:'C6',departmentId:'a2'}, {position:'C6',formVersion:'2025.2'},
    {position:'附表 二（合计）',reportCode:'M02',reportName:'存款月报'},
  ]
  const rows = [report,...Array.from({length:30},(_,i)=>({
    ...report,...(extra[i] || {position:'B'+(i+1)}),
    name:'合成表项'+i,itemId:'demo'+i,versionId:'v'+(i+2),itemCode:'REF'+i,
  }))]
  await page.route('**/health',r=>r.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**',r=>{
    const {pathname:p,searchParams:params}=new URL(r.request().url())
    const ok=(data:unknown,extra={})=>r.fulfill({json:{code:'OK',data,...extra}})
    if(p.endsWith('/auth/me'))return ok({id:27,role:'SCOPED',scopedPilot:true})
    if(p.endsWith('/permissions'))return ok({tenantId:'a',grants:[]})
    if(p.endsWith('/guidance/status'))return ok({available:false,work:false})
    if(p.endsWith('/reports/items')){
      const offset=Number(params.get('offset')||0)
      return ok(rows.slice(offset,offset+30),{total:rows.length,nextOffset:offset?null:30})
    }
    if(p.endsWith('/reports/items/loan'))return ok(report)
    return ok([],{total:0,nextOffset:null})
  })
  await page.goto('/scoped/reports')
}

test('按授权部门、报表和表样分组，按真实坐标查来源、预览与翻页',async({page})=>{
  await setup(page)
  const sheets=page.locator('.fixed-forms .sheet')
  await expect(sheets).toHaveCount(4)
  await expect(page.locator('.fixed-forms .scope')).toContainText('同一报表可能跨页')
  await expect(sheets.first().locator('thead th')).toHaveText(['行 / 列','B','C','Z','AA'])
  await expect(sheets.first().locator('tbody th').first()).toHaveText('3')
  await expect(sheets.last()).toContainText('附表 二（合计）')
  const loan=page.getByRole('button',{name:'查看 G01 · LOAN',exact:true})
  await expect(loan).toContainText('ads.green.balance')
  await expect(loan).toContainText('C06')
  await loan.click()
  await expect(page.getByRole('complementary',{name:'表项详情'})).toContainText('月末在账绿色贷款本金')
  await page.getByRole('button',{name:'返回表项列表'}).click()
  await expect(loan).toBeFocused()
  await page.getByLabel('本页报表').selectOption({index:4})
  await expect(sheets).toHaveCount(1)
  await expect(sheets).toContainText('附表 二（合计）')
  await page.getByRole('button',{name:'下一页'}).click()
  await expect(page.locator('.fixed-forms .scope')).toContainText('第 31–31 项')
  await expect(sheets).toContainText('合成表项29')
  await page.getByRole('button',{name:'上一页'}).click()
  await expect(sheets).toHaveCount(4)
  await page.getByRole('button',{name:'表项列表',exact:true}).click()
  await expect(sheets).toHaveCount(0)
  await expect(page.locator('.results .table-wrap tbody tr')).toHaveCount(30)
  await loan.click()
  await expect(page.getByText('月末在账绿色贷款本金')).toBeVisible()
})

test('点击固定位置前刚换版时清理旧表样，防止错用新坐标',async({page})=>{
  await setup(page)
  await page.route('**/reports/items/loan?*',route=>route.fulfill({
    json:{code:'OK',data:{...report,versionId:'v2',version:2,position:'D06'}},
  }))
  await page.getByRole('button',{name:'查看 G01 · LOAN',exact:true}).click()
  await expect(page.getByText('所选表项已换版，请重新查询并核对表样位置。')).toBeVisible()
  await expect(page.locator('.preview')).toHaveCount(0)
  await expect(page.locator('.fixed-forms')).toHaveCount(0)
})

test('整张表样按部门和版本跨页，保留统计时间，返回原筛选页',async({page})=>{
  await setup(page)
  const calls:URLSearchParams[]=[]
  let revoked=false
  await page.route('**/reports/forms?*',route=>{
    const params=new URL(route.request().url()).searchParams
    calls.push(params)
    if(revoked)return route.fulfill({status:404})
    const offset=Number(params.get('offset'))
    const data=Array.from({length:Math.min(50,101-offset)},(_,i)=>({
      ...report,position:'A'+String.fromCharCode(65+i%26)+(i+1),itemId:'id'+(i+offset),
      itemCode:'CODE'+(i+offset),versionId:'v'+(i+offset),
    }))
    return route.fulfill({json:{code:'OK',data,total:101,nextOffset:offset<100?offset+50:null}})
  })
  await page.getByLabel('统计日期').fill('2025-09-30')
  await page.getByLabel('查找表项').fill('绿色')
  await page.getByLabel('按当时已知的资料回看').check()
  await page.getByLabel('记录截止时间').fill('2025-10-01T12:00')
  await page.getByRole('button',{name:'查询表项'}).click()
  const click=(name:string)=>page.getByRole('button',{name,exact:true}).first().click()
  await click('下一页')
  await expect(page.locator('.scope')).toContainText('第 31–31 项')
  await click('查看整张表样')
  await expect(page.locator('.scope')).toContainText('第 1–50 项')
  expect(Object.fromEntries(calls[0])).toMatchObject({
    departmentId:'a1',reportCode:'G01',formVersion:'2025.1',period:'2025-09-30',limit:'50',
  })
  expect(calls[0].get('asOf')).toBeTruthy()
  expect(calls[0].has('q')).toBe(false)
  await expect(page.locator('.sheet td')).toHaveCount(50)
  await click('下一页')
  await expect(page.locator('.scope')).toContainText('第 51–100 项')
  await click('下一页')
  await expect(page.locator('.scope')).toContainText('第 101–101 项')
  expect(calls.map(x=>x.get('offset'))).toEqual(['0','50','100'])
  await click('返回原筛选结果')
  await expect(page.getByLabel('查找表项')).toHaveValue('绿色')
  await expect(page.locator('.scope')).toContainText('第 31–31 项')
  revoked=true
  await click('查看整张表样')
  await expect(page.getByText(/当前授权或表项状态已变化/)).toBeVisible()
  await expect(page.locator('.fixed-forms')).toHaveCount(0)
})
