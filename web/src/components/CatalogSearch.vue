<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { RotateCcw, Search, X } from 'lucide-vue-next'

defineProps<{active:boolean; placeholder:string}>()
const text=defineModel<string>({required:true})
const emit=defineEmits<{search:[]; reset:[]}>()
const input=ref<HTMLInputElement>()
let timer:ReturnType<typeof setTimeout>|undefined
function submit(){
  clearTimeout(timer)
  emit('search')
}
function schedule(value:string){
  text.value=value
  clearTimeout(timer)
  if(value.trim())timer=setTimeout(submit,260)
  else submit()
}
function clear(all=false){
  clearTimeout(timer)
  text.value=''
  if(all)emit('reset')
  else emit('search')
  input.value?.focus()
}
onBeforeUnmount(()=>clearTimeout(timer))
</script>

<template>
  <form role="search" class="catalog-search" @submit.prevent="submit">
    <div>
      <Search :size="16"/>
      <input ref="input" aria-label="检索目录内资产" :placeholder="placeholder" maxlength="128"
        :value="text" @input="e=>{if(!(e as InputEvent).isComposing)schedule((e.target as HTMLInputElement).value)}"
        @compositionend="schedule(($event.target as HTMLInputElement).value)" @keydown.esc="clear()"/>
      <button type="button" v-if="text" class="clear" aria-label="清空搜索词" @click="clear()"><X :size="14"/></button>
    </div>
    <button type="button" class="reset-filters" v-if="active||text" @click="clear(true)"><RotateCcw :size="14"/>重置筛选</button>
  </form>
</template>

<style scoped>
.catalog-search{display:flex;align-items:stretch;gap:10px;padding:16px 16px 0}
.catalog-search div{position:relative;flex:1;min-width:0}
.catalog-search div>svg,.clear{position:absolute;top:50%;transform:translateY(-50%);color:#94a3b8}
.catalog-search div>svg{left:12px;pointer-events:none}
input{width:100%;box-sizing:border-box;min-width:0;border:1px solid #e2e8f0;border-radius:8px;background:#f8fafc80;padding:8px 32px 8px 36px;font:13px/20px var(--el-font-family);color:#0f172a;text-overflow:ellipsis}
input:focus{background:white;outline:none;border-color:#3b82f6;box-shadow:0 0 0 2px #3b82f626}
input::placeholder{color:#8796aa}
button{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:0;background:transparent;cursor:pointer}
.clear{right:9px;padding:3px;border-radius:4px}
.reset-filters{font-size:12.5px;background:white;color:#475569;border:1px solid #e2e8f0;border-radius:8px;padding:8px 12px}
button:hover{background:#f1f5f9;color:#1e293b}
@media(max-width:540px){.catalog-search{flex-direction:column}}
</style>
