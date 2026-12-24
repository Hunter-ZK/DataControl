import { test, expect as base } from '@playwright/test'

const expect=base.configure({timeout:15000})
test('F01 | 两条影响路径保留已查询的日期、版本、字段与历史限制', async ({page})=>{
  test.setTimeout(100000)
  const click=(name:string)=>page.getByRole('button',{name,exact:true}).click({timeout:15000})
  await page.goto('/login')
  await page.getByLabel('用户名').fill('reader')
  await page.getByLabel('密码',{exact:true}).fill(process.env.NATIVE_REVIEW_PASSWORD!)
  await click('登录')
  await expect(page.locator('.atlas-home')).toBeVisible()
  for (const [period, version, field, historical] of [
    ['2026-09-30',1,'org_region',false],['2026-11-30',2,'client_region',false],
    ['2026-09-30',1,'org_region',true],
  ] as const){
    const until='2026-10-01T12:15'
    const results=[]
    for(const viaTable of [false,true]){
      await page.goto('/scoped/reports')
      const date=page.getByLabel('统计日期')
      await date.fill(period)
      if(historical){
        await page.getByLabel('按当时已知的资料回看').check()
        await page.getByLabel('记录截止时间').fill(until)
      }
      const query=page.waitForResponse(res=>res.url().includes('/scoped/reports/items?')&&new URL(res.url()).searchParams.get('period')===period)
      await click('查询表项')
      const asOf=new URL((await query).url()).searchParams.get('asOf')
      await click('查看 M01 · LOAN')
      await date.fill('2026-12-01') // never submitted
      if(historical)await page.getByLabel('记录截止时间').fill('2025-01-01T00:00')
      if(viaTable)await click('查看来源表')
      const reached=page.waitForResponse(res=>res.url().includes('/scoped/reports/items?')&&new URL(res.url()).searchParams.has('datasetId'),{timeout:10000})
      await click(viaTable?'查看受影响的报送表项':'查看影响')
      const response=await reached
      const params=new URL(response.url()).searchParams
      const row=(await response.json()).data.find((x:any)=>x.reportCode==='M01')
      const observed={period:params.get('period'),asOf:params.get('asOf'),dataset:params.get('datasetId'),version:row?.version,field:row?.columnName}
      console.log(viaTable?'via source':'direct',JSON.stringify(observed))
      results.push(observed)
      expect.soft(observed).toEqual({period,asOf,dataset:'visible-000',version,field})
      expect.soft(await date.inputValue()).toBe(period)
      await click('查看 M01 · LOAN')
      await expect(page.getByText('统计日 '+String(observed.period),{exact:true})).toBeVisible()
      if(historical){
        await expect(page.getByLabel('记录截止时间')).toHaveValue(until)
        for(const name of ['提交纠错','核验并复制引用','交给 Data Agent'])
          await expect(page.getByRole('button',{name})).toHaveCount(0)
      }
    }
    expect.soft(results[0]).toEqual(results[1])
  }
})
