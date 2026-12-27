<template>
  <details class="lookup" @toggle="close">
    <summary><Search :size="15"/>查表项、词根与标准码值<ChevronDown :size="15"/></summary>
    <form @submit.prevent="lookup">
      <input type="search" v-model.trim="term" :disabled="disabled" required maxlength="128" aria-label="检索元数据线索" placeholder="输入一个名称、词根或编码"/>
      <button :disabled="disabled||busy||!term" type="submit">查线索</button>
    </form>
    <p v-if="busy" role="status">正在核对当期可见资料…</p>
    <p v-else-if="error" role="alert">{{error}}</p>
    <template v-else-if="rows">
      <p>{{ rows.length ? '仅供定位，需核对适用范围。' : '未找到当期可用线索。' }}</p>
      <dl v-if="rows.length">
        <div v-for="row in rows" :key="row.label+row.detail"><dt>{{row.label}}</dt><dd>{{row.detail}}</dd></div>
      </dl>
    </template>
  </details>
</template>
<script setup lang="ts">
import {onBeforeUnmount,ref,watch} from 'vue'
import {ChevronDown,Search} from 'lucide-vue-next'
import {http} from '@/api/client'
import {containsSensitiveInput,metadataWarning} from '@/utils/metadataInput'
import {usePageRecheck} from '@/composables/usePageRecheck'
const props=defineProps<{period:string;disabled?:boolean}>()
type Hint={label:string;detail:string}
const term=ref(''),error=ref(''),busy=ref(false),rows=ref<Hint[]>()
let ticket=0
function clear(){++ticket;busy.value=false;error.value='';rows.value=undefined}
function close(event:Event){if(!(event.target as HTMLDetailsElement).open)clear()}
async function lookup(){
  if(props.disabled || !props.period || busy.value || !term.value)return
  if(containsSensitiveInput(term.value)){error.value=metadataWarning;return}
  const id=++ticket
  busy.value=true
  error.value=''
  try{
    const res=await http.get<{data:{hints:Hint[]}}>('/scoped/guidance/suggest',{params:{q:term.value,period:props.period}})
    if(id===ticket)rows.value=res.data.data.hints
  }catch{if(id===ticket)error.value='线索暂不可用，请检查检索词和授权范围。'}
  finally{if(id===ticket)busy.value=false}
}
watch([term,()=>props.period],clear,{flush:'sync'})
usePageRecheck(clear)
onBeforeUnmount(clear)
</script>
<style scoped>
.lookup{margin:17px auto 0;color:#375579;text-align:left;font-size:14px;border-top:1px solid var(--dc-border);padding-top:14px;overflow-wrap:anywhere}
summary,form{display:flex;align-items:center;gap:8px}
summary{cursor:pointer;color:#2355a5;font-weight:600}
summary svg:last-child{margin-left:auto}
.lookup[open] summary svg:last-child{transform:rotate(180deg)}
form{margin:11px 0}
input,button{font:inherit;border-radius:8px;padding:8px 12px}
input{min-width:0;flex:1;border:1px solid #c2d7f5}
button{color:#fff;background:#245fc0;border:0;cursor:pointer}
button:disabled{background:#6781a8;cursor:default}
dl{max-height:300px;overflow:auto;border:1px solid #dae6f6;border-radius:10px;margin:8px 0}
dl div{display:grid;grid-template-columns:minmax(72px,22%) minmax(0,1fr);gap:10px;padding:9px 12px}
dl div+div{border-top:1px solid #e9eef8}
dt{font-weight:650}
dd{margin:0}
</style>
