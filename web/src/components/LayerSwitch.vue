<script setup lang="ts">
const options=['','ODS','DIM','DWD','DWS','ADS','OLVER']
defineProps<{value:string}>()
defineEmits<{change:[layer:string]}>()
</script>

<template>
  <div class="layer-tabs layer-switch" role="group" aria-label="数仓分层">
    <div :style="{'--selected':Math.max(0,options.indexOf(value)),'--count':options.length}">
      <button v-for="code in options" :key="code" :aria-pressed="value===code" :data-layer="code||undefined"
        :class="{active:value===code}" @click="$emit('change',code)">{{code||'全部层级'}}</button>
    </div>
  </div>
</template>
<style scoped>
.layer-tabs.layer-switch{border:0;display:block;min-width:0;max-width:100%;overflow-x:auto;padding:0;background:none;border-radius:8px}
.layer-switch>div{display:grid;position:relative;isolation:isolate;grid-template-columns:repeat(var(--count),1fr);width:max-content;
  background:linear-gradient(110deg,#f1f5fa,#f5f6fa);border-radius:8px;padding:3px}
.layer-switch>div:before{content:"";position:absolute;inset:3px auto 3px 3px;width:calc((100% - 6px) / var(--count));
  transform:translateX(calc(var(--selected) * 100%));transition:transform .24s cubic-bezier(.22,.7,.3,1);
  border-radius:6px;box-shadow:0 1px 4px #29426c20;background:white;z-index:-1}
.layer-switch>div button{font-weight:550;font-family:inherit;font-size:13px;line-height:1.45;letter-spacing:.01em;
  padding:7px 9px;color:#556780;background:transparent;border:0;border-radius:6px;cursor:pointer;transition:color .18s;white-space:nowrap}
.layer-switch>div button:is(:hover,.active){background:none;color:var(--layer-ink,#2457bf);box-shadow:none;font-weight:650}
.layer-switch>div button[data-layer]:before{content:"";display:inline-block;width:6px;height:6px;margin:0 6px 2px 0;border-radius:50%;background:var(--layer-dot)}
@media(prefers-reduced-motion:reduce){.layer-switch>div:before{transition:none}}
@media(max-width:760px){.layer-switch>div button{padding-inline:5px}.layer-switch>div button:first-child{font-size:12px}}
</style>
