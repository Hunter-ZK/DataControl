import {test, expect} from '@playwright/test'

test('clarification preserves context and retries only one lost receipt', async ({page})=>{
  const requests: {requestKey:string,revision:number,itemId:string}[]=[]
  const choices=['M01','Q01'].map((code,i)=>({
    itemId:code, reportCode:code, reportName:'地区贷款'+(i?'季报':'月报'), name:'地区贷款余额', position:'B12',
    geography:'机构所在地', version:1, validFrom:'2026-01-01',validTo:'2026-11-01',
  }))
  const run={id:'first',revision:1,label:'核对取数字段',period:'2026-09-30',rightPeriod:'2026-09-30',
    state:'clarify',summary:'请选择报送依据',choices,evidence:[],dimensions:[],notes:[],related:[]}
  await page.route('**/api/v1/**',async route=>{
    const req=route.request()
    const path=new URL(req.url()).pathname
    const ok=(data:unknown)=>route.fulfill({json:{code:'OK',data}})
    if(path.endsWith('/auth/me'))return ok({role:'SCOPED',scopedPilot:true,mustChangePassword:false})
    if(path.endsWith('/guidance/status'))return ok({available:true,work:false})
    if(path.endsWith('/guidance'))return ok(req.method()==='POST'?run:[])
    if(path.endsWith('/first/decisions')){
      requests.push(req.postDataJSON())
      if(requests.length===1)return route.abort('failed')
      return ok({...run,revision:2,state:'ready',summary:'已核对本期来源字段',choices:[],evidence:[
        {...choices[0],tableName:'loans',columnName:'org_region',sourceTitle:'合成制度',sourceClause:'第一条'}
      ]})
    }
    return ok([])
  })
  await page.goto('/scoped/agent')
  await page.getByLabel('统计日期').fill(run.period)
  await page.getByLabel('问题或表项名称').fill('地区贷款余额的来源表是哪个')
  await page.getByRole('button',{name:'核对依据'}).click()
  await page.getByRole('button',{name:/M01 .* B12 .*2026-11-01 前/}).click()
  await expect(page.getByText(/loans.org_region/)).toBeVisible()
  await expect(page.getByText(/合成制度.*第一条/)).toBeVisible()
  expect(requests).toHaveLength(2)
  expect(requests[1]).toEqual(requests[0])
  expect(requests[0]).toMatchObject({itemId:'M01',revision:1})
})
