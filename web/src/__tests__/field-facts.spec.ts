import { createApp, h, nextTick } from 'vue'
import { expect, it } from 'vitest'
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
  app.mount(host)
  try {
    expect(host.textContent).toContain('dim_org.org_id')
    expect(host.querySelectorAll('tbody tr').length).toBe(15)
    expect(host.textContent).toContain('000000')
    host.querySelector<HTMLButtonElement>('.btn-next')!.click()
    await nextTick()
    expect(host.textContent).toContain('000015')
    const input=host.querySelector<HTMLInputElement>('.preview-values input')!
    input.value='002499'
    input.dispatchEvent(new Event('input'))
    await nextTick()
    expect(host.querySelectorAll('tbody tr').length).toBe(1)
    expect(host.textContent).toContain('机构 2499')
    expect(host.querySelectorAll('.partition-values span')).toHaveLength(2)
    const part=host.querySelector<HTMLInputElement>('[aria-label=检索已登记分区]')!
    part.value='B'
    part.dispatchEvent(new Event('input'))
    await nextTick()
    expect(host.querySelector('.partition-values')?.textContent).toBe('B')
    expect(host.querySelector('tbody')?.textContent).toContain('002499')
  } finally {app.unmount()}
})
