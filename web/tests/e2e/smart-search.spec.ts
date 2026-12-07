import { expect, test } from '@playwright/test'

test('smart retrieval switches mode without changing the original search page', async ({page}) => {
  await page.addInitScript(() => {
    localStorage.setItem('datacontrol_token', 'test')
    localStorage.setItem('datacontrol_user', JSON.stringify({id:11,username:'qa'}))
  })
  await page.route('**/api/v1/search/suggest**', route=>route.fulfill({json:{code:'OK',data:[]}}))
  await page.route('**/api/v1/catalogs**', route=>route.fulfill({json:{code:'OK',data:[]}}))
  await page.route('**/api/v1/activity/search-history**', route=>route.fulfill({json:{code:'OK',data:[]}}))
  await page.route('**/api/v1/search?**', route=>{
    const smart=new URL(route.request().url()).searchParams.get('mode')==='smart'
    return route.fulfill({json:{code:'OK',data:{
      query:'证件类型和证件代码',total:smart?1:0,offset:0,limit:20,
      retrievalMode:smart?'smart':'literal',vectorStatus:smart?'not_configured':'not_requested',
      facets:{assetTypes:smart?{TABLE:1}:{},layers:{},catalogs:{},statuses:{}},
      items:smart?[{assetId:'T1',assetType:'TABLE',title:'个人客户身份信息',
        technicalName:'demo.dim_customer',titleHighlight:'个人客户身份信息',
        technicalNameHighlight:'demo.dim_customer',snippet:'证件类型 证件代码',score:1,
        matchReasons:['field'],matchedTerms:['证件']}]:[]
    }}})
  })
  await page.goto('/search?q='+encodeURIComponent('证件类型和证件代码'))
  await expect(page.getByText('没有找到符合条件的资产')).toBeVisible()
  await page.getByRole('button',{name:'智能检索',exact:true}).click()
  await expect(page.locator('.result-asset')).toHaveCount(1)
  await expect(page.locator('.result-asset')).toContainText('字段关联')
  await expect(page.getByText('文字增强 · 本地向量未启用或不可用')).toBeVisible()
  await expect(page).toHaveURL(/mode=smart/)
  await page.getByRole('button',{name:'关键词检索',exact:true}).click()
  await expect(page.getByText('没有找到符合条件的资产')).toBeVisible()
})
