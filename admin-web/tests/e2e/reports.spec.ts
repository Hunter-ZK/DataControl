import { test, expect, type Page } from '@playwright/test'

async function setup(page: Page, role: 'review'|'author'|'publish') {
  const userId = { author:1, review:2, publish:3 }[role]
  const item = {
    departmentId:'d', topic:'专题', itemId:'i', versionId:'v', version:2, revision:4, reportCode:'M01',
    reportName:'某月报', formVersion:'2026', position:'R2', itemCode:'LOAN', name:'表项甲', geography:'归属地',
    unit:'元', grain:'月', definition:'汇总金额', aggregation:'加总', datasetId:'A', columnName:'balance',
    tableName:'test.loan', sourceTitle:'合成制度', sourceClause:'第八条', authorId:1, validFrom:'2026-01-01',
    status:role==='review'?'PENDING_REVIEW':'PUBLISHED', changes:{ geography:['旧归属地','新归属地'] },
  }
  const ticket = { id:'ticket', name:'表项甲', period:'2026-11-30', reason:'核对制度', itemId:'i', versionId:'old', revision:1, status:'OPEN' }
  const posts: any[] = []
  await page.route('**/api/v1/**', route => {
    const req = route.request(), { pathname:path } = new URL(req.url())
    const ok = (data:unknown) => route.fulfill({json:{code:'OK',data,total:Array.isArray(data)?data.length:undefined,nextOffset:null}})
    if (path.endsWith('/auth/me')) return ok({id:userId, role:'SCOPED', scopedPilot:true, username:role, orgManage:false,knowledgeManage:true})
    if (path.endsWith('/knowledge/context')) return ok({userId,departments:[{id:'d',name:'合成部门',actions:[role]}]})
    if (path.endsWith('/knowledge/rules')) return ok([])
    if (path.endsWith('/knowledge/assets')) return ok([{id:'A',name:'合成表',tableName:'test.loan'}])
    if (path.endsWith('/reports/columns')) return ok([{columnName:'balance',cnName:'余额'}])
    if (req.method()==='POST') {
      const body = req.postDataJSON()
      posts.push(body)
      if (path.endsWith('/versions')) Object.assign(item,body,{status:'DRAFT'})
      if (body.action==='approve') item.status='APPROVED'
      if (path.endsWith('/resolve')) ticket.status='RESOLVED'
      return ok(item)
    }
    if (path.endsWith('/reports/versions')) return ok([item])
    if (path.endsWith('/reports/issues')) return ok([ticket])
    if (path.endsWith('/admin/organization/reports/items/i')) return ok(item)
    if (path.endsWith('/decisions')) return ok([{actorId:1,revision:2,action:'submit',recordedAt:'2026-10-01T00:00:00Z'}])
    return route.fulfill({ status:404 })
  })
  await page.goto('/')
  const click = (name:string) => page.getByRole('button',{name,exact:true}).click()
  await click('报送口径')
  return { click, posts }
}

test('independent review shows field changes, requires a note and records revision', async ({page}) => {
  const {click,posts} = await setup(page,'review')
  await click('查看版本')
  await expect(page.getByRole('button',{name:'新增报送表项'})).toHaveCount(0)
  await expect(page.getByText('旧归属地')).toBeVisible()
  await expect(page.getByRole('button',{name:'审核通过'})).toBeDisabled()
  await page.getByPlaceholder('审核意见（至少 5 字）').fill('已核对原文与依据')
  await click('审核通过')
  await click('确认')
  await expect(page.getByText('待发布',{exact:true})).toBeVisible()
  expect(posts).toEqual([{action:'approve',revision:4,note:'已核对原文与依据'}])
  await click('查看版本')
  await expect(page.getByRole('button',{name:'发布',exact:true})).toHaveCount(0)
  await expect(page.getByRole('button',{name:'退回',exact:true})).toBeVisible()
})

test('author revises a published item and sends a draft with bound source column', async ({page}) => {
  const {click,posts} = await setup(page,'author')
  await click('查看版本')
  await click('编制新版本')
  await page.getByLabel('生效日期').fill('2026-10-01')
  await page.getByLabel('指标定义').fill('合成样例的修订定义')
  await click('保存口径草稿')
  await expect(page.getByText('口径草稿已保存')).toBeVisible()
  expect(posts[0]).toMatchObject({ baseVersionId:'v', columnName:'balance', departmentId:'d', validFrom:'2026-10-01',definition:'合成样例的修订定义' })
  await click('送审')
  await click('确认')
  await expect(page.getByText('操作完成，已刷新列表。')).toBeVisible()
  await expect.poll(() => posts[1]).toEqual({action:'submit',revision:4,note:''})
})

test('publisher resolves an issue using the published replacement for the same period',async ({page}) => {
  const {click,posts} = await setup(page,'publish')
  await click('纠错工单')
  await click('查看工单')
  await page.getByPlaceholder('解决说明（至少 5 字）').fill('已经发布修订版本')
  await click('确认解决')
  await click('确认')
  await expect(page.getByText('已解决',{exact:true})).toBeVisible()
  expect(posts[0]).toEqual({versionId:'v',revision:1,resolution:'已经发布修订版本'})
})
