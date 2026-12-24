import { test, expect, type Page } from '@playwright/test'

async function login(page: Page, username='reader') {
  const password = process.env.NATIVE_REVIEW_PASSWORD
  if (!password) throw new Error('Run with scripts/verify_native_phase1.py --portal')
  const admin=username!=='reader'
  await page.goto(admin ? 'http://127.0.0.1:5174/login' : '/login')
  await page.getByLabel('用户名').fill(username)
  await page.getByLabel('密码', {exact:true}).fill(password)
  await page.getByRole('button',{name:admin?'登录管理端':'登录',exact:true}).click()
}

test('same report evidence from portal to scoped answer, worker and independent admin queue', async ({page,browser}) => {
  const click=(name:string)=>page.getByRole('button',{name,exact:true}).click()
  await login(page)
  await click('报送专题')
  await page.getByLabel('统计日期').fill('2026-11-30')
  await click('查询表项')
  await click('查看 M01 · LOAN')
  await expect(page.getByText(/客户所在地/).first()).toBeVisible()
  await click('提交纠错')
  await page.getByLabel('纠错说明').fill('请核对合成十一月地区归属')
  await click('提交工单')
  await expect(page.getByText(/已登记纠错工单/)).toBeVisible()
  await click('交给 Data Agent')
  await expect(page.getByText('source0.client_region', {exact:false}).first()).toBeVisible()
  await click('起草取数方案')
  await expect(page.getByText(/已关联报送表项/)).toBeVisible()
  await click('提交任务')
  await expect(page.getByRole('heading',{name:'字段映射'})).toBeVisible({timeout:15000})
  await expect(page.getByRole('cell',{name:'client_region'})).toBeVisible()
  await click('确认已复核')
  await expect(page.locator('.work .dc-chip')).toHaveText('已复核')
  await click('口径问答')
  await click('清空当前页面')
  await page.getByLabel('问题或表项名称').fill('地区贷款余额的口径是什么？')
  await click('核对依据')
  await page.getByRole('button',{name:/M01 · 地区贷款月报/}).click()
  await expect(page.getByText(/地区贷款余额按客户所在地/)).toBeVisible()
  await click('继续核对这一项')
  await page.getByLabel('核对内容').selectOption('compare')
  await page.getByLabel('对照日期').fill('2026-09-30')
  await click('核对依据')
  await expect(page.getByRole('heading',{name:'两项不能直接合并或替代。'})).toBeVisible()
  await expect(page.getByRole('cell',{name:'机构所在地',exact:true})).toBeVisible()
  const admin=await browser.newPage()
  try {
    await login(admin,'reviewer')
    await admin.getByRole('button',{name:'报送口径',exact:true}).click()
    await admin.getByRole('button',{name:'纠错工单',exact:true}).click()
    await expect(admin.getByText(/请核对合成十一月地区归属/).first()).toBeVisible()
  } finally { await admin.close() }
})
