import { expect, test } from '@playwright/test'

test('choose a table, clarify fields, review a draft, clear it on revocation', async ({page}) => {
  const source = {
    assetId: 'asset', tableName: 'loans', bizName: '地区贷款表', status: 'ONLINE',
    columns: [{ assetId: 'c', columnName: 'amount', cnName: '金额', dataType: 'INT' }],
  }
  const at = '2026-12-01T10:20:30Z'
  const job = {
    id: 'review', kind: 'extraction', revision: 1, version: 1, status: 'awaiting_input', updatedAt: at,
    attempt: 0, datasetId: 'asset', question: '核对地区金额', fields: [] as string[],
    events: [{seq:1, status:'awaiting_input', at, message:'请补充字段'}],
  }
  const draft = {
    summary: '已核对金额字段', sqlExecuted: false, evidence: ['演练表依据'], differences: [],
    steps: ['检查单位'], mappings: [{name:'金额', field:'amount', type:'INT'}],
  }
  let created = false, revoked = false
  const inputs: { action?:string; version?:number; fields?:string[]; requestKey:string }[] = []
  await page.route('**/api/v1/**', route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    const body = req.postData() ? req.postDataJSON() : null
    const ok = (data:unknown) => route.fulfill({json:{code:'OK',data,nextOffset:null}})
    if (path.endsWith('/auth/me')) return ok({role:'SCOPED',scopedPilot:true,mustChangePassword:false})
    if (path.endsWith('/permissions')) return ok({tenantId:'a',grants:[]})
    if (path.endsWith('/datasets')) return ok([source])
    if (path.endsWith('/datasets/asset')) return ok(source)
    if (path.endsWith('/guidance/status')) return ok({work:true,available:false})
    if (path.endsWith('/guidance')) return ok([])
    if (revoked) return route.fulfill({status:403})
    if (path.endsWith('/work')) {
      if (!body) return ok(created ? [job] : [])
      inputs.push(body)
      created = true
      return ok(job)
    }
    if (path.endsWith('/work/review/decisions')) {
      inputs.push(body)
      if (body.action==='revise') {
        Object.assign(job,{status:'queued',version:2,revision:2,fields:body.fields})
        return ok(job)
      }
      Object.assign(job,{status:'completed',version:5})
      return ok({...job,result:draft})
    }
    if (path.endsWith('/work/review')) {
      if (job.status==='queued') Object.assign(job,{status:'awaiting_review',version:4,attempt:1})
      return ok({...job,result:draft})
    }
    return route.fulfill({status:404})
  })
  await page.goto('/scoped/assets')
  const click = (name:string) => page.getByRole('button',{name,exact:true}).click()
  await click('Data Agent')
  await page.getByLabel('任务名称').fill(job.question)
  await page.locator('#work-source').click()
  await page.getByRole('option',{name:/地区贷款表/}).click()
  await click('提交任务')
  await page.getByText('最多选择 32 个字段').click()
  await page.getByRole('option',{name:/amount/}).click()
  await page.keyboard.press('Escape')
  await click('提交修订')
  await expect(page.getByText('演练表依据')).toBeVisible({timeout:8000})
  await click('确认已复核')
  await expect(page.locator('.work .dc-chip')).toHaveText('已复核')
  expect(inputs.map(x => [x.action,x.version,x.fields])).toEqual([
    [undefined,undefined,[]], ['revise',1,['amount']], ['approve',4,undefined],
  ])
  expect(new Set(inputs.map(x=>x.requestKey)).size).toEqual(3)
  revoked=true
  await click('刷新')
  await expect(page.getByText(/需要同一部门/)).toBeVisible()
  await expect(page.getByText('演练表依据')).toHaveCount(0)
})
