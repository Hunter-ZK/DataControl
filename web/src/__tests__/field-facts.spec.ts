import { createApp, h, nextTick } from 'vue'
import { expect, it } from 'vitest'
import { ElButton, ElPagination } from 'element-plus'
import FieldFacts from '@/components/FieldFacts.vue'
import type { ScopedColumn,ScopedDatasetDetail } from '@/api/client'

it('pages a large dictionary independently of the registered partition list and preserves leading zeros', async()=>{
  const column:ScopedColumn={
    assetId:'c',ordinalNo:1,columnName:'unit',cnName:'机构',description:'机构代码',dataType:'STRING',
    codeTableNo:'ORG',partitionOrder:1,dateFormat:'manual',
    codeValues:Array.from({length:2500},(_,i)=>({value:String(i).padStart(6,'0'),name:'机构 '+i})),
    fieldInfo:{partitionValues:['A','B'],collection:'采集机构编号',validation:'核对有效期'},
    dimensions:[{table:'DIM_ORG',label:'机构维表',column:'org_id'}],
  }
  const row:ScopedDatasetDetail={assetId:'t',tableName:'ODS_LOAN',layerCode:'ODS',bizName:'贷款',
    description:null,status:'ONLINE',columns:[column]}
  const host=document.createElement('div')
  const app=createApp({render:()=>h(FieldFacts,{row,column})})
  app.component('ElPagination',ElPagination).component('ElButton',ElButton).mount(host)
  try {
    expect(host.textContent).toContain('DIM_ORG.org_id')
    expect(host.querySelectorAll('li code').length).toBe(15)
    expect(host.textContent).toContain('000000')
    host.querySelector<HTMLButtonElement>('.btn-next')!.click()
    await nextTick()
    expect(host.textContent).toContain('000015')
    const input=host.querySelector('input')!
    input.value='002499'
    input.dispatchEvent(new Event('input'))
    await nextTick()
    expect(host.querySelectorAll('li code').length).toBe(1)
    expect(host.textContent).toContain('机构 2499')
    host.querySelectorAll<HTMLButtonElement>('button[aria-pressed]')[1].click()
    await nextTick()
    expect(host.textContent).toContain('分区清单')
    expect(host.querySelectorAll('li code').length).toBe(2)
    expect(host.textContent).not.toContain('导出匹配码值')
  } finally {app.unmount()}
})
