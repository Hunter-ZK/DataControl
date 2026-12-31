import {createApp,h,ref,nextTick} from 'vue'
import {it,expect,vi} from 'vitest'
import {previewPosition,useDatasetPreview} from '@/composables/datasetPreview'

it('protects the longest name and never switches the overlay to above or below',()=>{
  for(const right of [370,636,755,882]){
    for(const top of [0,78,495,702]){
      const pos=previewPosition(right,top,1440,720,390)!
      expect(parseInt(pos.left)).toBeGreaterThan(right)
      expect(parseInt(pos.left)+parseInt(pos.width)).toBeLessThanOrEqual(1426)
      expect(parseInt(pos.top)).toBeGreaterThanOrEqual(14)
      expect(parseInt(pos.top)+390).toBeLessThanOrEqual(706)
    }
  }
  expect(previewPosition(779,164,1100,880)).toBeNull()
  expect(previewPosition(180,180,640,768)).toBeNull()
})
it('cancels flybys, switches a single preview and clears pending previews on container scroll',async()=>{
  vi.useFakeTimers()
  const host=document.createElement('main')
  document.body.append(host)
  const load=vi.fn()
  const rows=ref(['A','B'])
  const app=createApp({setup(){
    const ui=useDatasetPreview(rows,load)
    return ()=>h('div',{ref:ui.table},[...rows.value.map(id=>h('button',{class:'dataset-row'},[
      h('span',{class:'dataset-name'},[h('b',{onMouseenter:(e:Event)=>ui.enter(id,e),onMouseleave:ui.leave},id)])
    ])),h('output',ui.active.value)])
  }})
  try{
    app.mount(host)
    await nextTick()
    const [a,b]=host.querySelectorAll('b')
    const fire=(node:Element,type:string)=>node.dispatchEvent(new MouseEvent(type))
    fire(a,'mouseenter')
    vi.advanceTimersByTime(140)
    fire(a,'mouseleave')
    vi.advanceTimersByTime(220)
    expect(load).not.toHaveBeenCalled()
    fire(a,'mouseenter')
    vi.advanceTimersByTime(175)
    await nextTick()
    expect(host.querySelector('output')?.textContent).toBe('A')
    fire(a,'mouseleave')
    fire(b,'mouseenter')
    vi.advanceTimersByTime(250)
    await nextTick()
    expect(host.querySelector('output')?.textContent).toBe('B')
    fire(a,'mouseenter')
    host.dispatchEvent(new Event('scroll'))
    vi.advanceTimersByTime(300)
    await nextTick()
    expect(host.querySelector('output')?.textContent).toBe('')
    expect(load.mock.calls).toEqual([['A'],['B']])
  }finally{app.unmount();host.remove();vi.useRealTimers()}
})
