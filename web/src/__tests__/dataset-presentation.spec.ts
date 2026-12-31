import { createApp, h, ref, nextTick } from 'vue'
import { it, expect } from 'vitest'
import LayerSwitch from '@/components/LayerSwitch.vue'
import DatasetSummary from '@/components/DatasetSummary.vue'

it('moves a single indicator and restores the selected warehouse layer', async () => {
  const layer = ref('DWS')
  const host = document.createElement('div')
  const app = createApp({render:()=>h(LayerSwitch,{value:layer.value,onChange:code=>{layer.value=code}})})
  app.mount(host)
  try {
    const choices = [...host.querySelectorAll('button')]
    const slider = host.querySelector('.slider')
    expect(choices.map(b=>b.textContent?.trim())).toEqual(['全部层级','ODS','DIM','DWD','DWS','ADS','OLVER'])
    for (const i of [4, 6, 0, 1]) {
      choices[i].click()
      await nextTick()
      expect(host.querySelector('[aria-pressed=true]')).toBe(choices[i])
      expect(host.querySelector('.slider')).toBe(slider)
      expect((slider?.parentElement as HTMLElement).style.getPropertyValue('--selected')).toBe(String(i))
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
