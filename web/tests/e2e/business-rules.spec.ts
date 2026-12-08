import { expect, test } from '@playwright/test'

test('admin edits linked rules, reviews, publishes and preserves the prior version', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('datacontrol_token','fixture-token')
    localStorage.setItem('datacontrol_user',JSON.stringify({id:11,username:'tester',role:'ADMIN'}))
  })
  type Rule = {
    id: number; ruleCode: string; ruleName: string; ruleType: string; version: number
    content: string; keywords: string; scope: string; sourceRef: string; ownerDept: string
    status: string; links: {assetType: string; assetId: string}[]; reviewNote: string|null
    reviewedBy: number|null; publishedBy: number|null; publishedAt: string|null
  }
  const versions: Rule[] = []
  await page.route('**/api/v1/admin/agent/runs**', route => route.fulfill({json:{code:'OK',data:[]}}))
  await page.route('**/api/v1/admin/agent/config**', route => route.fulfill({json:{code:'OK',data:{files:[],limitations:[],captureEnabled:false}}}))
  await page.route('**/api/v1/admin/metadata/overview**', route => route.fulfill({json:{code:'OK',data:{counts:{},quality:{}}}}))
  await page.route('**/api/v1/search?**', route => route.fulfill({json:{code:'OK',data:{
    items:[{assetId:'DS_TEST',assetType:'TABLE',title:'合成贷款表',technicalName:'demo.loan'}],
    total:1,facets:{assetTypes:{TABLE:1},layers:{},catalogs:{},statuses:{}}
  }}}))
  await page.route(/\/api\/v1\/admin\/business-rules(?:[/?]|$)/, async route => {
    const path = new URL(route.request().url()).pathname
    const method = route.request().method()
    const latest = versions[0]
    let data: unknown
    if(method==='GET'){
      data=path.endsWith('/business-rules')?{items:latest?[latest]:[],total:latest?1:0}:{latestVersion:latest?.version,versions}
    }else if(path.endsWith('/business-rules')){
      const body=route.request().postDataJSON()
      expect(body.links).toEqual([{asset_type:'TABLE',asset_id:'DS_TEST'}])
      versions.unshift({
        id:1,ruleCode:body.rule_code,ruleName:body.rule_name,ruleType:body.rule_type,version:1,
        content:body.content,keywords:body.keywords,scope:body.scope_desc,sourceRef:body.source_ref,
        ownerDept:body.owner_dept,status:'DRAFT',links:body.links.map((x:{asset_type:string;asset_id:string})=>({assetType:x.asset_type,assetId:x.asset_id})),
        reviewNote:null,reviewedBy:null,publishedBy:null,publishedAt:null,
      })
      data=versions[0]
    }else if(path.endsWith('/submit-review')){
      expect(latest?.status).toBe('DRAFT');latest!.status='PENDING_REVIEW';data=latest
    }else if(path.endsWith('/review')){
      expect(latest?.status).toBe('PENDING_REVIEW');latest!.status='APPROVED';latest!.reviewNote=route.request().postDataJSON().review_note;data=latest
    }else if(path.endsWith('/publish')){
      expect(latest?.status).toBe('APPROVED');latest!.status='PUBLISHED';data=latest
    }else if(path.endsWith('/draft') && method==='POST'){
      expect(latest?.status).toBe('PUBLISHED')
      versions.unshift({...latest!,id:2,version:2,status:'DRAFT',reviewNote:null})
      data=versions[0]
    }else{throw new Error('Unexpected rule request: '+method+' '+path)}
    await route.fulfill({json:{code:'OK',data}})
  })
  await page.goto('/admin')
  await page.getByRole('button',{name:'业务规则',exact:true}).click()
  await page.getByLabel('规则编码').fill('RULE_UI_TEST')
  await page.getByLabel('规则名称').fill('合成规则')
  await page.getByLabel('规则内容').fill('仅用于合成测试的统计口径规则。')
  await page.getByPlaceholder('表、字段、指标、码表等').fill('贷款')
  await page.getByRole('button',{name:'检索资产',exact:true}).click()
  await page.getByRole('button',{name:/合成贷款表/}).click()
  await page.getByRole('button',{name:'保存草稿',exact:true}).click()
  await expect(page.getByRole('button',{name:'提交审核',exact:true})).toBeEnabled()
  await page.getByRole('button',{name:'提交审核',exact:true}).click()
  await page.getByLabel('审核说明').fill('已核对合成测试规则的内容和关联资产。')
  await page.getByRole('button',{name:'审核通过',exact:true}).click()
  await page.getByRole('button',{name:'正式发布',exact:true}).click()
  await page.getByRole('button',{name:'创建新版本',exact:true}).click()
  await expect(page.getByRole('button',{name:/v1 · 已发布/})).toBeVisible()
  await page.getByRole('button',{name:/v1 · 已发布/}).click()
  await expect(page.getByLabel('规则内容')).toBeDisabled()
  await expect(page.getByRole('button',{name:'正式发布',exact:true})).toHaveCount(0)
})
