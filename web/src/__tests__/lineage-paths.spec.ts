import { createApp, h, nextTick, ref } from 'vue'
import { expect, it, vi } from 'vitest'
import { http } from '@/api/client'
import LineagePaths from '@/components/LineagePaths.vue'

it('requests a specific field only on demand and discards stale responses', async()=>{
  const host=document.createElement('div'), field=ref('a')
  const open=vi.fn()
  let done!: (value:unknown)=>void
  const pending=new Promise(resolve=>{done=resolve})
  const page=(table:string)=>({data:{data:[{nodes:[{table,datasetId:'one',fieldId:'id'},{table:'mid',datasetId:'two'},{table:'self',datasetId:'three'}],
    evidence:['INFERRED','CONFIRMED'],types:['DIRECT','DERIVED']}],nextOffset:null}})
  const get=vi.spyOn(http,'get').mockReturnValueOnce(pending as ReturnType<typeof http.get>).mockResolvedValueOnce(page('current'))
  const app=createApp({render:()=>h(LineagePaths,{assetId:'three',fieldId:field.value,onOpen:open})})
  app.mount(host)
  try{
    expect(get).not.toHaveBeenCalled()
    host.querySelector('button')!.click()
    expect(get).toHaveBeenCalledWith('/scoped/datasets/three/lineage/paths',expect.objectContaining({params:expect.objectContaining({fieldId:'a',direction:'upstream'})}))
    field.value='b'
    await vi.waitFor(()=>expect(host.textContent).toContain('current'))
    done(page('stale'))
    await pending
    await nextTick()
    expect(host.textContent).not.toContain('stale')
    expect(host.textContent).toContain('推断')
    host.querySelector<HTMLButtonElement>('.path button')!.click()
    expect(open).toHaveBeenCalledWith('one','id')
  }finally{app.unmount();vi.restoreAllMocks()}
})
