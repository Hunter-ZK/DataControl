import { expect, test } from '@playwright/test'

test('scoped lineage shows evidence, filters direct mappings, and opens the authorized field', async ({page}) => {
  const asset = {assetId:'S1',bizName:'合成贷款汇总',tableName:'s.loan',layerCode:'DWS',status:'ONLINE'}
  const here = {id:'F1',datasetId:'S1',table:'s.loan',column:'balance'}
  const upstream = {id:'F2',datasetId:'S2',table:'s.fact',column:'raw_amount'}
  const downstream = {id:'F3',datasetId:'S3',table:'s.report',column:'end_amount'}
  const full = {
    ...asset, columns:[{assetId:here.id,columnName:here.column,cnName:'余额',ordinalNo:1,dataType:'DECIMAL'}],
    fieldLinks:[
      {source:upstream,target:here,evidence:'CONFIRMED'},
      {source:here,target:downstream,evidence:'INFERRED'},
    ],
  }
  const edges = [
    {source:'S2',sourceName:'合成明细',sourceTable:'s.fact',target:'S1',targetName:asset.bizName,targetTable:'s.loan',evidence:'CONFIRMED'},
    {source:'S1',sourceName:asset.bizName,sourceTable:'s.loan',target:'S3',targetName:'合成报表',targetTable:'s.report',evidence:'INFERRED'},
  ]
  const legacy:string[]=[]
  await page.route('**/health', route=>route.fulfill({json:{status:'ok'}}))
  await page.route('**/api/v1/**', route=>{
    const path=new URL(route.request().url()).pathname.slice('/api/v1'.length)
    const ok=(data:unknown)=>route.fulfill({json:{code:'OK',data}})
    if(path==='/auth/me')return ok({role:'SCOPED',mustChangePassword:false,scopedPilot:true})
    if(path==='/scoped/permissions')return ok({tenantId:'t',grants:[{departmentId:'d',permission:'asset:read',implemented:true}]})
    if(path==='/scoped/guidance/status')return ok({available:false,work:false})
    if(path==='/scoped/catalogs')return route.fulfill({json:{code:'OK',data:[],datasets:1,fields:1,layers:[]}})
    if(path==='/scoped/datasets')return ok([asset])
    if(path==='/scoped/datasets/S1')return ok(full)
    if(path==='/scoped/datasets/S1/lineage')return ok(edges)
    if(/^\/(relations|datasets|fields)\b/.test(path))legacy.push(path)
    return ok([])
  })
  await page.goto('/scoped/assets')
  await page.getByText(asset.bizName,{exact:true}).click()
  await page.getByRole('tab',{name:'关系与血缘'}).click()
  const panel=page.locator('.relation')
  await expect(panel.locator('dd')).toHaveText(['1','1','2','1'])
  await expect(panel.locator('.edge.solid')).toHaveCount(1)
  await expect(panel.locator('.edge.dashed')).toHaveCount(1)
  await expect(panel.locator('.field-rows article')).toHaveCount(2)
  await panel.getByRole('button',{name:'展开关系工作区'}).click()
  const dialog=page.getByRole('dialog',{name:'关系与血缘工作区'})
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button',{name:'下游使用',exact:true}).click()
  await expect(dialog.locator('article')).toHaveCount(1)
  await expect(dialog.locator('article')).toContainText('推断')
  await dialog.getByPlaceholder('筛选字段关系').fill('raw_amount')
  await expect(dialog.getByText('当前筛选范围内没有字段映射。')).toBeVisible()
  await dialog.getByRole('button',{name:'全部',exact:true}).click()
  await expect(dialog.locator('article')).toContainText(upstream.column)
  await page.keyboard.press('Escape')
  await expect(dialog).not.toBeVisible()
  await expect(panel.getByPlaceholder('筛选字段关系')).toHaveValue('raw_amount')
  await page.setViewportSize({width:390,height:844})
  await expect(panel.locator('.node.center')).toBeVisible()
  expect(await panel.evaluate(node=>node.scrollWidth-node.clientWidth)).toBeLessThanOrEqual(1)
  await panel.locator('article').getByRole('button',{name:/s\.loan.*balance/}).click()
  await expect(page.locator('.field-profile')).toContainText('余额')
  expect(legacy).toEqual([])
})
