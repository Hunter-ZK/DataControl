// Exercise the packaged launcher, not Vite or mocked APIs. Use a disposable DC_DEMO_HOME.
const { chromium, expect } = require('../web/node_modules/@playwright/test')
const fs = require('node:fs')
const path = require('node:path')
async function continueTask(page) {
  const origin = 'http://127.0.0.1:5173'
  const work = origin + '/api/v1/scoped/work'
  const headers = {Origin:origin, 'X-DataControl-Client':'browser'}
  const tasks = (await (await page.request.get(work)).json()).data
  const pending = tasks.find(t=>t.status==='awaiting_input')
  const path = work+'/'+pending.id
  async function decide(task,action,extra={}) {
    const data = {action, requestKey:crypto.randomUUID(), version:task.version, ...extra}
    const res = await page.request.post(path+'/decisions',{headers,data})
    expect(res.status()).toBe(200)
    return (await res.json()).data
  }
  const queued=await decide(pending,'revise',{fields:['stat_date','client_region','mortgage_balance']})
  expect(queued.status).toBe('queued')
  const latest=async()=>(await (await page.request.get(path)).json()).data
  await expect.poll(async()=>(await latest()).status,{timeout:15000}).toBe('awaiting_review')
  const ready=await latest()
  expect(ready.result.sqlExecuted).toBe(false)
  expect((await decide(ready,'approve')).status).toBe('completed')
}
async function main() {
  const home = process.env.DC_DEMO_HOME
  const { token } = JSON.parse(fs.readFileSync(path.join(home, 'running.json'), 'utf-8'))
  if (!home || !path.basename(home).startsWith('dc-kit-')) throw Error('Use only a fresh disposable review profile')
  const browser = await chromium.launch()
  try {
    const context = await browser.newContext({viewport:{width:1350,height:915}})
    const errors=[]
    context.on('page', page=>page.on('pageerror', e=>errors.push(e.message)))
    context.on('response', r=>{if (r.status()>=400) errors.push(r.status()+' '+new URL(r.url()).pathname)})
    const start=await context.newPage()
    await start.goto('http://127.0.0.1:5173/__demo#'+token)
    await expect(start.locator('.atlas-home .atlas-hero')).toBeVisible()
    await expect(start.getByRole('navigation',{name:'主导航'})).toBeVisible()
    await expect(start.locator('body')).not.toContainText('报送验收工作台')
    await expect(start.locator('.atlas-home')).toContainText('184')
    await start.waitForLoadState('networkidle')
    if(process.env.DEMO_CAPTURE) await start.screenshot({path:process.env.DEMO_CAPTURE})
    // Protect the first screen and the actual navigation path, as well as the APIs.
    const hero=start.locator('.atlas-hero')
    const homeSearch=hero.getByRole('search').getByRole('textbox')
    await expect(homeSearch).toBeInViewport()
    const cards=start.locator('.quick-capabilities .capability')
    await expect(cards).toHaveCount(4)
    expect(await cards.evaluateAll(nodes=>new Set(nodes.map(el=>el.offsetTop)).size)).toBe(1)
    const side=await start.locator('.sidebar').boundingBox()
    expect(side.x+side.width).toBeLessThanOrEqual((await hero.boundingBox()).x)
    await homeSearch.fill('绿色贷款')
    await homeSearch.press('Enter')
    await expect(hero.locator('.home-search-results')).toContainText('7 张表')
    await hero.getByRole('button',{name:'关闭检索结果'}).click()
    await start.locator('.overview-panel').getByRole('button',{name:'详情'}).click()
    await expect(start.getByRole('heading',{name:'数据资产概览'})).toBeVisible()
    await expect(start.locator('.dc-stat').first()).toContainText('184')
    await start.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'首页'}).click()
    await expect(homeSearch).toBeVisible()
    await start.setViewportSize({width:390,height:844})
    await expect(start.locator('.mobile-menu')).toBeVisible()
    await expect(homeSearch).toBeInViewport()
    await expect.poll(()=>start.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    await start.setViewportSize({width:1350,height:915})
    await start.keyboard.press('Control+k')
    await start.getByPlaceholder('数据集、指标、字段或标准名称').fill('DWS_GREEN_MONTHLY')
    await start.locator('.command-results button:has(code)').filter({hasText:'DWS_GREEN_MONTHLY'}).first().click()
    const tab=async name=>start.getByRole('tab',{name,exact:true}).click()
    await expect(start.locator('.detail-head h1')).toHaveText('绿色贷款 · 月度汇总')
    await expect(start.locator('.detail-side')).toBeVisible()
    await expect(start.getByRole('tab')).toHaveCount(6)
    if(process.env.DEMO_CAPTURE) await start.screenshot({path:process.env.DEMO_CAPTURE+'.detail.png'})
    await start.getByRole('button',{name:'问这张表',exact:true}).click()
    const consult=start.locator('.consult')
    await expect(consult).toContainText('G01')
    await consult.getByLabel('表内提问').fill('取数字段是什么？')
    await consult.getByRole('button',{name:'核对依据'}).click()
    await expect(consult.locator('article')).toContainText('green_balance')
    await start.keyboard.press('Escape')
    await expect(consult).toBeHidden()
    await tab('字段信息')
    await start.getByRole('button',{name:'green_balance',exact:true}).click()
    await expect(start.locator('.field-profile')).toContainText('DECIMAL')
    await start.keyboard.press('Escape')
    await expect(start.locator('.field-profile')).toBeHidden()
    await start.locator('button.reference-preview').filter({hasText:'DC-CURRENCY'}).last().click()
    await expect(start.locator('.preview-values').first()).toContainText('CNY')
    await start.getByRole('button',{name:'关闭速览'}).click()
    await tab('关系与血缘')
    await expect(start.locator('.relation .chart')).toContainText('上游')
    await expect(start.locator('.relation article').first()).toBeVisible()
    await tab('常用 SQL')
    await expect(start.locator('.sql-list pre')).toContainText('green_balance')
    await tab('变更记录')
    await expect(start.locator('.timeline')).toContainText('元数据登记')
    await tab('调度与运行')
    await expect(start.locator('.schedule-grid')).toContainText('07:00')
    await start.getByRole('button',{name:'收藏',exact:true}).click()
    await expect(start.getByRole('button',{name:'已收藏',exact:true})).toBeVisible()
    await start.getByRole('button',{name:'更多资产操作'}).click()
    const download=start.waitForEvent('download')
    await start.getByText('导出字段字典 CSV',{exact:true}).click()
    expect(fs.readFileSync(await (await download).path(),'utf-8')).toContain('green_balance')
    await start.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'个人中心'}).click()
    await expect(start.locator('.saved')).toContainText('DWS_GREEN_MONTHLY')
    console.log('Full dataset, field drill-down, code values, relations, schedule, export and favorites OK')
    await start.goto('http://127.0.0.1:5173/scoped')
    await start.getByRole('button',{name:'用户菜单'}).click()
    await start.getByRole('menuitem',{name:'切换身份'}).click()
    await expect(start.locator('h1')).toHaveText('切换工作身份')
    async function open(role) {
      const created=context.waitForEvent('page')
      await start.locator('[data-role="'+role+'"]').click()
      const page=await created
      await page.waitForURL(role==='reader' || role==='basic' || role==='analyst' || role==='external'
        ? 'http://127.0.0.1:5173/scoped' : 'http://127.0.0.1:5174/',{timeout:10000})
      await page.waitForLoadState('networkidle')
      return page
    }
    for(const [role,count] of [['reader',0],['basic',0],['analyst',10],['external',10]]) {
      const page=await open(role)
      await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'资产目录',exact:true}).click()
      const search=page.getByPlaceholder('检索表名、字段名或中文名称')
      async function find(q,n) {
        await search.fill(q)
        await search.press('Enter')
        await expect(page.getByText('匹配 '+n+' 张授权表',{exact:false})).toBeVisible()
      }
      await find('hidden-only',count)
      if(role==='reader') {
        await find('绿色贷款',7)
        if(process.env.DEMO_CAPTURE) await page.screenshot({path:process.env.DEMO_CAPTURE+'.catalog.png'})
        await expect(page.getByText('DWS_GREEN_MONTHLY',{exact:true}).first()).toBeVisible()
        await page.getByRole('button',{name:'报送专题',exact:true}).click()
        await page.getByLabel('统计日期').fill('2026-11-30')
        await page.getByPlaceholder('表项、报表、制度或字段').fill('地区贷款余额')
        await page.getByRole('button',{name:'查询表项'}).click()
        await expect(page.getByText(/M01/).first()).toBeVisible()
        await expect(page.getByText(/Q01/).first()).toBeVisible()
        await page.getByRole('button',{name:'Data Agent'}).click()
        await page.getByLabel('统计日期').fill('2026-11-30')
        if(process.env.DEMO_CAPTURE) await page.screenshot({path:process.env.DEMO_CAPTURE+'.agent.png'})
        await page.getByLabel('问题或表项名称').fill('绿色贷款余额的取数字段是什么？')
        await page.getByRole('button',{name:'核对依据',exact:true}).click()
        await expect(page.getByText(/green_balance/).first()).toBeVisible()
        await page.getByRole('button',{name:'任务与成果'}).click()
        await expect(page.getByText(/住房贷款/).first()).toBeVisible()
        if(process.env.DEMO_CAPTURE) await page.screenshot({path:process.env.DEMO_CAPTURE+'.tasks.png'})
        await continueTask(page)
      }
      await page.close()
      console.log('Portal',role,'OK')
    }
    for(const role of ['author','reviewer','publisher','manager','successor','supervisor']) {
      const page=await open(role)
      const heading=await page.locator('h1').first().innerText({timeout:5000})
      if(role==='reviewer' || role==='publisher') {
        await page.getByRole('button',{name:'报送口径'}).click()
        const v2=page.getByRole('row').filter({hasText:'G01 · GREEN · v2'})
        await v2.getByRole('button',{name:'查看版本'}).click({timeout:5000})
        if(role==='reviewer') {
          await page.getByPlaceholder('审核意见（至少 5 字）').fill('确认主分类去重与生效期，批准发布。')
          await page.getByRole('button',{name:'审核通过',exact:true}).click()
        } else {
          await page.getByRole('button',{name:/^发\s*布$/}).click()
        }
        await page.getByRole('button',{name:/^确\s*认$/}).click()
        await expect(v2).toContainText(role==='reviewer'?'待发布':'已发布')
      }
      console.log('Admin',role,heading)
      await page.close()
    }
    expect(errors).toEqual([])
  } finally {
    await browser.close()
  }
}
main().catch(e=>{console.error(e.message.replace(/__demo#[^\s]+/g,'__demo'));process.exitCode=1})
