<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

const options = ['', 'ODS', 'DIM', 'DWD', 'DWS', 'ADS', 'OLVER']
const descriptions = ['全部授权层级','贴源原始层','公共维表层','标准明细层','主题汇总层','应用报送层','复核校验层']
const props = defineProps<{value:string; counts?:Record<string, number>}>()
const emit = defineEmits<{change:[layer:string]}>()
const track = ref<HTMLElement>()
const left = ref(0), width = ref(0)
function measure(){
  const strip = track.value?.parentElement
  const active = track.value?.querySelector<HTMLButtonElement>('button.active')
  if(!strip || !active){width.value=0;return}
  left.value=active.offsetLeft
  width.value=active.offsetWidth
  const rect=active.getBoundingClientRect(), bounds=strip.getBoundingClientRect()
  if(rect.left<bounds.left)strip.scrollLeft+=rect.left-bounds.left-4
  else if(rect.right>bounds.right)strip.scrollLeft+=rect.right-bounds.right+4
}
function move(event:KeyboardEvent, index:number){
  const n=options.length
  const next:Record<string,number>={Home:0,End:n-1,ArrowRight:(index+1)%n,ArrowLeft:(index+n-1)%n}
  const target=next[event.key]
  if(target===undefined)return
  event.preventDefault()
  emit('change',options[target])
  track.value?.querySelectorAll('button')[target].focus({preventScroll:true})
}
let resize:ResizeObserver|undefined
onMounted(()=>{
  measure()
  if(typeof ResizeObserver==='undefined'||!track.value)return
  resize=new ResizeObserver(measure)
  track.value.querySelectorAll('button').forEach(b=>resize!.observe(b))
})
watch(()=>[props.value,props.counts],measure,{flush:'post'})
onBeforeUnmount(()=>resize?.disconnect())
</script>
<template>
  <div class="layer-switch" role="group" aria-label="数仓分层">
    <div ref="track" class="track">
      <span aria-hidden="true" class="slider" :style="{transform:'translateX('+left+'px)',width:width+'px',opacity:width?1:0}"/>
      <button v-for="(code,i) in options" :key="code" type="button" :aria-pressed="value===code"
        :data-layer="code||undefined" :class="{active:value===code}" :title="descriptions[i]"
        :tabindex="code===value||(!i&&!options.includes(value))?0:-1" @keydown="move($event,i)" @click="emit('change',code)">
        <span>{{code||'全部层级'}}</span><small v-if="counts">{{counts[code]??0}}</small>
      </button>
    </div>
  </div>
</template>
<style scoped>
.layer-switch{min-width:0;max-width:100%;overflow-x:auto;scrollbar-width:thin;border-radius:8px}
.track{display:flex;align-items:center;position:relative;width:max-content;border:1px solid #e2e8f0;background:#f1f5f9d9;padding:4px;border-radius:8px}
.slider{position:absolute;inset:4px auto 4px 0;pointer-events:none;transition:transform .3s cubic-bezier(.22,1,.36,1),width .3s cubic-bezier(.22,1,.36,1);
  border:1px solid #e2e8f0;border-radius:6px;box-shadow:0 1px 3px #0f172a10;background:#fff}
button{display:inline-flex;align-items:center;gap:6px;position:relative;font:inherit;font-size:12.5px;line-height:19px;font-weight:500;
  padding:6px 10px;color:#475569;background:none;border:0;border-radius:6px;cursor:pointer;transition:color .18s;white-space:nowrap}
button.active{color:#0f172a;font-weight:600}
button:where(:not(.active)):hover{background:#e2e8f075;color:#0f172a}
button[data-layer]:before{content:"";width:6px;height:6px;border-radius:50%;background:var(--layer-dot);opacity:.65}
button.active:before{opacity:1}
small{font-size:11px;font-weight:400;color:#718198;font-variant-numeric:tabular-nums}
.active small{color:#2563eb;font-weight:600}
button:focus-visible{outline:2px solid #2563eb;outline-offset:-2px}
@media(prefers-reduced-motion:reduce){.slider,button{transition:none}}
</style>
