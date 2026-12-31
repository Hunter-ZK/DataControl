import {test,expect} from '@playwright/test'

// These asset-only fixtures have no authenticated backend session. Explicitly
// supply the read-only capability response even against the packaged portal.
test.beforeEach(async ({page})=>{
  await page.route('**/api/v1/scoped/catalogs',route=>route.fulfill({
    json:{code:'OK',data:[],layers:[],datasets:1,fields:1},
  }))
  await page.route('**/api/v1/scoped/guidance/status',route=>route.fulfill({
    json:{code:'OK',data:{available:false,work:false,model:false}},
  }))
})

test('scoped portal shows only the returned authorized assets',async({page})=>{
  await page.route('**/api/v1/auth/me',route=>route.fulfill({json:{code:'OK',data:{role:'SCOPED',mustChangePassword:false,scopedPilot:true}}}))
  await page.route('**/api/v1/scoped/permissions',route=>route.fulfill({json:{code:'OK',data:{tenantId:'a',grants:[{departmentId:'d1',permission:'asset:read',implemented:true}]}}}))
  await page.route('**/api/v1/scoped/datasets?**',route=>route.fulfill({json:{code:'OK',data:[{assetId:'A1',tableName:'synthetic.a1',bizName:'授权合成表',description:null,layerCode:'ODS',status:'ONLINE'}]}}))
  await page.route('**/api/v1/scoped/datasets/A1',route=>route.fulfill({json:{code:'OK',data:{assetId:'A1',tableName:'synthetic.a1',bizName:'授权合成表',columns:[{assetId:'C1',columnName:'sample_id',cnName:'样例编号',dataType:'BIGINT',description:null}]}}}))
  const lineageCalls:string[]=[]
  await page.route('**/api/v1/scoped/datasets/A1/lineage**',route=>{
    lineageCalls.push(new URL(route.request().url()).searchParams.get('includeFields')??'')
    return route.fulfill({json:{code:'OK',data:[{source:'A1',sourceName:'授权合成表',sourceTable:'synthetic.a1',target:'A2',targetName:'授权目标表',targetTable:'synthetic.a2',evidence:'CONFIRMED'}]}})
  })
  await page.route('**/api/v1/scoped/datasets/A1/rules',route=>route.fulfill({json:{code:'OK',data:[{code:'R1',version:1,name:'已发布合成规则',content:'仅合成测试规则'}]}}))
  await page.goto('/scoped/assets')
  await expect(page.getByRole('heading',{name:'数据集目录'})).toBeVisible()
  const nav=page.getByRole('navigation',{name:'主导航'})
  await expect(nav.locator('[aria-disabled=true]')).toHaveCount(2)
  await expect(nav.getByRole('button',{name:'Data Agent'})).toHaveCount(0)
  await page.getByRole('button',{name:'用户菜单'}).click()
  await expect(page.getByRole('menuitem',{name:'我的收藏',exact:true})).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByText('授权合成表',{exact:true}).click()
  await page.getByRole('tab',{name:'字段信息'}).click()
  await expect(page.getByText('sample_id',{exact:true})).toBeVisible()
  expect(lineageCalls).toHaveLength(0)
  await page.getByRole('tab',{name:'关系与血缘'}).click()
  await expect(page.getByText('授权目标表',{exact:true})).toBeVisible()
  expect(lineageCalls).toEqual(['true'])
  await expect(page.getByText('已发布合成规则 · v1',{exact:true})).toHaveCount(0)
})

test('scoped field search uses authorized totals, server pagination and isolated detail retries', async ({ page }) => {
  await page.route('**/api/v1/auth/me', route => route.fulfill({ json: {
    code: 'OK', data: { role: 'SCOPED', mustChangePassword: false, scopedPilot: true },
  } }))
  await page.route('**/api/v1/scoped/permissions', route => route.fulfill({ json: {
    code: 'OK', data: { tenantId: 'a', grants: [] },
  } }))
  const row = { assetId: 'A1', tableName: 'synthetic.a1', bizName: '区域映射', layerCode: 'ODS' }
  const field = { assetId: 'C1', columnName: 'region_code', cnName: '地区代码' }
  const searches: string[] = []
  await page.route('**/api/v1/scoped/datasets?**', route => {
    const params = new URL(route.request().url()).searchParams
    const q = params.get('q')
    const offset = Number(params.get('offset'))
    searches.push(q + '/' + offset)
    const match = q === '地区代码'
    const data = match ? Array.from({length:50}, (_, i) => ({
      ...row, assetId: 'A' + (i + offset + 1), bizName: row.bizName + (i + offset + 1),
      matchReason: 'column', matchedFields: [field],
    })) : []
    return route.fulfill({json:{ code:'OK', data, total: match ? 100 : 0, nextOffset: match && offset === 0 ? 50 : null }})
  })
  await page.route('**/api/v1/scoped/datasets/A1', route => route.fulfill({
    json: { code: 'OK', data: { ...row, description: '主详情已就绪', columns: [field] } },
  }))
  await page.route('**/api/v1/scoped/datasets/A1/rules', route => route.fulfill({
    json: { code: 'OK', data: [{ code: 'R1', name: '合成业务规则', version: 2, content: '人工样例' }] },
  }))
  let attempts = 0
  await page.route('**/api/v1/scoped/datasets/A1/lineage**', route => {
    attempts++
    if (attempts === 1) return route.fulfill({ status: 503 })
    if (attempts === 2) return route.fulfill({ json: { code: 'OK', data: [] } })
    return route.fulfill({ status: 403 })
  })
  await page.goto('/scoped/assets')
  await expect(page.getByText('当前范围内未找到匹配项')).toBeVisible()
  const input = page.getByLabel('检索目录内资产')
  await input.fill('地区代码')
  await input.press('Enter')
  await expect(page.locator('.banner-metrics').filter({hasText:'匹配数据集'}).locator('strong')).toHaveText('100')
  await expect(page.getByText('region_code', { exact: true }).first()).toBeVisible()
  await input.fill('另一个词')
  const next = page.getByRole('button', { name: '下一页' })
  await next.click()
  await expect(page.getByText('区域映射51', { exact: true })).toBeVisible()
  expect(searches.at(-1)).toBe('地区代码/50')
  await expect(next).toBeDisabled()
  await page.getByRole('button', { name: '上一页' }).click()
  const first = page.getByRole('button', { name: '区域映射1', exact: true })
  await first.hover()
  await expect(page.getByRole('region',{name:'数据集摘要'})).toContainText('synthetic.a1')
  await first.click()
  await expect(page.getByText('主详情已就绪')).toBeVisible()
  await page.getByRole('tab',{name:'关系与血缘'}).click()
  await page.getByRole('button', { name: '重试关联表' }).click()
  await expect(page.getByText('暂无可见直接关联')).toBeVisible()
  await page.getByRole('button',{name:'返回检索结果'}).click()
  await first.click()
  await page.getByRole('tab',{name:'关系与血缘'}).click()
  await expect.poll(()=>attempts).toBe(3)
  await expect(page.locator('.detail-head')).toHaveCount(0)
  await expect(first).toHaveCount(0)
})
