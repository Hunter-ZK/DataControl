import { describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { metricApi, type Metric, type MetricResult } from '../api/metricLibrary'
import MetricResults from '../components/MetricResults.vue'
import InlineDiff from '../components/reports/InlineDiff.vue'
import { diffText } from '../components/reports/textDiff'

describe('口径对照', () => {
  it.each([
    ['扣除冻结保证金。', '扣除冻结保证金和待清算户余额。'],
    ['同一项', '同一项'],
    ['甲、乙、丙', '甲、甲、丙'],
    ['A🌲B', 'A🌿B'],
    ['', '新增'], ['删除', ''],
    ['前' + '甲'.repeat(10000) + '末', '前' + '乙'.repeat(10000) + '末'],
  ])('两侧可恢复原文（示例 %#）', (left, right) => {
    const { before, after } = diffText(left, right)
    expect(before.map(r => r.text).join('')).toEqual(left)
    expect(after.map(r => r.text).join('')).toEqual(right)
    expect(before.filter(r => !r.changed).map(r => r.text).join('')).toEqual(
      after.filter(r => !r.changed).map(r => r.text).join(''))
  })
  it('两个独立变化之间的相同中文不应高亮', () => {
    const diff = diffText('按机构所在地汇总，扣除冻结保证金。', '按客户所在地汇总，扣除冻结保证金和待清算户余额。')
    expect(diff.after.filter(r=>r.changed).map(r=>r.text)).toEqual(['客户','和待清算户余额'])
    expect(diff.before.filter(r=>r.changed).map(r=>r.text)).toEqual(['机构'])
  })
  it('来自口径条款的标签按纯文本显示', () => {
    const host = document.createElement('div')
    const value = '计入 <b>余额</b>'
    const app = createApp({ render: () => h(InlineDiff, { runs: diffText('计入 ', value).after, addition: true }) })
    app.mount(host)
    expect(host.querySelector('b')).toBeNull()
    expect(host.querySelector('ins')?.textContent).toBe('<b>余额</b>')
    app.unmount()
  })
})

describe('复用逐项核对', () => {
  it('四项登记值一致也不得代替服务端的复核结论，条件变更立即清理判断', async () => {
    const row: MetricResult = {
      datasetId:'ads', columnId:'balance', formCode:'F01', itemCode:'AMT', position:'B02', formVersion:'1',
      tableName:'ADS_EXAMPLE', bizName:'示例', columnName:'balance', frequency:'MONTH',
      dimensions:['机构'], additiveDimensions:[], conditions:'',
    }
    const metric = {id:'m',versionId:'v1',unit:'元',geography:'机构所在地',results:[row],references:[]} as unknown as Metric
    const assess = vi.spyOn(metricApi, 'assess').mockResolvedValue([{...row,decision:'REVIEW',reasons:['待核对批次']}])
    const host = document.createElement('div')
    const app = createApp(MetricResults,{metric,period:'2026-09-30'})
    try {
      app.mount(host)
      expect(host.querySelector('.audit')).toBeNull()
      host.querySelector('form')!.dispatchEvent(new Event('submit'))
      await vi.waitFor(()=>expect(host.querySelector('.verdict')?.textContent).toContain('需要复核'))
      expect(host.querySelectorAll('.audit .same')).toHaveLength(4)
      expect(host.querySelector('.locate')).toBeNull()
      const frequency=host.querySelector('select')!
      frequency.value='DAY'
      frequency.dispatchEvent(new Event('change'))
      await nextTick()
      expect(host.querySelector('.audit')).toBeNull()
      expect(host.querySelector('.verdict')).toBeNull()
      expect(assess).toHaveBeenCalledOnce()
    } finally {
      app.unmount()
      assess.mockRestore()
    }
  })
})
