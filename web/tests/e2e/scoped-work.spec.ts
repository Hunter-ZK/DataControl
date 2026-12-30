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
    summary: '已核对金额字段', reviewScope: 'fields_only', sqlExecuted: false, evidence: ['演练表依据'], differences: [],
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
  await page.getByRole('navigation',{name:'主导航'}).getByRole('link',{name:'任务与成果'}).click()
  await expect(page).toHaveURL(/\/scoped\/work$/)
  await click('新建任务')
  await page.getByLabel('任务名称').fill(job.question)
  await page.locator('#work-source').click()
  await page.getByRole('option',{name:/地区贷款表/}).click()
  await click('提交任务')
  await page.getByText('最多选择 32 个字段').click()
  await page.getByRole('option',{name:/amount/}).click()
  await page.keyboard.press('Escape')
  await click('提交修订')
  await expect(page.getByText('演练表依据')).toBeVisible({timeout:8000})
  await expect(page.getByRole('region',{name:'取数缺项'})).toContainText('度量、日期、单位、过滤、去重、汇总与空值')
  const exportResult = page.getByRole('button',{name:'重验并导出成果'})
  await expect(exportResult).toHaveCount(0)
  await click('确认字段定位已复核')
  await expect(page.locator('.work .dc-chip')).toHaveText('字段定位已复核')
  expect(inputs.map(x => [x.action,x.version,x.fields])).toEqual([
    [undefined,undefined,[]], ['revise',1,['amount']], ['approve',4,undefined],
  ])
  expect(new Set(inputs.map(x=>x.requestKey)).size).toEqual(3)
  await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{
    value:{writeText:async(s:string)=>{document.body.dataset.copied=s}},
  }))
  const done = page.waitForRequest(request=>{
    const url = new URL(request.url())
    return url.pathname.endsWith('/work') && url.searchParams.get('bucket')==='done'
  })
  await click('成果')
  await done
  await page.getByRole('button',{name:/核对地区金额.*字段定位已复核/}).click()
  await click('复制核对结果')
  await expect(page.locator('body')).toHaveAttribute('data-copied',/字段定位核对单 · 本人已复核[\s\S]*第 2 版[\s\S]*未执行 SQL[\s\S]*amount · 金额 · INT[\s\S]*度量、日期、单位、过滤[\s\S]*演练表依据/)
  const download=page.waitForEvent('download')
  const recheck=page.waitForResponse(r=>r.url().endsWith('/work/review'))
  await exportResult.click()
  expect((await recheck).ok()).toBeTruthy()
  expect((await download).suggestedFilename()).toBe('字段定位_核对单_review_v2.txt')
  revoked=true
  await click('刷新')
  await expect(page.getByText(/需要同一部门/)).toBeVisible()
  await expect(page.getByText('演练表依据')).toHaveCount(0)
  await expect(exportResult).toHaveCount(0)
})

test('stale task can be cancelled without restoring its fields or evidence', async ({page})=>{
  const row={id:'old',status:'stale',version:4,kind:'extraction',question:'原任务依据已变化',fields:[],
    canCancel:true,events:[],updatedAt:'2026-09-30T12:00:00Z',error:'依据变化',result:null}
  await page.route('**/api/v1/**',route=>{
    const req=route.request()
    const path=new URL(req.url()).pathname
    const ok=(data:unknown)=>route.fulfill({json:{code:'OK',data}})
    if(path.endsWith('/auth/me'))return ok({role:'SCOPED',scopedPilot:true,mustChangePassword:false})
    if(path.endsWith('/guidance/status'))return ok({work:true,available:false})
    if(path.endsWith('/work'))return ok([row])
    if(path.endsWith('/work/old/decisions')){
      expect(req.postDataJSON()).toMatchObject({action:'cancel',version:4})
      Object.assign(row,{canCancel:false,status:'cancelled',version:5,error:null})
      return ok(row)
    }
    if(path.endsWith('/work/old'))return ok(row)
    return ok([])
  })
  await page.goto('/scoped/agent')
  await page.getByRole('button',{name:/原任务依据已变化/}).click()
  const cancel=page.getByRole('button',{name:'取消任务'})
  await cancel.click()
  await expect(page.locator('.work .dc-chip')).toHaveText('已取消')
  await expect(cancel).toHaveCount(0)
  await expect(page.getByRole('button',{name:'复制核对结果'})).toHaveCount(0)
})
