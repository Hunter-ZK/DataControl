import {expect,test,type Page} from '@playwright/test'

async function fixture(page:Page) {
  const calls:string[]=[]
  let withdrawn=false
  const field={assetId:'f-balance',ordinalNo:1,columnName:'balance',cnName:'期末余额',dataType:'DECIMAL(18,2)',description:'合成测试'}
  const asset={assetId:'D150',tableName:'dws.loan',bizName:'月末贷款',status:'ONLINE',layerCode:'DWS',matchedFields:[field]}
  await page.route('**/health',r=>r.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**',r=>{
    const {pathname:p,searchParams:params}=new URL(r.request().url())
    const ok=(data:unknown,extra={})=>r.fulfill({json:{code:'OK',data,...extra}})
    if(p.endsWith('/auth/me'))return ok({id:27,role:'SCOPED',scopedPilot:true})
    if(p.endsWith('/guidance/status'))return ok({available:false,work:false})
    if(p.endsWith('/catalogs'))return ok([],{layers:[],fields:1,datasets:1})
    if(p.endsWith('/datasets')) {
      calls.push(params.get('q')+'/'+params.get('offset'))
      const second=params.get('offset')==='50'
      return ok(second?[asset]:[{...asset,assetId:'D1',bizName:'月初贷款'}],{total:51,nextOffset:second?null:50})
    }
    if(p.endsWith('/datasets/D150'))return withdrawn?r.fulfill({status:404}):ok({...asset,columns:[field]})
    if(p.endsWith('/favorites'))return ok([asset])
    if(p.endsWith('/permissions'))return ok({tenantId:'a',grants:[]})
    if(p.endsWith('/lineage')||p.endsWith('/rules')){
      const from=Number(params.get('offset')||0)
      const count=from>0?1:p.endsWith('/lineage')?100:50
      return ok(Array.from({length:count},(_,i)=>p.endsWith('/lineage')?
        {source:'D150',sourceName:'主表',sourceTable:'dws.loan',target:'next'+(i+from),targetName:'下游'+(i+from),targetTable:'dws.next'+(i+from),evidence:'CONFIRMED'}:
        {code:'r'+(i+from),name:'抽样规则'+(i+from),version:1,content:'测试规则'}),{nextOffset:from?null:count})
    }
    return ok([])
  })
  return {calls,withdraw:()=>{withdrawn=true}}
}

test('翻页后打开字段，返回保留查询、页码和焦点',async({page})=>{
  const {calls}=await fixture(page)
  await page.goto('/scoped/assets')
  const query=page.getByPlaceholder('检索表名、字段名或中文名称')
  await query.fill('期末余额')
  await query.press('Enter')
  await page.getByRole('button',{name:'下一页'}).click()
  await page.getByRole('button',{name:'查看字段 balance',exact:true}).click()
  await expect(page.locator('.field-profile')).toContainText('DECIMAL')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('tab',{name:'字段信息'})).toHaveAttribute('aria-selected','true')
  await page.goBack()
  await expect(query).toHaveValue('期末余额')
  await expect(page.getByRole('button',{name:'月末贷款',exact:true})).toBeVisible()
  await expect(page.getByRole('button',{name:'月末贷款',exact:true})).toBeFocused()
  expect(calls.at(-1)).toBe('期末余额/50')
  await page.goForward()
  await expect(page.locator('.detail-head h1')).toHaveText('月末贷款')
  await expect(page.locator('.field-profile')).toHaveCount(0)
})

test('命令面板跟随字段抽屉，关闭后恢复当前表，撤权后不能继续生成',async({page})=>{
  const {withdraw}=await fixture(page)
  await page.goto('/scoped/profile')
  await page.locator('.saved').getByRole('button',{name:'月末贷款 · dws.loan',exact:true}).click()
  await page.getByRole('tab',{name:'字段信息'}).click()
  await page.getByRole('button',{name:'balance',exact:true}).click()
  await expect(page.locator('.field-profile')).toBeVisible()
  const actions=page.locator('.command-asset-actions')
  await page.keyboard.press('Control+k')
  await expect(actions).toContainText('复制字段名')
  await expect(actions).not.toContainText('复制表名')
  await actions.getByText('查看所属数据集').click()
  await expect(page.locator('.field-profile')).toBeHidden()
  await expect(actions).toBeHidden()
  await page.keyboard.press('Control+k')
  await expect(actions).toContainText('复制表名')
  await expect(actions).not.toContainText('问这张表')
  await actions.getByText('按字段生成 SQL').click()
  await expect(page.locator('.sql-list pre')).toContainText('balance')
  await page.getByRole('tab',{name:'基本信息'}).click()
  await page.keyboard.press('Control+k')
  withdraw()
  await actions.getByText('按字段生成 SQL').click()
  await expect(page.locator('.detail-head')).toHaveCount(0)
  await expect(page.locator('.sql-list pre')).toHaveCount(0)
})

test('详情刷新保留当前页签，撤权后刷新不能重现旧表',async({page})=>{
  const {withdraw}=await fixture(page)
  await page.goto('/scoped/profile')
  await page.locator('.saved').getByRole('button',{name:'月末贷款 · dws.loan',exact:true}).click()
  await page.getByRole('tab',{name:'调度与运行'}).click()
  await page.reload()
  await expect(page.locator('.detail-head h1')).toHaveText('月末贷款')
  await expect(page.getByRole('tab',{name:'调度与运行'})).toHaveAttribute('aria-selected','true')
  expect(page.url()).not.toContain('dws.loan')
  withdraw()
  await page.reload()
  await expect(page.getByText(/访问权限或资产状态已变化/)).toBeVisible()
  await expect(page.locator('.detail-head')).toHaveCount(0)
})

test('可读完直接血缘和已发布规则的后续页，从收藏回到个人中心',async({page})=>{
  await fixture(page)
  await page.goto('/scoped/profile')
  await page.locator('.saved').getByRole('button',{name:'月末贷款 · dws.loan',exact:true}).click()
  await expect(page.locator('.detail-head h1')).toHaveText('月末贷款')
  await page.getByRole('button',{name:'加载更多规则'}).click()
  await expect(page.getByText('抽样规则50 · v1')).toBeVisible()
  await page.getByRole('tab',{name:'关系与血缘'}).click()
  await page.locator('.relation button').filter({hasText:/加载更多/}).first().click()
  await expect(page.locator('.relation')).toContainText('101')
  await page.getByRole('button',{name:'返回个人中心'}).click()
  await expect(page.locator('.saved')).toContainText('月末贷款')
})
