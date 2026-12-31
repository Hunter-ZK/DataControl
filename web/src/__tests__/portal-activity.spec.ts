import {it,expect} from 'vitest'
import {attentionItems,outcomes} from '@/api/portalActivity'
import {accountItems,groups} from '@/api/portalNavigation'
import type {WorkSummary} from '@/api/scopedWork'
import type {Issue,IssueReminder} from '@/api/scopedReports'

const work:WorkSummary={id:'job',datasetId:'dataset',kind:'extraction',status:'awaiting_review',
  question:'private question',revision:2,attempt:1,version:1,updatedAt:'2026-11-30T00:00:00Z'}
const ticket:Issue&IssueReminder={id:'i',itemId:'item',versionId:'version',name:'测试表项',reason:'private reason',
  period:'2026-11-30',status:'OPEN',resolution:null,revision:1,createdAt:'2026-12-01',updatedAt:'2026-12-01'}
it('待办只携带当前任务或工单定位信息，不包含问题和纠错说明',()=>{
  const rows=attentionItems([work],[ticket])
  expect(rows.map(row=>row.context)).toEqual([{issueId:'i'},{workId:'job'}])
  expect(JSON.stringify(rows)).not.toContain('private')
})
it('已完成、撤销、运行中和已解决的记录不标为待办',()=>{
  expect(attentionItems([{...work,status:'completed'},{...work,status:'cancelled'},
    {...work,status:'running'}],[{...ticket,status:'RESOLVED'}])).toEqual([])
})
it('已说明和已更正的回执可以打开原工单，但不在提醒中泄露原文',()=>{
  const cases=outcomes([ticket,...(['EXPLAINED','CORRECTED'] as const).map(stage=>({...ticket,stage,status:'RESOLVED' as const}))])
  expect(cases.map(row=>row.tag)).toEqual(['已说明','已更正'])
  expect(cases[0]).toMatchObject({page:'home',context:{issueId:'i'}})
  expect(JSON.stringify(cases)).not.toContain('private')
})
it('工作入口和收藏有稳定且唯一的导航位置',()=>{
  const sidebar=groups.flatMap(group=>group.items.map(item=>item.key))
  expect(sidebar).toEqual(['home','agent','work','assets','metrics','codes','definitions','overview'])
  const keys=[...sidebar,...accountItems]
  expect(new Set(keys).size).toBe(keys.length)
  expect(keys).toEqual(expect.arrayContaining(['work','favorites','profile','agent']))
})
