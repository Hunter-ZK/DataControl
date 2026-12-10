import {test,expect} from '@playwright/test'
test('scoped bootstrap opens organization management rather than legacy workbench',async({page})=>{
  let created=false
  await page.route('**/api/v1/admin/auth/me',route=>route.fulfill({json:{code:'OK',data:{id:1,username:'bootstrap',role:'ADMIN',scopedPilot:true}}}))
  await page.route('**/api/v1/admin/organization/context',route=>route.fulfill({json:{code:'OK',data:{enabled:true,platform:true,tenants:created?[{id:'a',name:'合成单位',status:'ENABLED'}]:[],customPermissions:['asset:read']}}}))
  await page.route('**/api/v1/admin/organization/tenants',async route=>{expect(route.request().postDataJSON()).toEqual({name:'合成单位'});created=true;await route.fulfill({status:201,json:{code:'OK',data:{id:'a'}}})})
  await page.route('**/api/v1/admin/organization/tenants/a',route=>route.fulfill({json:{code:'OK',data:{id:'a',name:'合成单位',departments:[{id:'d1',name:'统计部门'}],users:[],roles:[],bindings:[],assetScopes:[]}}}))
  await page.goto('/')
  await expect(page.getByRole('heading',{name:'组织与权限管理'})).toBeVisible()
  await expect(page.getByRole('heading',{name:'管理员工作台'})).toHaveCount(0)
  await page.getByRole('button',{name:'新增单位'}).click()
  await page.getByRole('dialog').getByRole('textbox').fill('合成单位')
  await page.getByRole('button',{name:'确认',exact:true}).click()
  await expect(page.getByText('统计部门',{exact:true})).toBeVisible()
  await page.getByRole('button',{name:'用户管理'}).click()
  await expect(page.getByRole('heading',{name:'用户管理'})).toBeVisible()
})
