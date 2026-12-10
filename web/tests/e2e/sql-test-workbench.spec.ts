import {test,expect} from '@playwright/test'
test('SQL workbench exports a local synthetic fixture and rejects a mismatched report',async({page})=>{
  await page.route('**/api/v1/auth/me',route=>route.fulfill({json:{code:'OK',data:{id:1,username:'demo',role:'ADMIN'}}}))
  await page.goto('/workbench/sql-test')
  await expect(page.getByRole('heading',{name:'SQL 合成测试'})).toBeVisible()
  await expect(page.getByRole('button',{name:'导出用例 JSON'})).toBeDisabled()
  await page.getByText('确认仅包含人工合成数据',{exact:true}).click()
  const download=page.waitForEvent('download')
  await page.getByRole('button',{name:'导出用例 JSON'}).click()
  expect((await download).suggestedFilename()).toBe('synthetic-case.json')
  await page.locator('input[type=file]').nth(1).setInputFiles({name:'report.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({schemaVersion:1,syntheticOnly:true,productionExecution:false,inputSha256:'wrong',assertion:'passed',status:'completed'}))})
  await expect(page.getByRole('alert').filter({hasText:'报告边界、格式或用例指纹不匹配'})).toBeVisible()
})
