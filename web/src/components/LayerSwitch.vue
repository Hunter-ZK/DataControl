<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const options = ['', 'ODS', 'DIM', 'DWD', 'DWS', 'ADS', 'OLVER']
const props = defineProps<{ value:string }>()
const emit = defineEmits<{ change:[layer:string] }>()
const track = ref<HTMLElement>()
const selected = computed(() => options.indexOf(props.value))

// Keep the selection in view on narrow screens without moving the page.
watch([selected, track], () => {
  const strip = track.value?.parentElement
  const button = track.value?.querySelector('button.active')
  if (!strip || !button) return
  const {left, right} = button.getBoundingClientRect()
  const bounds = strip.getBoundingClientRect()
  if (left < bounds.left) strip.scrollLeft += left - bounds.left - 4
  else if (right > bounds.right) strip.scrollLeft += right - bounds.right + 4
}, {flush:'post', immediate:true})
</script>

<template>
  <div class="layer-switch" role="group" aria-label="数仓分层">
    <div ref="track" class="track" :style="{'--selected':selected,'--count':options.length}">
      <span class="slider" aria-hidden="true" v-show="selected>=0"></span>
      <button v-for="code in options" :key="code" type="button" :aria-pressed="value===code"
        :data-layer="code||undefined" :class="{active:value===code}" @click="emit('change',code)">
        {{code||'全部层级'}}
      </button>
    </div>
  </div>
</template>
<style scoped>
.layer-switch{min-width:0;max-width:100%;overflow-x:auto;scrollbar-width:thin;border-radius:10px}
.track{display:grid;position:relative;isolation:isolate;grid-template-columns:repeat(var(--count),1fr);
  width:max-content;background:#f1f4f9;padding:4px;border-radius:10px}
.slider{position:absolute;inset:4px auto 4px 4px;width:calc((100% - 8px) / var(--count));
  transform:translateX(calc(var(--selected) * 100%));transition:transform .32s cubic-bezier(.2,.8,.22,1);
  border-radius:7px;box-shadow:0 2px 5px #1c406921,0 0 0 1px #142f5108;background:white;z-index:-1}
button{font-family:inherit;font-size:13px;font-weight:600;line-height:20px;
  padding:6px 12px;color:#566881;background:none;border:0;border-radius:7px;cursor:pointer;
  transition:color .18s;white-space:nowrap}
button:is(:hover,.active){color:var(--layer-ink,var(--dc-primary-strong))}
button[data-layer]:before{content:"";display:inline-block;width:7px;height:7px;margin:0 6px 2px 0;border-radius:50%;background:var(--layer-dot)}
button:focus-visible{outline:2px solid var(--dc-primary);outline-offset:-2px}
@media(prefers-reduced-motion:reduce){.slider,button{transition:none}}
@media(max-width:760px){button{padding-inline:6px}}
</style>
