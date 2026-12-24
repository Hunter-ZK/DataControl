import { test, expect } from '@playwright/test'

test('real Portal sign-in, scoped field lookup, paging, detail and withdrawal of session', async ({ page }) => {
  const password = process.env.NATIVE_REVIEW_PASSWORD
  if (!password) throw new Error('Start this test through scripts/verify_native_phase1.py')
  await page.goto('/login')
  await page.getByLabel('用户名').fill('reader')
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(/\/scoped$/)
  const search = page.getByPlaceholder('检索表名、字段名或中文名称')
  await search.fill('地区代码')
  await search.press('Enter')
  await expect(page.getByText(/匹配 100 张授权表/)).toBeVisible()
  await expect(page.getByText('org_region', { exact: true }).first()).toBeVisible()
  await page.getByRole('button', { name: '下一页' }).click()
  await expect(page.getByRole('button', { name: '地区贷款 051' })).toBeVisible()
  await page.getByRole('button', { name: '上一页' }).click()
  await page.getByRole('button', { name: '地区贷款 001' }).click()
  await expect(page.getByRole('heading', { name: '地区贷款 001' })).toBeVisible()
  await expect(page.getByText('rate%growth', { exact: true })).toBeVisible()
  for (const id of ['hidden-101', 'hidden-111']) {
    const response = await page.request.get('/api/v1/scoped/datasets/' + id)
    expect(response.status()).toBe(404)
  }
  await expect(page.getByRole('heading', { name: '地区贷款 001' })).toBeInViewport()
  await page.getByRole('button', { name: '返回检索结果' }).click()
  await expect(search).toBeInViewport()
  await expect(search).toHaveValue('地区代码')
  if (process.env.NATIVE_REVIEW_PAUSE === '1') await page.pause()
  await page.getByRole('button', { name: '退出登录' }).click()
  await expect(page).toHaveURL(/\/login/)
  expect((await page.request.get('/api/v1/scoped/datasets')).status()).toBe(401)
})
