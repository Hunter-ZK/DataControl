import {test,expect} from '@playwright/test'
test('scoped portal shows only the returned authorized assets',async({page})=>{
  await page.route('**/api/v1/auth/me',route=>route.fulfill({json:{code:'OK',data:{role:'SCOPED',mustChangePassword:false,scopedPilot:true}}}))
  await page.route('**/api/v1/scoped/permissions',route=>route.fulfill({json:{code:'OK',data:{tenantId:'a',grants:[{departmentId:'d1',permission:'asset:read',implemented:true}]}}}))
  await page.route('**/api/v1/scoped/datasets?**',route=>route.fulfill({json:{code:'OK',data:[{assetId:'A1',tableName:'synthetic.a1',bizName:'授权合成表',description:null,layerCode:'ODS',status:'ONLINE'}]}}))
  await page.route('**/api/v1/scoped/datasets/A1',route=>route.fulfill({json:{code:'OK',data:{assetId:'A1',tableName:'synthetic.a1',bizName:'授权合成表',columns:[{assetId:'C1',columnName:'sample_id',cnName:'样例编号',dataType:'BIGINT',description:null}]}}}))
  await page.route('**/api/v1/scoped/datasets/A1/lineage',route=>route.fulfill({json:{code:'OK',data:[{source:'A1',sourceName:'授权合成表',sourceTable:'synthetic.a1',target:'A2',targetName:'授权目标表',targetTable:'synthetic.a2',evidence:'CONFIRMED'}]}}))
  await page.goto('/scoped')
  await expect(page.getByRole('heading',{name:'部门授权数据资产'})).toBeVisible()
  await page.getByText('授权合成表',{exact:true}).click()
  await expect(page.getByText('sample_id',{exact:true})).toBeVisible()
  await expect(page.getByText('授权目标表',{exact:true})).toBeVisible()
})
