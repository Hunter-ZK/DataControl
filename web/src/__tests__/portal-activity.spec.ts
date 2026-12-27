import {it,expect} from 'vitest'
import {attentionItems} from '@/api/portalActivity'
import {groups} from '@/api/portalNavigation'
import type {WorkSummary} from '@/api/scopedWork'
import type {Issue} from '@/api/scopedReports'

const work:WorkSummary={id:'job',datasetId:'dataset',kind:'extraction',status:'awaiting_review',
  question:'private question',revision:2,attempt:1,version:1,updatedAt:'2026-11-30T00:00:00Z'}
const ticket:Issue={id:'i',itemId:'item',versionId:'version',name:'测试表项',reason:'private reason',
  period:'2026-11-30',status:'OPEN',resolution:null,revision:1,createdAt:'2026-12-01'}
it('待办只携带当前任务或表项定位信息，不包含问题和纠错说明',()=>{
  const rows=attentionItems([work],[ticket])
  expect(rows.map(row=>row.context)).toEqual([{itemId:'item',period:ticket.period},{workId:'job'}])
  expect(JSON.stringify(rows)).not.toContain('private')
})
it('已完成、撤销、运行中和已解决的记录不标为待办',()=>{
  expect(attentionItems([{...work,status:'completed'},{...work,status:'cancelled'},
    {...work,status:'running'}],[{...ticket,status:'RESOLVED'}])).toEqual([])
})
it('工作入口和收藏有稳定且唯一的导航位置',()=>{
  const keys=groups.flatMap(group=>group.items.map(item=>item.key))
  expect(new Set(keys).size).toBe(keys.length)
  expect(keys).toEqual(expect.arrayContaining(['work','favorites','profile','agent']))
})
