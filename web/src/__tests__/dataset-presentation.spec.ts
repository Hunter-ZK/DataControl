import { createApp, h, ref, nextTick } from 'vue'
import { it, expect } from 'vitest'
import DatasetInventory from '@/components/DatasetInventory.vue'
import type { ScopedDatasetDetail } from '@/api/client'
import LayerSwitch from '@/components/LayerSwitch.vue'
import DatasetSummary from '@/components/DatasetSummary.vue'

it('moves a single indicator and restores the selected warehouse layer', async () => {
  const layer = ref('DWS')
  const host = document.createElement('div')
  const app = createApp({render:()=>h(LayerSwitch,{value:layer.value,counts:{'':23,DWS:6,OLVER:3},onChange:code=>{layer.value=code}})})
  app.mount(host)
  try {
    const choices = [...host.querySelectorAll('button')]
    const slider = host.querySelector('.slider')
    expect(choices.map(b=>b.querySelector('span')?.textContent)).toEqual(['全部层级','ODS','DIM','DWD','DWS','ADS','OLVER'])
    expect(choices[4].querySelector('small')?.textContent).toBe('6')
    choices[4].dispatchEvent(new KeyboardEvent('keydown',{key:'End'}))
    await nextTick()
    expect(layer.value).toBe('OLVER')
    for (const i of [4, 6, 0, 1]) {
      Object.defineProperties(choices[i], {offsetWidth:{value:80+i},offsetLeft:{value:75*i+4}})
      choices[i].click()
      await nextTick()
      expect(host.querySelector('[aria-pressed=true]')).toBe(choices[i])
      expect(host.querySelector('.slider')).toBe(slider)
      expect((slider as HTMLElement).style.transform).toBe('translateX('+(75*i+4)+'px)')
      expect((slider as HTMLElement).style.width).toBe((80+i)+'px')
    }
  } finally { app.unmount() }
})

it('pairs the layer with the name in the preview and keeps the actual total',()=>{
  const row = {tableName:'DWS_FOO',layerCode:'DWS',bizName:'示例',fieldCount:95,
    previewFields:[{columnName:'org_id',cnName:'机构代码',dataType:'STRING'}]}
  const host = document.createElement('div')
  const app = createApp({render:()=>h(DatasetSummary,{row})})
  app.mount(host)
  try {
    expect(host.querySelector('[data-layer=DWS] + strong')?.textContent).toBe('DWS_FOO')
    expect(host.textContent).toContain('共 95 个字段')
    expect(host.querySelectorAll('li')).toHaveLength(1)
    expect(host.querySelector('li')?.textContent).toContain('org_id机构代码STRING')
  } finally {app.unmount()}
})

it('shows real inventory and opens the correct field for each ordered partition',()=>{
  const row:ScopedDatasetDetail={assetId:'loan',tableName:'dws_loan',bizName:'贷款',description:null,layerCode:'DWS',status:'ONLINE',
    grain:'月份 × 机构',techOwner:'技术岗',bizOwner:'业务岗',
    queryProfile:{state:'approved',inventory:{batch:'B7',asOf:'2026-11-30',shared:false},requiredPartition:true},
    columns:['org_id','pt_month','stat_date'].map((columnName,i)=>({
      assetId:'col'+i,columnName,ordinalNo:i+1,dataType:'STRING',description:null,cnName:null,
      partitionOrder:i<2?2-i:null,isBusinessDate:i===2,dateFormat:['manual','YYYYMM','YYYYMMDD'][i],
    }))}
  let opened=''
  const host=document.createElement('div')
  const app=createApp({render:()=>h(DatasetInventory,{row,columns:row.columns,interactive:true,onInspect:c=>{opened=c.assetId}})})
  app.mount(host)
  try{
    expect(host.querySelectorAll('.grain b')).toHaveLength(2)
    expect([...host.querySelectorAll('.audit dd')].map(el=>el.textContent)).toEqual(['B7','2026-11-30','业务岗','技术岗'])
    const links=host.querySelectorAll('button')
    expect([...links].map(el=>el.textContent)).toEqual(['stat_date','pt_month','org_id'])
    links[1].click()
    expect(opened).toBe('col1')
    expect(host.querySelector('.period')?.textContent).toContain('第 2 分区 · 非日期分区')
  }finally{app.unmount()}
})
