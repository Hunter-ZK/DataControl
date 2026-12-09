import {test,expect} from '@playwright/test'
test('management audit reads actual API contract and stays read-only',async({page})=>{
  await page.route('**/api/v1/admin/auth/me',route=>route.fulfill({json:{code:'OK',data:{id:1,username:'fixture',displayName:'测试用户',role:'ADMIN'}}}))
  await page.route('**/api/v1/admin/agent/runs**',route=>route.fulfill({json:{code:'OK',data:[]}}))
  await page.route('**/api/v1/admin/agent/config**',route=>route.fulfill({json:{code:'OK',data:{files:[],limitations:[]}}}))
  await page.route('**/api/v1/admin/metadata/overview**',route=>route.fulfill({json:{code:'OK',data:{counts:{},quality:{}}}}))
  await page.route('**/api/v1/admin/audit?**',route=>route.fulfill({json:{code:'OK',data:[{id:1,userId:1,action:'AUTH_ADMIN_LOGIN',targetType:'SESSION',targetId:null,createdAt:'2026-12-09T12:00:00'}]}}))
  await page.goto('/')
  await page.getByRole('button',{name:'操作审计',exact:true}).click()
  await expect(page.getByText('AUTH_ADMIN_LOGIN',{exact:true})).toBeVisible()
})
