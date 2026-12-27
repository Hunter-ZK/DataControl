import { expect, test } from '@playwright/test'

test('department preview, explicit tool revocation and role template submission', async ({page}) => {
  const profile = {key:'business',label:'业务人员',instruction:'解释业务定义。',example:'如何查口径？',version:1,
    focus:'business',layout:'summary',exampleKey:'definition'}
  let revoked=false, submitted=false
  await page.route('**/api/v1/admin/**',async route=>{
    const request=route.request(), path=new URL(request.url()).pathname
    const reply=(data:unknown)=>route.fulfill({json:{code:'OK',data}})
    if(path.endsWith('/auth/me'))return reply({id:8,username:'manager',role:'ADMIN',scopedPilot:true})
    if(path.endsWith('/organization/context'))return reply({enabled:true,platform:true,tenants:[{id:'a',name:'合成单位',status:'ENABLED'}]})
    if(path.endsWith('/tenants/a'))return reply({id:'a',name:'合成单位',departments:[{id:'d1',name:'统计部'}],
      users:[{id:1,username:'reader',displayName:'报送员'}],roles:[],bindings:[],assetScopes:[]})
    if(path.endsWith('/agent-policy'))return reply({enabled:true,actorId:8,tools:{guidance:'口径指引'},levels:{business:'业务说明'},
      focus:{business:'说明口径。'},layouts:{summary:'先给结论。',steps:'分步说明。'},examples:{definition:'如何查口径？'},
      profiles:[profile],history:submitted?[{...profile,version:2,id:'v2',authorId:8,status:'pending'}]:[]})
    if(path.endsWith('/members/1')){
      if(request.method()==='PUT'){
        expect(request.postDataJSON()).toEqual({tools:[],expiresAt:null,revision:'grant1'})
        revoked=true
        return reply({})
      }
      return reply({userId:1,departmentId:'d1',expiresAt:null,configured:revoked?[]:['guidance'],revision:'grant1',
        effective:{tools:revoked?[]:['guidance'],datasets:revoked?{}:{demo:'business'},fields:{demo:[]},revision:'hash'},
        sources:[{role:'AGENT',permission:'agent:use'},{role:'BASIC',permission:'asset:read'}],exceptions:[]})
    }
    if(path.endsWith('/classifications'))return reply([])
    if(path.endsWith('/profiles')){
      expect(request.postDataJSON()).toEqual({key:'business',baseVersion:1,focus:'business',layout:'steps',exampleKey:'definition'})
      submitted=true
      return reply({id:'v2'})
    }
    return route.abort()
  })
  await page.goto('/')
  await page.getByRole('button',{name:'Agent 权限与岗位'}).click()
  await expect(page.getByText(/AGENT \/ agent:use/)).toBeVisible()
  await expect(page.getByText(/1 个已分级数据集/)).toBeVisible()
  await page.getByRole('button',{name:'撤销全部操作'}).click()
  await page.getByRole('button',{name:'确认',exact:true}).click()
  await expect(page.getByText(/0 个已分级数据集/)).toBeVisible()
  await page.getByRole('tab',{name:'岗位指令'}).click()
  await page.getByText('先给结论。',{exact:true}).first().click()
  await page.getByRole('option',{name:'分步说明。'}).click()
  await page.getByRole('button',{name:'提交复核'}).click()
  await expect(page.getByText('v2 · 待复核')).toBeVisible()
  await expect(page.getByRole('button',{name:'批准并发布'})).toHaveCount(0)
})
