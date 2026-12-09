import {test,expect} from '@playwright/test'
test('Portal does not expose the management workbench or proxy its API',async({page,request})=>{
  await page.addInitScript(()=>{localStorage.setItem('datacontrol_token','fixture-token');localStorage.setItem('datacontrol_user',JSON.stringify({role:'ADMIN'}))})
  await page.goto('/admin')
  await expect(page.getByRole('heading',{name:'管理中心已独立'})).toBeVisible()
  await expect(page.getByRole('heading',{name:'管理员工作台'})).toHaveCount(0)
  await expect(page.getByRole('link',{name:'打开 DataControl Admin'})).toHaveAttribute('href','http://127.0.0.1:5174/')
  expect((await request.get('/api/v1/admin/metadata/overview')).status()).toBe(404)
})
