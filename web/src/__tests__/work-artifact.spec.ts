import { describe, expect, it } from 'vitest'
import { renderWorkArtifact } from '@/utils/workArtifact'
import type { WorkDetail } from '@/api/scopedWork'

function fixture():WorkDetail{
  return {id:'x',datasetId:'source',sourceTable:'DWS_TEST',question:'口径核对',kind:'extraction',
    status:'completed',updatedAt:'2026-09-30T08:00:00Z',revision:2,version:5,attempt:1,fields:['period'],
    sqlBefore:null,sqlAfter:null,error:null,itemId:'m',period:'2026-09-30',events:[],
    reportBinding:{reportCode:'M02',name:'贷款余额',position:'B03',version:7},
    result:{summary:'核对完成',reviewScope:'fields_only',reviewChecklist:[{label:'维度',gap:'核定机构范围',reference:'报送说明'}],
      mappings:[{field:'period',type:'DATE',name:'统计日',unit:''}],evidence:['字典 v3'],steps:['核对粒度'],
      sqlExecuted:false,differences:[],sql:'SELECT period FROM DWS_TEST'}}
}
describe('本人复核成果',()=>{
  it('字段核对单注明来源位置与版本、缺项和未执行边界',()=>{
    const row=fixture(), text=renderWorkArtifact(row,row,true)
    for(const fragment of ['DWS_TEST','第 2 版','M02 · B03 · 贷款余额 · v7','统计日 · 2026-09-30',
      '核定机构范围','period · 统计日 · DATE','未执行 SQL','字典 v3'])expect(text).toContain(fragment)
  })
  it('SQL 结构差异单只携带差异和依据，不复制原始查询和取数模板',()=>{
    const row=fixture()
    row.kind='sql_diff'
    row.sqlBefore='raw text'
    row.result!.differences=[{stage:'过滤',before:'a',after:'b'}]
    const text=renderWorkArtifact(row,row,true)
    expect(text).toContain('过滤 · a → b')
    expect(text).toContain('结果是否等价仍需验证')
    expect(text).not.toMatch(/raw text|SELECT period|核定机构范围/)
  })
  it('待复核草案允许标明状态复制，禁止作为已复核成果导出',()=>{
    const row=fixture()
    row.status='awaiting_review'
    expect(renderWorkArtifact(row,row,false)).toContain('待本人复核')
    expect(()=>renderWorkArtifact(row,row,true)).toThrow()
  })
  it.each([{version:6},{revision:3},{id:'wrong'},{status:'stale' as const,result:null},{datasetId:'moved'}])(
    '无效或已变更的回执阻断交付 %o',delta=>{
      const row=fixture()
      expect(()=>renderWorkArtifact(row,{...row,...delta},true)).toThrow()
    })
})
