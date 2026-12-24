import { expect, test, type Page } from '@playwright/test'

const item = {
  itemId: 'm', versionId: 'vm', version: 1, topic: '信贷', reportCode: 'M01', reportName: '地区月报',
  itemCode: 'LOAN', formVersion: '2026', position: 'C2', name: '地区贷款余额', definition: '期末余额合计',
  geography: '开户地', unit: '元', grain: '地区', aggregation: '加总', sourceTitle: '统计制度',
  sourceClause: '第八条', datasetId: 'A', tableName: 'test.loan', columnName: 'balance', validFrom: '2026-01-01',
  status: 'PUBLISHED', citation: 'M01 / LOAN · v1', standardNo: 'STD01', codeTableNo: 'REGION',
}
const asset = {
  assetId: 'A', bizName: '地区贷款表', tableName: 'test.loan', layerCode: 'DWS', catalogCode: 'loan', status: 'ONLINE',
  columns: [{assetId: 'C', columnName: 'balance', cnName: '余额', dataType: 'INT', ordinalNo: 1}],
  tags: [], changes: [], fieldLineage: [], sqlTemplates: [],
}
const period = '2026-09-30'
const button = (page: Page, name: string) => page.getByRole('button', {name, exact: true})

async function setup(page: Page, historical = false) {
  const state = {available: false, work: false, revoked: false, origin: 'current' as 'current' | 'changed' | 403 | 404}
  const impacts: URLSearchParams[] = []
  const details: URLSearchParams[] = []
  await page.route('**/health', route => route.fulfill({json: {status: 'ok'}}))
  await page.route('**/api/v1/**', route => {
    const {pathname: path, searchParams: params} = new URL(route.request().url())
    const ok = (data: unknown) => route.fulfill({json: {code: 'OK', data, total: Array.isArray(data) ? data.length : undefined, nextOffset: null}})
    if (path.endsWith('/auth/me')) return ok({id:19, role: 'SCOPED', scopedPilot: true, mustChangePassword: false})
    if (path.endsWith('/permissions')) return ok({tenantId: 'a', grants: []})
    if (path.endsWith('/guidance/status')) {
      if (state.revoked) return route.fulfill({status: 403})
      return ok({available: state.available, work: state.work, model: false})
    }
    if (path.endsWith('/catalogs')) return route.fulfill({json: {code: 'OK', data: [], layers: [], datasets: 1, fields: 1}})
    if (path.endsWith('/datasets')) return ok([asset])
    if (path.endsWith('/datasets/A')) return ok(asset)
    if (path.endsWith('/reports/items')) {
      if (params.has('datasetId')) impacts.push(params)
      return ok([item])
    }
    if (path.endsWith('/reports/items/m')) {
      details.push(params)
      if (state.origin === 403 || state.origin === 404) return route.fulfill({status: state.origin})
      return ok(state.origin === 'changed' ? {...item, version: 2, versionId: 'vm2'} : item)
    }
    return ok([])
  })
  await page.goto('/scoped/reports')
  await expect(button(page, '查看 M01 · LOAN')).toBeVisible()
  await page.getByLabel('统计日期').fill(period)
  if (historical) {
    await page.getByLabel('按当时已知的资料回看').check()
    await page.getByLabel('记录截止时间').fill('2026-10-01T09:00')
  }
  const query = page.waitForResponse(response => response.url().includes('/reports/items?') && new URL(response.url()).searchParams.get('period') === period)
  await button(page, '查询表项').click()
  const asOf = new URL((await query).url()).searchParams.get('asOf')
  await button(page, '查看 M01 · LOAN').click()
  await expect(page.getByText('统计日 ' + period, {exact: true})).toBeVisible()
  return {state, impacts, details, asOf}
}

async function focusWindow(page: Page) {
  await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/guidance/status')),
    page.evaluate(() => window.dispatchEvent(new Event('focus'))),
  ])
}
async function checkAccess(page: Page, guidance: boolean, work: boolean) {
  for (const name of ['智能问数', '智能指引', '交给 Data Agent']) {
    if (guidance) await expect(button(page, name)).toBeVisible()
    else await expect(button(page, name)).toHaveCount(0)
  }
  const nav = page.getByRole('navigation', {name: '主导航'}).getByRole('button', {name: 'Data Agent', exact: true})
  if (guidance || work) await expect(nav).toBeVisible()
  else await expect(nav).toHaveCount(0)
}

test('F01 | 返回报送查询和浏览器后退保留已提交的历史查证，换版后阻止重开原表项', async ({page}) => {
  const {state,details,asOf}=await setup(page,true)
  for(const viaButton of [true,false]){
    await page.getByLabel('统计日期').fill('2026-12-01')
    await button(page,'查看来源表').click()
    await expect(button(page,'返回报送查询')).toBeVisible()
    if(viaButton) await button(page,'返回报送查询').click()
    else {await page.reload();await expect(button(page,'返回原表项')).toBeVisible();await page.goBack()}
    await expect(page.getByLabel('统计日期')).toHaveValue(period)
    await expect(page.getByText('统计日 '+period,{exact:true})).toBeVisible()
    expect(details.at(-1)?.get('asOf')).toBe(asOf)
    await expect(button(page,'提交纠错')).toHaveCount(0)
  }
  await button(page,'查看来源表').click()
  await expect(button(page,'返回原表项')).toBeVisible()
  state.origin='changed'
  await button(page,'返回原表项').click()
  await expect(page.getByText('来源表项已变更，请重新检索当期版本。')).toBeVisible()
  await expect(button(page,'查看来源表')).toHaveCount(0)
})

test('F06 | 聚焦后同步指引和工作权限，撤权保留已查表项', async ({page}) => {
  const {state} = await setup(page)
  await checkAccess(page, false, false)
  for (const [available, work] of [[true, false], [false, true], [true, true]]) {
    Object.assign(state, {available, work})
    await focusWindow(page)
    await checkAccess(page, available, work)
  }
  state.revoked = true
  await focusWindow(page)
  await checkAccess(page, false, false)
  await expect(page).toHaveURL(/\/scoped\/reports$/)
  await expect(page.getByText('统计日 ' + period, {exact: true})).toBeVisible()
})

test('F06 | 点击前权限已失效时留在当前报送查询', async ({page}) => {
  const {state} = await setup(page)
  state.available = true
  await focusWindow(page)
  await checkAccess(page, true, false)
  state.available = false
  await button(page, '交给 Data Agent').click()
  await expect(page.getByText('当前账号的智能功能不可用，已保留当前查询。')).toBeVisible()
  await expect(page).toHaveURL(/\/scoped\/reports$/)
  await expect(page.getByText('统计日 ' + period, {exact: true})).toBeVisible()
  await checkAccess(page, false, false)
})

for (const [status, scenario] of [[404, '撤回'], [403, '撤权'], ['changed', '换版']] as const) {
  test('F01 | 经来源表查影响时重新校验原始统计日，阻止引用已' + scenario + '的表项', async ({page}) => {
    const {state, impacts, details, asOf} = await setup(page, true)
    expect(asOf).toBeTruthy()
    await page.getByLabel('统计日期').fill('2026-12-01')
    await page.getByLabel('记录截止时间').fill('2025-01-01T00:00')
    await button(page, '查看来源表').click()
    const impact = button(page, '查看受影响的报送表项')
    await expect(impact).toBeVisible()
    state.origin = status
    const before = details.length
    await impact.click()
    const error = status === 'changed' ? '来源表项已变更，请重新检索当期版本。' : '当前授权或表项状态已变化，请刷新后重新检索。'
    await expect(page.getByText(error)).toBeVisible()
    expect(details.length).toBeGreaterThan(before)
    expect(details[before].get('period')).toBe(period)
    expect(details[before].get('asOf')).toBe(asOf)
    expect(impacts).toHaveLength(0)
    await expect(button(page, '查看 M01 · LOAN')).toHaveCount(0)
  })
}
