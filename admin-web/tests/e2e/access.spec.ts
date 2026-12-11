import {test,expect} from '@playwright/test'
test('unauthenticated admin cannot reach workbench; login uses server session',async({page})=>{
  let authenticated=false
  await page.route('**/api/v1/admin/auth/me',route=>route.fulfill({status:authenticated?200:401,json:authenticated?{code:'OK',data:{id:1,username:'fixture',displayName:'测试用户',role:'ADMIN'}}:{detail:'Authentication required'}}))
  await page.route('**/api/v1/admin/auth/login',route=>{authenticated=true;return route.fulfill({json:{code:'OK',data:{tokenType:'cookie',user:{id:1,username:'fixture',role:'ADMIN'}}}}})})
  await page.route('**/api/v1/admin/auth/logout',route=>{authenticated=false;return route.fulfill({json:{code:'OK',data:{revoked:true}}})})
  await page.route('**/api/v1/admin/agent/runs**',route=>route.fulfill({json:{code:'OK',data:[]}}))
  await page.route('**/api/v1/admin/agent/config**',route=>route.fulfill({json:{code:'OK',data:{files:[],limitations:[]}}}))
  await page.route('**/api/v1/admin/metadata/overview**',route=>route.fulfill({json:{code:'OK',data:{counts:{},quality:{}}}}))
  await page.goto('/')
  await expect(page.getByRole('heading',{name:'系统管理平台'})).toBeVisible()
  await page.getByLabel('用户名').fill('fixture')
  await page.getByLabel('密码',{exact:true}).fill('synthetic-password')
  await page.getByRole('button',{name:'登录管理端'}).click()
  await expect(page.getByRole('heading',{name:'管理员工作台'})).toBeVisible()
  await page.getByRole('button',{name:'退出登录'}).click()
  await expect(page.getByRole('heading',{name:'系统管理平台'})).toBeVisible()
})
