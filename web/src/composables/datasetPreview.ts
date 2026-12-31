import { computed, onBeforeUnmount, ref, shallowRef, watch, type Ref } from 'vue'

// Keep every title in the list outside the preview, including longer sibling names.
export function previewPosition(namesRight:number, top:number, vw:number, vh:number, panelHeight=458) {
  const margin=14
  const left=Math.ceil(namesRight)+12
  const width=Math.min(468,vw-left-margin)
  if(vw<768 || width<340 || vh<300)return null
  const height=Math.min(panelHeight,vh-2*margin)
  return {left:left+'px',width:width+'px',top:Math.max(margin,Math.min(top-16,vh-height-margin))+'px',maxHeight:height+'px'}
}

export function useDatasetPreview(rows:Ref<unknown[]>, load:(id:string)=>void) {
  const active=ref('')
  const position=shallowRef<ReturnType<typeof previewPosition>>(null)
  const table=shallowRef<HTMLElement>()
  const inline=ref(false)
  const floating=computed(()=>!!active.value && !!position.value)
  let source:HTMLElement|undefined
  let delay:ReturnType<typeof setTimeout>|undefined
  let dismiss:ReturnType<typeof setTimeout>|undefined
  let observer:ResizeObserver|undefined
  let tableWidth=0
  let restoring=false
  let panelObserver:ResizeObserver|undefined
  function cross(event:MouseEvent){
    // Allow moving across blank space to the summary without expanding the trigger.
    if(floating.value && event.currentTarget===source){
      const title=source?.querySelector('.dataset-name b')
      if(title && event.clientX>=title.getBoundingClientRect().right)keep()
    }
  }
  function keep(){clearTimeout(dismiss)}
  function close(){
    keep()
    clearTimeout(delay)
    active.value=''
    position.value=null
  }
  function leave(){
    clearTimeout(delay)
    if(!floating.value)return
    keep()
    dismiss=setTimeout(close,220)
  }
  function measure(){
    const root=table.value
    if(!root)return null
    tableWidth=root.clientWidth
    const right=Math.max(0,...Array.from(root.querySelectorAll('.dataset-name b,.dataset-info code'),el=>el.getBoundingClientRect().right))
    const rect=source?.getBoundingClientRect()
    const coords=previewPosition(right,rect?.top??0,window.innerWidth,window.innerHeight)
    inline.value=!coords || !!window.matchMedia?.('(hover: none)').matches
    return inline.value?null:coords
  }
  function enter(id:string,event:Event,keyboard=false){
    const el=event.currentTarget as HTMLElement
    if(restoring || (keyboard&&!el.matches(':focus-visible')))return
    if(inline.value)return
    if(active.value===id){keep();return}
    close()
    source=el.closest<HTMLElement>('.dataset-row')||el
    function open(){
      if(!el.isConnected)return
      const coords=measure()
      if(!coords)return
      position.value=coords
      active.value=id
      load(id)
    }
    if(keyboard)open()
    else delay=setTimeout(open,170)
  }
  function toggle(id:string){
    const wasOpen=active.value===id
    close()
    if(!wasOpen){active.value=id; load(id)}
  }
  function panel(){return document.querySelector<HTMLElement>('.dataset-side-preview')}
  watch(floating,visible=>{
    panelObserver?.disconnect()
    const el=panel()
    if(!visible||!el)return
    function align(){
      if(!el||!position.value||!source)return
      const next=previewPosition(parseFloat(position.value.left)-12,source.getBoundingClientRect().top,
        window.innerWidth,window.innerHeight,el.offsetHeight||458)
      if(next && next.top!==position.value.top)position.value={...position.value,top:next.top}
    }
    align()
    if(typeof ResizeObserver!=='undefined'){
      panelObserver=new ResizeObserver(align)
      panelObserver.observe(el)
    }
  },{flush:'post'})
  function focusPanel(){if(floating.value)panel()?.querySelector('button')?.focus()}
  function escape(event:KeyboardEvent){
    if(event.key!=='Escape')return
    if(floating.value && panel()?.contains(document.activeElement)){
      restoring=true
      source?.focus({preventScroll:true})
      restoring=false
    }
    close()
  }
  function scroll(event:Event){
    if(event.target instanceof Element && event.target.closest('.dataset-side-preview'))return
    if(!inline.value)close()
  }
  function resize(){
    close()
    measure()
  }
  function reflow(){
    // Expanding a row or reserving space for its toggle must not change preview mode.
    if(!table.value || table.value.clientWidth===tableWidth)return
    const coords=measure()
    if(!floating.value)return
    if(!coords)close()
    else position.value=coords
  }
  watch(rows,close)
  watch(table,root=>{
    observer?.disconnect()
    close()
    if(root){
      measure()
      if(typeof ResizeObserver!=='undefined'){
        observer=new ResizeObserver(reflow)
        observer.observe(root)
      }
    }
  },{flush:'post'})
  window.addEventListener('keydown',escape)
  window.addEventListener('scroll',scroll,true)
  window.addEventListener('resize',resize)
  window.addEventListener('blur',close)
  onBeforeUnmount(()=>{
    close()
    observer?.disconnect()
    panelObserver?.disconnect()
    window.removeEventListener('keydown',escape)
    window.removeEventListener('scroll',scroll,true)
    window.removeEventListener('resize',resize)
    window.removeEventListener('blur',close)
  })
  return {active,position,inline,table,enter,cross,keep,leave,close,toggle,focusPanel}
}
