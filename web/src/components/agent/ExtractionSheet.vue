<template>
  <section class="sheet" aria-label="取数需求单">
    <header>
      <button ref="toggleButton" class="toggle" :aria-expanded="expanded" @click="toggle">
        <ClipboardList :size="16"/>取数需求单 · {{refs.length}} 项<ChevronDown :size="15" :class="{up:expanded}"/>
      </button>
      <small role="status">{{message || '各页的核对结果可加入同一份需求单，仅在当前页面保留。'}}</small>
      <button v-if="refs.length" :disabled="busy" @click="verify('export')"><Download :size="15"/>重验并导出</button>
    </header>
    <div v-if="expanded" class="body">
      <label>需求描述
        <input v-model="note" :disabled="busy" type="text" maxlength="300" placeholder="选填，仅写业务范围，不要填写真实数据或凭据"/>
      </label>
      <p>统计日 {{day}} · 更改统计日将清空需求单。每项依据单独核验，未验证跨表一致性。</p>
      <p v-if="!refs.length">在已确认的表项、复用判断、已核验的关联草案或本人已复核的字段定位结果中选择“加入需求单”。</p>
      <article v-for="(ref,i) in refs" :key="key(ref)">
        <div class="row">
          <b>{{i+1}}. {{sources[ref.kind]}} {{rows[i]?.title}}</b>
          <button v-if="rows[i]?.report" :disabled="busy" @click="verify('report',i)">核对报送口径</button>
          <button v-if="rows[i]?.field && canInspect" :disabled="busy" @click="verify('contract',i)">核对来源表关联</button>
          <button v-if="rows[i]?.field && canWork" :disabled="busy" @click="verify('work',i)">带入字段定位</button>
          <button :aria-label="'移除第 '+(i+1)+' 项'" @click="remove(i)"><X :size="14"/>移除</button>
        </div>
        <template v-if="rows[i]">
          <p v-for="(fact,j) in rows[i].facts" :key="'f'+j">{{fact}}</p>
          <p class="gap" v-for="(gap,j) in rows[i].gaps" :key="'g'+j">待核对 · {{gap}}</p>
        </template>
      </article>
      <ComposePlans v-if="canCompose && !busy && rows.length===refs.length" :day="day" :items="refs"/>
      <footer v-if="refs.length">
        <button :disabled="busy" @click="verify('preview')"><RefreshCw :size="14"/>重新核验</button>
        <button @click="clear()">清空需求单</button>
      </footer>
    </div>
    <p v-if="error" class="gap" role="alert">{{error}}</p>
  </section>
</template>

<script setup lang="ts">
import ComposePlans from './ComposePlans.vue'
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ClipboardList, ChevronDown, Download, RefreshCw, X } from 'lucide-vue-next'
import { type Reference, type ReportBinding, type SourceField, type Section, sources, resolveReference, specification } from '@/api/extractionSpec'
import type { GuidanceStatus } from '@/api/guidance'
import { http } from '@/api/client'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'

const props=defineProps<{day:string;canInspect:boolean;canWork:boolean;canCompose?:boolean}>()
const emit=defineEmits<{report:[item:ReportBinding];carry:[target:'work'|'contract', field:SourceField]}>()
const toggleButton=ref<HTMLButtonElement>()
const key=(entry:Reference)=>JSON.stringify([entry.kind,entry.id,entry.kind==='metric'?entry.key:null])
const refs=ref<Reference[]>([]),rows=ref<Section[]>([])
const note=ref(''),message=ref(''),error=ref('')
const busy=ref(false),expanded=ref(false)
let current:AbortController | undefined
let timer:ReturnType<typeof setTimeout>|undefined
function invalidate(){
  current?.abort()
  current=undefined
  clearTimeout(timer)
  rows.value=[]
  busy.value=false
  message.value=error.value=''
}
function clear(){
  invalidate()
  refs.value=[]
  note.value=''
  expanded.value=false
}
function toggle(){
  expanded.value=!expanded.value
  if(expanded.value && refs.value.length)void verify('preview')
  else invalidate()
}
function remove(index:number){
  invalidate()
  refs.value.splice(index,1)
  if(refs.value.length)void verify('preview')
}
function add(entry:Reference){
  if(!props.day || entry.period!==props.day){error.value='统计日不一致，请重新核对。';return}
  const old=refs.value.findIndex(x=>key(x)===key(entry))
  if(old<0 && refs.value.length>=8){error.value='每单最多 8 项，请先移除不需要的依据。';return}
  if(old>=0)refs.value[old]=entry
  else refs.value.push(entry)
  expanded.value=true
  void nextTick(()=>toggleButton.value?.focus())
  void verify('preview')
}
defineExpose({add})
function download(text:string){
  const url=URL.createObjectURL(new Blob(['\uFEFF',text],{type:'text/plain;charset=utf-8'}))
  const link=document.createElement('a')
  link.href=url
  link.download='取数需求单_'+props.day+'.txt'
  try{link.click()}finally{setTimeout(()=>URL.revokeObjectURL(url),1000)}
}
async function verify(action:'preview'|'export'|'work'|'contract'|'report', index=0){
  invalidate()
  if(!refs.value.length)return
  if(containsSensitiveInput(note.value)){error.value=metadataWarning;expanded.value=true;return}
  current=new AbortController()
  const signal=current.signal
  busy.value=true
  message.value='正在核对当前权限、统计日和版本…'
  try {
    const status=(await http.get<{data:GuidanceStatus}>('/scoped/guidance/status',{signal})).data.data
    if(signal.aborted)return
    const sections:Section[]=[]
    for(const [i,entry] of refs.value.entries()){
      try{sections.push(await resolveReference(entry,props.day,status,signal))}
      catch{
        if(!signal.aborted){
          error.value='第 '+(i+1)+' 项未通过复核。请检查权限与版本，重试或移除后重新添加。'
          expanded.value=true
          message.value=''
        }
        return
      }
      if(signal.aborted)return
    }
    const text=specification(props.day,note.value,sections)
    if(action==='export'){
      download(text)
      message.value='已生成需求单。未导出 SQL 或业务数据。'
    }else if(action==='report'){
      const item=sections[index]?.report
      if(!item)throw Error('不可用')
      emit('report',item)
      expanded.value=false
      message.value='已带入报送表项，请核对当期依据。'
    }else if(action==='work'||action==='contract'){
      const field=sections[index]?.field
      if(!field || !(action==='work'?props.canWork:props.canInspect))throw Error('不可用')
      emit('carry',action,field)
      expanded.value=false
      message.value='已带入来源，请在当前页核对权限与字段。'
    }else message.value='已核对 '+sections.length+' 项 · 仅本页保留，离开前请导出。'
    if(expanded.value){
      rows.value=sections
      const ttl=Math.min(5*60000,...sections.map(s=>(s.expires??Infinity)-Date.now()))
      timer=setTimeout(()=>{invalidate();expanded.value=false;message.value='预览已收起，请重新核验。'},ttl)
    }
  }catch{
    if(!signal.aborted){message.value='';error.value='操作未完成。请核对授权、统计日或回执有效期后重试。'}
  }finally{if(!signal.aborted)busy.value=false}
}
watch(()=>props.day,()=>{
  if(refs.value.length || note.value){clear();message.value='统计日已改变，原需求单已清空。'}
},{flush:'sync'})
usePageRecheck(()=>{
  invalidate()
  if(expanded.value && refs.value.length)void verify('preview')
})
onBeforeUnmount(invalidate)
</script>
<style scoped>
.sheet{background:#f7faff;border:1px solid #d6e3f7;border-radius:11px;font-size:13px;color:var(--dc-text-2);margin-bottom:12px;flex:none;overflow-wrap:anywhere}
header,.row,button,label,footer{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header{padding:5px 12px}
button{cursor:pointer;background:transparent;border:0;padding:5px 6px;font:inherit;color:var(--dc-primary-strong);border-radius:6px}
button:hover{background:#e2edff}button:disabled{opacity:.6;cursor:progress}
.toggle{font-weight:650;scroll-margin-top:110px}.up{transform:rotate(180deg)}
small{flex:1 1 180px;font-size:12px}
.body{max-height:32vh;overflow:auto;border-top:1px solid #d6e3f7;background:white;padding:13px 17px;border-radius:0 0 11px 11px}
article,footer{border-top:1px solid var(--dc-border);padding-top:8px;margin-top:9px}
b{color:var(--dc-text);margin-right:auto}
input{flex:1 1 180px;min-width:0;border:1px solid var(--dc-border-strong);border-radius:7px;padding:7px 9px;font:inherit}
p{margin:5px 0;line-height:1.6}.gap{color:#944b12}
.sheet>.gap{padding:0 16px 4px}
@media(max-width:720px){header{gap:4px}small{order:3;flex-basis:100%}.toggle{margin-right:auto}}
</style>
