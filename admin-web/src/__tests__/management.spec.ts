import { describe, expect, it } from 'vitest'
import { auditEvents, departmentSummary } from '../management'
import type { OrganizationDetail } from '@/api/client'

describe('管理中心只汇总当前授权返回的内容', () => {
  const users = [{id: 11, username: 'reporter', displayName: '报送员', status: 'ENABLED', mustChangePassword: false}]
  const data: OrganizationDetail = {
    id: 't', name: '测试单位', users, roles: [], assetScopes: [],
    departments: [{id: 'a', name: '部门甲'}, {id: 'b', name: '部门乙'}],
    bindings: [
      {id: '1', userId: 11, departmentId: 'a', roleCode: 'reader'},
      {id: '2', userId: 11, departmentId: 'a', roleCode: 'author'},
      {id: '3', userId: 12, departmentId: 'a', roleCode: 'reader'},
      {id: '4', userId: 13, departmentId: null, roleCode: 'UNIT_ADMIN'},
    ],
  }
  it('按部门去重用户和角色，不计入单位级授权', () => {
    expect(departmentSummary(data)).toEqual([
      {id:'a', name:'部门甲', users:2, roles:2},
      {id:'b', name:'部门乙', users:0, roles:0},
    ])
  })
  const audit = [
    {id: 3, actorId: 11, objectId: 'b', action: 'ROLE_BIND', createdAt: '2026-06-01'},
    {id: 2, actorId: 12, objectId: 'a', action: 'ROLE_UNBIND', createdAt: '2026-04-01'},
  ]
  it('操作和关键词取交集，保留服务端审计顺序', () => {
    expect(auditEvents(audit, users, '报送', '')).toEqual([{...audit[0], actor:'报送员'}])
    expect(auditEvents(audit, users, '报送', 'ROLE_UNBIND')).toEqual([])
    expect(auditEvents(audit, users, ' role_ ', '').map(r=>r.id)).toEqual([3,2])
  })
  it('切换单位后不引用之前的用户名', () => {
    expect(auditEvents(audit, [], '报送', '')).toEqual([])
    expect(auditEvents(audit, [], '11', '')[0]?.actor).toBeUndefined()
  })
})

describe('管理中心按会话显示入口', () => {
  it('知识审核员只看知识工作区，管理员只看组织工作区', async () => {
    const { createSSRApp } = await import('vue')
    const { renderToString } = await import('vue/server-renderer')
    const { createMemoryHistory, createRouter } = await import('vue-router')
    const { default: ElementPlus } = await import('element-plus')
    const { currentAdmin } = await import('../session')
    const { default: AdminHome } = await import('../views/AdminHomeView.vue')
    const render = async (orgManage: boolean, knowledgeManage: boolean) => {
      currentAdmin.value = {id: 1, role:'SCOPED', username:'test', displayName:'测试账户', scopedPilot:true, orgManage, knowledgeManage}
      const router=createRouter({history:createMemoryHistory(),routes:[{path:'/',component:AdminHome}]})
      const app=createSSRApp(AdminHome).use(router).use(ElementPlus)
      return renderToString(app)
    }
    try {
      const reviewer=await render(false,true)
      expect(reviewer).toContain('部门业务知识治理')
      expect(reviewer).not.toContain('组织与权限管理')
      expect(reviewer).not.toContain('Agent 权限与岗位')
      const manager=await render(true,false)
      expect(manager).toContain('组织与权限管理')
      expect(manager).toContain('单位管理员')
      expect(manager).not.toContain('部门业务知识治理')
      expect(manager).not.toContain('粒度与关联')
    } finally { currentAdmin.value=null }
  }, 15000)
})
