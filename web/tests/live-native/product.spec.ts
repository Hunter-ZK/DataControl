import { test, expect as baseExpect, type Page } from '@playwright/test'

const expect = baseExpect.configure({timeout: 15000})
const button = (actor:Page, name:string) => actor.getByRole('button',{name,exact:true})
const version = (actor:Page, number:number) =>
  actor.locator('.reports tr').filter({hasText:'M01 · LOAN · v'+number})

async function confirm(actor:Page, action:string) {
  await button(actor, action).click()
  await button(actor, '确认').click()
  await expect(actor.getByText('操作完成，已刷新列表。')).toBeVisible()
}

async function reports(actor:Page, username:string) {
  await login(actor,username)
  // Wait for the department and first rules page. Switching before that
  // request completes is ignored by the admin panel.
  await expect(actor.getByText('暂无规则',{exact:true})).toBeVisible()
  await expect(button(actor,'刷新')).toBeEnabled()
  await button(actor,'报送口径').click()
  await expect(button(actor,'报送口径')).toHaveAttribute('aria-pressed','true')
  await expect(button(actor,'版本管理')).toBeVisible()
}

async function login(page: Page, username='reader') {
  const password = process.env.NATIVE_REVIEW_PASSWORD
  if (!password) throw new Error('Run with scripts/verify_native_phase1.py --portal')
  const admin=username!=='reader'
  await page.goto(admin ? 'http://127.0.0.1:5174/login' : '/login')
  await page.getByLabel('用户名').fill(username)
  await page.getByLabel('密码', {exact:true}).fill(password)
  await button(page, admin?'登录管理端':'登录').click()
  await expect(page).toHaveURL(admin ? 'http://127.0.0.1:5174/' : 'http://127.0.0.1:5173/scoped')
}

test('independent correction of a published report invalidates the prior answer and reviewed draft', async ({page,browser}) => {
  test.setTimeout(150000)
  page.setDefaultTimeout(15000)
  const click=(name:string)=>button(page,name).click()
  await login(page)
  await page.locator('.recent-panel').getByRole('button',{name:'全部表项'}).click()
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
  await click('起草字段定位草案')
  await expect(page.getByText(/已关联报送表项/)).toBeVisible()
  const created = page.waitForResponse(r => r.request().method()==='POST' && r.url().endsWith('/scoped/work'))
  await click('提交任务')
  const taskId = (await (await created).json()).data.id
  await expect(page.getByRole('heading',{name:'字段映射'})).toBeVisible({timeout:15000})
  await expect(page.getByRole('cell',{name:'client_region'})).toBeVisible()
  await click('确认字段定位已复核')
  await expect(page.locator('.work .dc-chip')).toHaveText('字段定位已复核')
  await click('口径问答')
  await click('清空本次问答')
  await expect(page.getByLabel('取消绑定表项')).toHaveCount(0)
  await expect(page.getByLabel('统计日期')).toHaveValue('2026-11-30')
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
  const oldComparison = page.getByRole('button',{name:/比较统计口径 · 2026-11-30/})
  await expect(oldComparison).toBeVisible()

  // Separate contexts prevent one login cookie from replacing another actor's session.
  const [reviewer, author, publisher] = await Promise.all([browser.newPage(), browser.newPage(), browser.newPage()])
  const admins = [reviewer,author,publisher]
  for (const actor of admins) actor.setDefaultTimeout(15000)
  const geography = '客户登记所在地'
  const clause = '第2条（修订）以客户登记所在地作为地区归属。'
  const decision = '已核对十一月的修订条款及实现字段'
  const resolution = '已发布十一月修订版，并更新地区归属说明'
  const checkWork = async () => {
    const response = await page.request.get('/api/v1/scoped/work/'+taskId)
    expect(response.status()).toBe(200)
    return (await response.json()).data
  }
  try {
    await reports(reviewer,'reviewer')
    await button(reviewer,'纠错工单').click()
    await expect(reviewer.getByText(/请核对合成十一月地区归属/).first()).toBeVisible()

    await test.step('编制人沿用 M01 的稳定编号，同日起草修订版', async () => {
      await reports(author,'author')
      await expect(version(author,2)).toContainText('2026-11-01')
      await version(author,2).getByRole('button',{name:'查看版本'}).click()
      await button(author,'编制新版本').click()
      await author.getByLabel('生效日期').fill('2026-11-01')
      await author.getByLabel('指标定义').fill('按客户登记所在地汇总各地区期末贷款余额。')
      await author.getByLabel('地区归属').fill(geography)
      await author.getByLabel('条款和定位').fill(clause)
      await expect(author.getByLabel('来源字段')).toHaveValue('client_region')
      await button(author,'保存口径草稿').click()
      await expect(version(author,3)).toContainText('草稿')
      await confirm(author,'送审')
      await expect(version(author,3)).toContainText('待审核')
    })

    await test.step('审核人核对修改前后的值，未发布草稿不影响现行依据', async () => {
      await button(reviewer,'版本管理').click()
      await version(reviewer,3).getByRole('button',{name:'查看版本'}).click()
      const change = reviewer.getByRole('row').filter({hasText:'归属口径'})
      await expect(change.getByRole('cell',{name:'客户所在地',exact:true})).toBeVisible()
      await expect(change.getByRole('cell',{name:geography,exact:true})).toBeVisible()
      await expect(button(reviewer,'审核通过')).toBeDisabled()
      await reviewer.getByPlaceholder('审核意见（至少 5 字）').fill(decision)
      await confirm(reviewer,'审核通过')
      await expect(version(reviewer,3)).toContainText('待发布')
      await expect(version(reviewer,2)).toContainText('已发布')
      const current = await checkWork()
      expect(current.status).toBe('completed')
      expect(current.result.sqlExecuted).toBe(false)
    })

    await test.step('发布人替代旧版本并使用覆盖工单统计日的新版本结单', async () => {
      await reports(publisher,'publisher')
      await version(publisher,3).getByRole('button',{name:'查看版本'}).click()
      await expect(publisher.getByText(new RegExp(decision))).toBeVisible()
      await confirm(publisher,'发布')
      await expect(version(publisher,3)).toContainText('已发布')
      await expect(version(publisher,2)).toContainText('已替代')
      await button(publisher,'纠错工单').click()
      await button(publisher,'查看工单').click()
      await expect(publisher.getByRole('heading',{name:/LOAN · v3/})).toBeVisible()
      await expect(publisher.getByText(clause,{exact:true})).toBeVisible()
      await publisher.getByPlaceholder('解决说明（至少 5 字）').fill(resolution)
      await confirm(publisher,'确认解决')
      await expect(publisher.getByText('已更正',{exact:true})).toBeVisible()
    })

    await test.step('原用户重放旧问答和成果均需重验，门户可追溯新口径', async () => {
      const replay = page.waitForResponse(r => r.request().method()==='GET'
        && /\/scoped\/guidance\/[0-9a-f-]+$/.test(r.url()))
      await oldComparison.click()
      expect((await replay).status()).toBe(409)
      await expect(page.getByText('适用版本已变化，原答案已失效。')).toBeVisible()
      await expect(page.getByRole('heading',{name:'两项不能直接合并或替代。'})).toHaveCount(0)
      expect(await checkWork()).toMatchObject({status:'stale',result:null,fields:[]})
      await click('任务与成果')
      await page.getByRole('button',{name:/原任务依据已变化/}).click()
      await expect(page.locator('.work .dc-chip')).toHaveText('需重新核对')
      await expect(page.getByRole('heading',{name:'字段映射'})).toHaveCount(0)
      await click('首页')
      await expect(page.getByText(new RegExp(resolution)).first()).toBeVisible()
      await click('复核当期口径')
      await expect(page.getByText(clause,{exact:true})).toBeVisible()
      await expect(page.getByRole('heading',{name:/LOAN · v3/})).toBeVisible()
      await click('交给 Data Agent')
      await expect(page.getByText(/M01 · LOAN · 地区贷款余额 · v3/)).toBeVisible()
      await expect(page.getByText(/source0.client_region · 客户登记所在地/)).toBeVisible()
    })
  } finally { await Promise.all(admins.map(actor=>actor.close())) }
})
