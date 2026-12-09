import { expect, test } from '@playwright/test'

test('extraction task workspace creates a task, shows stages and blocks incomplete approval', async ({page}) => {
  await page.addInitScript(() => {
    localStorage.setItem('datacontrol_token','fixture-token')
    localStorage.setItem('datacontrol_user',JSON.stringify({id:11,username:'tester'}))
  })
  await page.route('**/api/v1/agent/status**', route => route.fulfill({json:{code:'OK',data:{
    ready:true,mode:'test',source:'fixture',provider:'test',model:'test',gatewayUrl:'',sqlExecutionEnabled:false
  }}}))
  await page.route('**/api/v1/agent/conversations', route=>route.fulfill({json:{code:'OK',data:[]}}))
  const fixture = {
    id:'c14a71f1-343e-49bc-85e7-ff153d8e0123',question:'合成客户规模统计',taskType:'extraction',
    planRevision:1,status:'waiting_review',version:3,attempt:1,maxAttempts:3,
    productionExecution:false,createdAt:'2026-12-09T00:00:00Z',updatedAt:'2026-12-09T00:00:00Z',
    plan:{id:'extraction-v1',stages:[
      {id:'scope',title:'需求与资产定位',status:'saved',dependsOn:[],result:{answer:'合成来源草案'}},
      {id:'design',title:'统计方案与字段映射',status:'pending',dependsOn:['scope']},
      {id:'delivery',title:'SQL与勾稽验证',status:'pending',dependsOn:['scope','design']},
    ]},
    artifacts:[{id:'a1',attempt:1,sha256:'abc123',result:{answer:'需要修订统计方案',
      deliverable:{planId:'extraction-v1',planRevision:1,lastStage:'design',sections:[],
        validation:{complete:false,issues:['missing_stage:design'],businessCorrectness:'manual_review_required',productionExecution:false}}}}],
    decisions:[],
  }
  let created=false
  await page.route(/\/api\/v1\/agent\/tasks(?:[/?]|$)/,async route=>{
    const request=route.request()
    if(request.method()==='POST'){
      const body=request.postDataJSON()
      expect(body.taskType).toBe('extraction')
      expect(body.question).toBe(fixture.question)
      expect(body.requestKey).toBeTruthy()
      created=true
      await route.fulfill({json:{code:'OK',data:fixture}})
      return
    }
    const detail=new URL(request.url()).pathname.endsWith(fixture.id)
    await route.fulfill({json:{code:'OK',data:detail?fixture:created?[fixture]:[]}})
  })
  await page.goto('/agent')
  await page.getByRole('button',{name:'业务任务',exact:true}).click()
  const dialog=page.getByRole('dialog',{name:'业务任务'})
  await dialog.getByPlaceholder('描述需要完成的数据提取或数仓开发任务').fill(fixture.question)
  await dialog.getByRole('button',{name:'加入队列'}).click()
  await expect(dialog.getByText('阶段计划 · 修订 1')).toBeVisible()
  await expect(dialog.getByText('成果已保存',{exact:true})).toBeVisible()
  await dialog.getByText('查看已保存阶段成果',{exact:true}).click()
  await expect(dialog.getByText('合成来源草案',{exact:true})).toBeVisible()
  await dialog.getByPlaceholder('填写确认口径、审核理由、修订要求或取消原因').fill('补齐统计方案')
  await expect(dialog.getByRole('button',{name:'人工审核通过'})).toBeDisabled()
  await expect(dialog.getByRole('button',{name:'退回修订'})).toBeEnabled()
})
