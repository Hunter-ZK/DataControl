import {describe, it, expect} from 'vitest'
import {metricIntent} from '../utils/metricIntent'

describe('Data Agent 指标需求解析',()=>{
  it('区分统计维度与地区归属，保留口径差异',()=>{
    expect(metricIntent('2026年第三季度末，广东省各地市的绿色贷款余额，按照客户所在地进行统计，单位万元')).toEqual({
      keyword:'绿色贷款余额',period:'2026-09-30',warnings:[],
      goal:{frequency:'QUARTER',dimensions:['地市'],geography:'客户所在地',unit:'万元'},
    })
    expect(metricIntent('2026年9月末的绿色贷款余额，按照机构和绿色分类统计，机构所在地，单位元。').goal).toEqual({
      frequency:'MONTH',dimensions:['机构','绿色分类'],geography:'机构所在地',unit:'元',
    })
  })
  it('支持闰月末、年度、季度、完整统计日和编码，精确日期不推断目标频度',()=>{
    expect(metricIntent('2024年2月末').period).toBe('2024-02-29')
    expect(metricIntent('2026年底').period).toBe('2026-12-31')
    expect(metricIntent('2026Q2末').period).toBe('2026-06-30')
    expect(metricIntent('截至2026-09-30的GREEN_BALANCE按地市统计')).toMatchObject({
      keyword:'GREEN_BALANCE',period:'2026-09-30',
    })
    expect(metricIntent('2026年9月30日').goal.frequency).toBeUndefined()
  })
  it.each(['2026年9月末和10月末','2026-09-30 至 2026-10-31','2026年二季度和三季度','2025年2月29日','2026-13-01','上月末','9月末'])(
    '要求澄清缺失、非法或多值日期 %s',problem=>{
      const result=metricIntent(problem)
      expect(result.period).toBe('')
      expect(result.warnings.length).toBeGreaterThan(0)
    })
  it('不替用户选择冲突的指标、归属、单位、频度和合计维度',()=>{
    expect(metricIntent('绿色贷款余额和绿色贷款占比').keyword).toBe('')
    expect(metricIntent('按年或按季，客户所在地还是机构所在地，单位元或万元').goal).toMatchObject({
      geography:'',unit:'',frequency:'',
    })
    expect(metricIntent('2026年12月末，按客户所在地统计绿色贷款余额').goal.dimensions).toBeUndefined()
    expect(metricIntent('2026年12月末，按客户所在地统计绿色贷款余额，全行合计').goal.dimensions).toEqual([])
    expect(metricIntent('按机构统计，要求全行合计').goal.dimensions).toBeUndefined()
  })
})
