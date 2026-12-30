import { expect, type Page, test } from '@playwright/test'

function column(assetId:string, columnName:string, ordinalNo:number, cnName:string, isPrimaryKey:boolean|null=false){
  return {assetId,columnName,ordinalNo,cnName,isPrimaryKey,dataType:columnName.includes('amount')?'DECIMAL(18,2)':'VARCHAR'}
}
const here={assetId:'loans',tableName:'ads.loan',bizName:'贷款日余额',layerCode:'ADS',status:'ONLINE',columns:[
  column('balance','amount',1,'期末余额'),column('org','org_id',3,'机构编号',true),
  column('day','stat_date',2,'统计日期',true),column('desc','remark',4,'备注'),
]}
const source={assetId:'daily',tableName:'dws.daily',bizName:'贷款余额明细',layerCode:'DWS',status:'ONLINE',columns:[
  column('raw','raw_amount',1,'余额'),column('branch','branch',2,'机构编码',true),
  column('date','dt',3,'日期',true),column('other','other',4,'其他'),
]}
const destination={assetId:'report',tableName:'ads.report',bizName:'报送结果',layerCode:'ADS',status:'ONLINE',columns:[
  column('unmapped','remark',1,'同名字段',null),column('sum','report_amount',2,'期末金额',null),
]}
function edge(a:typeof here,b:typeof here,fieldOnly=false){
  return {source:a.assetId,sourceName:a.bizName,sourceTable:a.tableName,target:b.assetId,targetName:b.bizName,
    targetTable:b.tableName,fieldOnly,evidence:fieldOnly?'UNKNOWN':'CONFIRMED'}
}
function end(node:typeof here,id:string){
  return {id,datasetId:node.assetId,table:node.tableName,column:node.columns.find(c=>c.assetId===id)!.columnName}
}
const upstream=[
  {source:end(source,'date'),target:end(here,'day'),evidence:'CONFIRMED'},
  {source:end(source,'raw'),target:end(here,'balance'),evidence:'INFERRED'},
]
const downstream={source:end(here,'balance'),target:end(destination,'sum'),evidence:'CONFIRMED',relationType:'DERIVED'}

async function start(page:Page,mode:'complete'|'pages'|'none',entry:'tab'|'table'|'field'|'column'='tab'){
  const requests:string[]=[]
  await page.route('**/health', route=>route.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**',route=>{
    const url=new URL(route.request().url())
    const path=url.pathname.slice('/api/v1'.length)
    const ok=(data:unknown,meta={})=>route.fulfill({json:{code:'OK',data,...meta}})
    if(path==='/auth/me')return ok({id:27,role:'SCOPED',mustChangePassword:false,scopedPilot:true})
    if(path==='/scoped/permissions')return ok({tenantId:'t',grants:[{departmentId:'d',permission:'asset:read',implemented:true}]})
    if(path==='/scoped/guidance/status')return ok({available:false,work:false})
    if(path==='/scoped/catalogs')return ok([],{datasets:1,fields:4,layers:[]})
    if(path==='/scoped/datasets')return ok([here])
    if(path==='/scoped/datasets/loans')return ok(here)
    if(path==='/scoped/datasets/daily')return ok(source)
    if(path==='/scoped/datasets/loans/lineage'){
      requests.push(url.search)
      if(mode==='none')return ok([],{nodes:[here],fieldLinks:[]})
      if(mode==='pages'){
        if(url.searchParams.get('offset')==='1')return ok([edge(here,destination,true)],{
          nodes:[here,destination],fieldLinks:[downstream],fieldLinksTruncated:true})
        return ok([edge(source,here)],{nodes:[here,source],fieldLinks:upstream,nextOffset:1})
      }
      return ok([edge(source,here),edge(here,destination,true)],{
        nodes:[here,source,destination],fieldLinks:[...upstream,downstream]})
    }
    return ok([])
  })
  await page.goto('/scoped/assets')
  await page.getByText(here.bizName,{exact:true}).click()
  if(entry==='column'){
    await page.getByRole('tab',{name:'字段信息'}).click()
    await expect(page.getByRole('button',{name:'追踪血缘 amount'})).toHaveCount(0)
    await page.getByRole('button',{name:'amount',exact:true}).click()
    await page.getByRole('button',{name:'追踪血缘 amount',exact:true}).click()
  }else if(entry==='field'){
    await page.getByRole('tab',{name:'字段信息'}).click()
    await page.getByRole('button',{name:'amount',exact:true}).click()
    await page.locator('.field-profile').getByRole('button',{name:'更多资产操作'}).click()
    await page.getByText('查看字段血缘',{exact:true}).click()
  }else if(entry==='table'){
    await page.getByRole('button',{name:'更多资产操作'}).click()
    await page.getByText('查看完整血缘',{exact:true}).click()
  }else await page.getByRole('tab',{name:'关系与血缘'}).click()
  const panel=page.locator('.relation')
  await expect.poll(()=>requests[0]).toContain('includeFields=true')
  return panel
}

test('a table action can open the workspace before the lineage tab has been loaded',async({page})=>{
  await start(page,'complete','table')
  const dialog=page.getByRole('dialog',{name:'关系与血缘工作区'})
  await expect(dialog).toBeVisible()
  await expect(dialog.locator('.node.center .field')).toHaveCount(4)
})

test('切换追踪字段后跨表查看，返回和刷新只恢复来源表自己的追踪字段',async({page})=>{
  const panel=await start(page,'complete','column')
  await expect(panel.locator('.selected code')).toHaveText('amount')
  await panel.getByRole('button',{name:/追踪字段 ads\.loan\.stat_date/}).click()
  await expect(panel.locator('.selected code')).toHaveText('stat_date')
  await panel.getByRole('button',{name:/查看字段 dws\.daily\.dt/}).click()
  await expect(page.locator('.detail-head h1')).toHaveText(source.tableName)
  await expect(page.locator('.field-profile')).toContainText('日期')
  await expect(page.getByRole('tab',{name:'字段信息'})).toHaveAttribute('aria-selected','true')
  await expect(panel.locator('.selected')).toHaveCount(0)
  await page.goBack()
  await expect(page.locator('.detail-head h1')).toHaveText(here.tableName)
  await expect(panel.locator('.node.center .selected code')).toHaveText('stat_date')
  await expect(panel.locator('.field-edge.traced')).toHaveCount(1)
  // Inspecting a different column in this table does not change the active trace.
  await panel.getByRole('button',{name:'查看字段详情 amount'}).click()
  await expect(page.locator('.field-profile')).toContainText('期末余额')
  await page.reload()
  await expect(panel.locator('.node.center .selected code')).toHaveText('stat_date')
  await panel.getByRole('button',{name:'退出字段追踪'}).click()
  await expect(panel.locator('.selected')).toHaveCount(0)
  await page.reload()
  await expect(panel.locator('.node.center .field')).toHaveCount(here.columns.length)
  await expect(panel.locator('.selected')).toHaveCount(0)
})

test('a field action opens a focused graph before the lineage tab has been loaded',async({page})=>{
  const panel=await start(page,'complete','field')
  await expect(panel.locator('.selected code')).toHaveText('amount')
  await expect(panel.locator('.field-edge.traced')).toHaveCount(2)
  await panel.getByLabel('映射类型').selectOption('DERIVED')
  await expect(panel.locator('.field-edge.traced')).toHaveCount(1)
  await expect(panel.locator('.field-rows article')).toContainText('派生')
  await panel.getByLabel('映射类型').selectOption('')
  await panel.getByLabel('证据状态').selectOption('INFERRED')
  await expect(panel.locator('.field-rows article')).toContainText('raw_amount')
  await panel.getByRole('button',{name:/追踪字段 ads\.loan\.stat_date/}).click()
  await expect(panel.locator('.selected code')).toHaveText('stat_date')
  await panel.getByRole('button',{name:'查看字段详情 amount'}).click()
  await page.locator('.field-profile').getByRole('button',{name:'更多资产操作'}).click()
  await page.getByText('查看字段血缘',{exact:true}).click()
  await expect(panel.locator('.selected code')).toHaveText('amount')
})

test('mapped fields stay first, traces expose only linked columns, and evidence survives workspace changes',async({page})=>{
  const panel=await start(page,'complete')
  const current=panel.locator('.node.center')
  const before=panel.locator('[data-asset="daily"]')
  const after=panel.locator('[data-asset="report"]')
  await expect(panel.locator('dd')).toHaveText(['1','1','3','1'])
  await expect(current.locator('.field code')).toHaveText(['amount','stat_date','org_id','remark'])
  await expect(before.locator('.field code')).toHaveText(['raw_amount','dt'])
  await expect(after.locator('.field code')).toHaveText(['report_amount'])
  await expect(after).toContainText('仅字段关联')
  await expect(panel.locator('.edge')).toHaveCount(1)
  await expect(panel.locator('.field-edge.solid')).toHaveCount(2)
  await before.getByRole('button',{name:'展开dws.daily的其他字段'}).press('Enter')
  await expect(before.locator('.field code')).toHaveText(['raw_amount','dt','branch','other'])
  await expect(panel.locator('.field-edge.dashed')).toHaveCount(1)
  await before.getByRole('button',{name:'收起dws.daily的其他字段'}).press('Enter')
  await expect(before.locator('.field code')).toHaveText(['raw_amount','dt'])
  await current.getByRole('button',{name:'追踪字段 ads.loan.amount'}).press('Space')
  await expect(before.locator('.field code')).toHaveText(['raw_amount'])
  await expect(after.locator('.field code')).toHaveText(['report_amount'])
  await expect(panel.locator('.field-edge.traced')).toHaveCount(2)
  await expect(panel.locator('.field-rows article')).toHaveCount(2)
  await panel.getByRole('button',{name:'展开关系工作区'}).click()
  const dialog=page.getByRole('dialog',{name:'关系与血缘工作区'})
  await expect(dialog.locator('.field-edge.traced')).toHaveCount(2)
  // After moving the graph into the dialog, both ends must track their own rows.
  await expect.poll(()=>dialog.locator('.field-edge.dashed').evaluate(el=>{
    const path=el as SVGPathElement
    const svg=path.ownerSVGElement!
    const canvas=svg.getBoundingClientRect()
    function error(id:string,length:number){
      const row=svg.parentElement!.querySelector('[data-column="'+id+'"]')!.getBoundingClientRect()
      const y=path.getPointAtLength(length).y+canvas.top
      return Math.abs(y-row.top-row.height/2)
    }
    return Math.max(error('raw',0),error('balance',path.getTotalLength()))
  })).toBeLessThan(1)
  await dialog.getByRole('button',{name:'退出字段追踪'}).click()
  await dialog.getByRole('button',{name:'展开映射字段'}).click()
  await expect(dialog.locator('.field-edge')).toHaveCount(3)
  await dialog.getByRole('button',{name:'展开ads.report的其他字段'}).click()
  // The two columns named remark have no mapping and must never produce a line.
  await expect(dialog.locator('.field-edge')).toHaveCount(3)
  await dialog.getByRole('button',{name:'追踪字段 ads.loan.remark'}).click()
  await expect(dialog.locator('.field-edge')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.setViewportSize({width:390,height:844})
  await current.getByRole('button',{name:'追踪字段 ads.loan.amount'}).click()
  await expect(panel.locator('.field.hit')).toHaveCount(3)
  expect(await panel.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
  await before.getByRole('button',{name:'查看字段 dws.daily.raw_amount'}).click()
  await expect(page.locator('.field-profile')).toContainText('raw_amount')
})

test('loading another lineage page retains earlier fields and flags truncated evidence',async({page})=>{
  const panel=await start(page,'pages')
  await expect(panel.locator('dd')).toHaveText(['1','0','2','1'])
  await panel.getByRole('button',{name:'加载更多表关系'}).click()
  await expect(panel.locator('dd')).toHaveText(['1','1','3+','1'])
  await expect(panel.getByText(/部分字段映射未载入/)).toBeVisible()
  await panel.getByRole('button',{name:'展开映射字段'}).click()
  await expect(panel.locator('.field-edge')).toHaveCount(3)
  await panel.getByRole('button',{name:'查看字段详情 amount'}).click()
  await expect(page.locator('.field-profile')).toContainText('期末余额')
})

test('the queried dataset stays fully expanded without authorized neighbours',async({page})=>{
  const panel=await start(page,'none')
  await expect(panel.locator('.node.center .field')).toHaveCount(here.columns.length)
  await expect(panel.getByText('暂无可见直接关联')).toBeVisible()
  await expect(panel.locator('.field-edge')).toHaveCount(0)
})

test('字段类型与关键词筛选可叠加，关系图可直接切换当前表的追踪字段',async({page})=>{
  const panel=await start(page,'complete')
  const field=panel.getByLabel('定位当前表字段')
  await field.selectOption('balance')
  await expect(panel.locator('.trace-summary')).toContainText('amount')
  await field.selectOption('day')
  await expect(panel.locator('.trace-summary')).toContainText('stat_date')
  await page.getByRole('tab',{name:'字段信息'}).click()
  const cells=page.locator('#asset-panel-columns tbody tr')
  await page.getByLabel('字段类型',{exact:true}).selectOption('VARCHAR')
  await expect(cells).toHaveCount(3)
  await expect(page.locator('#asset-panel-columns')).not.toContainText('主键')
  await page.getByRole('textbox',{name:'搜索字段',exact:true}).fill('机构')
  await expect(cells).toHaveCount(1)
  await expect(cells.first()).toContainText('org_id')
  await page.getByRole('button',{name:'清除筛选',exact:true}).click()
  await expect(cells).toHaveCount(4)
})
