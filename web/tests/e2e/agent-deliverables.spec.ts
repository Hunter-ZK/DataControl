import { expect, test } from '@playwright/test'

test('long task outputs open in a separate real-results workspace', async ({ page }) => {
  const fixture = {
    id:'chat-ui-artifacts',serverId:'srv-ui-artifacts',title:'DWS 查询方案',
    sessionId:null,modelMode:'deepseek',taskTier:'multi',pinned:false,
    createdAt:1700000000000,updatedAt:1700000000000,
    messages:[
      {role:'user',text:'请生成 DWS 月度汇总 SQL'},
      {role:'assistant',text:'已生成用于人工审核的 SQL 草案，不执行生产任务。',
        sql:"SELECT region_code, SUM(loan_balance) AS balance FROM dw.dws_loan WHERE dt = '${dt}' GROUP BY region_code",
        validationState:'passed',validation:{valid:true,operation:'query',issues:[]},
        evidence:{assets:[{assetId:'DS1',assetType:'TABLE',title:'贷款汇总',technicalName:'dw.dws_loan'}],taskContext:{contextId:'fixture',status:'assembled',tableCount:1,metricCount:1,lineageCount:2,businessRules:[{ruleCode:'RULE_TEST',version:2,name:'地区统计归属规则',matchBasis:'asset_link',sourceRef:'合成制度'}],blockingGaps:[]}},
        events:[{type:'tool_call',callId:'t1',tool:'compile_query'},
          {type:'tool_result',callId:'t1',tool:'compile_query',status:'success'}],
        durationMs:1200,toolCallCount:1},
    ],
  }
  await page.addInitScript((conversation) => {
    localStorage.setItem('datacontrol_token','fixture-token')
    localStorage.setItem('datacontrol_user',JSON.stringify({id:11,username:'tester'}))
    localStorage.setItem('datacontrol_agent_conversations_v1_user_11',JSON.stringify([conversation]))
    localStorage.setItem('datacontrol_agent_active_conversation_v1_user_11',conversation.id)
  },fixture)
  await page.route('**/api/v1/agent/status**',async route=>route.fulfill({json:{code:'OK',data:{
    ready:true,mode:'test',source:'fixture',provider:'test',model:'test',gatewayUrl:'',sqlExecutionEnabled:false
  }}}))
  await page.route('**/api/v1/agent/conversations',async route=>route.fulfill({json:{code:'OK',data:[]}}))
  await page.goto('/agent')
  await expect(page.getByRole('button',{name:/成果工作区/}).first()).toBeVisible()
  await page.getByRole('button',{name:/成果工作区/}).first().click()
  const workspace=page.getByRole('region',{name:'Agent 独立成果工作区'})
  await expect(workspace.getByRole('heading',{name:'任务成果工作区'})).toBeVisible()
  await expect(workspace).toContainText('1 份 SQL')
  await workspace.getByRole('button',{name:'SQL 草案'}).click()
  await expect(workspace).toContainText('SELECT region_code')
  await workspace.getByRole('button',{name:'依据'}).click()
  await expect(workspace).toContainText('贷款汇总')
  await expect(workspace).toContainText('业务上下文')
  await expect(workspace).toContainText('1 张表 · 1 个指标 · 2 条血缘')
  await expect(workspace).toContainText('RULE_TEST v2')
  await workspace.getByRole('button',{name:'任务记录'}).click()
  await expect(workspace).toContainText('编译语义查询')
  await workspace.getByRole('button',{name:'关闭成果工作区'}).click()
  await expect(workspace).toHaveCount(0)
})

test('clarification stays editable on failure and resolves only on a final server result', async ({ page }) => {
  const fixture = {
    id: 'chat-clarify', serverId: 'srv-clarify', title: '澄清测试', modelMode: 'deepseek',
    taskTier: 'standard', createdAt: 1700000000000, updatedAt: 1700000000000,
    messages: [
      { role: 'user', text: '地区口径怎么选？' },
      { role: 'assistant', text: '请确认', clarification: {
        id: 'geography', question: '地区归属', selection_mode: 'single',
        options: [{ id: 'c1', value: 'client', label: '客户所在地', description: '人工示例' }],
      } },
    ],
  }
  await page.addInitScript(row => {
    localStorage.setItem('datacontrol_token', 'fixture-token')
    localStorage.setItem('datacontrol_user', JSON.stringify({ id: 11, username: 'tester' }))
    localStorage.setItem('datacontrol_agent_conversations_v1_user_11', JSON.stringify([row]))
    localStorage.setItem('datacontrol_agent_active_conversation_v1_user_11', row.id)
  }, fixture)
  await page.route('**/api/v1/agent/status**', route => route.fulfill({ json: { code: 'OK', data: { ready: true } } }))
  await page.route('**/api/v1/agent/conversations', route => route.fulfill({ json: { code: 'OK', data: [] } }))
  const requests: string[] = []
  await page.route('**/api/v1/agent/query/stream', route => {
    requests.push(route.request().postDataJSON().question)
    const event = requests.length === 1
      ? { type: 'error', message: '合成失败', code: 'HARNESS_FAILURE', reason: 'failed' }
      : { type: 'result', result: { answer: '合成回答', events: [
          { type: 'tool_call', callId: 'one', tool: 'review_sql' },
          { type: 'tool_result', callId: 'one', tool: 'review_sql', status: 'failed' },
          { type: 'tool_call', callId: 'two', tool: 'get_schema' },
          { type: 'tool_result', callId: 'two', tool: 'get_schema', status: 'unknown' },
      ] } }
    return route.fulfill({ contentType: 'application/x-ndjson', body: JSON.stringify(event) + '\n' })
  })
  await page.goto('/agent')
  const option = page.getByRole('button', { name: /客户所在地/ })
  const confirm = page.getByRole('button', { name: '确认并继续' })
  await option.click()
  await confirm.click()
  await expect(page.getByText(/合成失败/)).toBeVisible()
  await expect(option).toHaveAttribute('aria-pressed', 'true')
  await expect(confirm).toBeEnabled()
  await confirm.click()
  await expect(page.getByText('合成回答')).toBeVisible()
  await expect(confirm).toHaveCount(0)
  expect(requests).toHaveLength(2)
  expect(requests[1]).toBe(requests[0])
  expect(requests[1]).toContain(fixture.messages[0].text)
  expect(requests[1]).not.toContain('metric_id=')
  await page.locator('.answer-progress summary').last().click()
  const progress = page.locator('.answer-progress').last()
  await expect(progress.getByText('调用失败')).toBeVisible()
  await expect(progress.getByText('结果未确认')).toBeVisible()
  await expect(progress.locator('li.done')).toHaveCount(0)
})
