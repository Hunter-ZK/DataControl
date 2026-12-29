<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { http } from '@/api/client'
import { usePageRecheck } from '@/composables/usePageRecheck'
type Node = {datasetId:string; table:string; fieldId?:string; column?:string}
type Path = {nodes:Node[]; evidence:string[]; types:string[]}
const props=defineProps<{assetId:string;fieldId?:string}>()
const emit=defineEmits<{open:[id:string,field?:string]}>()
const paths=ref<Path[]>([]), mode=ref<''|'upstream'|'downstream'>('')
const busy=ref(false), error=ref(false), offset=ref(0), next=ref<number|null>(null)
let revision=0
function clear(){
  revision++
  paths.value=[]
  offset.value=0
  next.value=null
  error.value=busy.value=false
}
async function load(direction:typeof mode.value, start=0){
  clear()
  mode.value=direction
  if(!direction)return
  busy.value=true
  const token=revision
  try{
    const {data}=await http.get<{data:Path[];nextOffset:number|null}>(
      '/scoped/datasets/'+encodeURIComponent(props.assetId)+'/lineage/paths',
      {params:{direction,fieldId:props.fieldId||undefined,offset:start,limit:20}})
    if(token!==revision)return
    paths.value=data.data
    next.value=data.nextOffset
    offset.value=start
  }catch{if(token===revision)error.value=true}
  finally{if(token===revision)busy.value=false}
}
watch(()=>[props.assetId,props.fieldId],()=>void load(mode.value),{flush:'sync'})
usePageRecheck(()=>load(mode.value,offset.value))
onBeforeUnmount(clear)
</script>
<template>
  <section class="paths" aria-label="两级血缘路径">
    <div class="bar">
      <b>{{fieldId?'字段':'表'}}路径</b>
      <button v-for="(title,key) in {upstream:'追溯两级来源',downstream:'查看两级影响'}" :key="key"
        :aria-pressed="mode===key" @click="load(mode===key?'':key)">{{title}}</button>
    </div>
    <template v-if="mode">
      <p v-if="busy" role="status">正在核对路径权限…</p>
      <p v-else-if="error" role="alert">无法读取授权路径。<button @click="load(mode)">重试</button></p>
      <p v-else-if="!paths.length">没有可见的连续两级{{fieldId?'字段映射':'表关系'}}。</p>
      <template v-else>
        <p>从来源到去向排列。仅含授权范围内的连续{{fieldId?'同一字段映射':'表关系'}}，推断关系需人工核实。</p>
        <div class="path" v-for="(path,i) in paths" :key="i">
          <template v-for="(node,j) in path.nodes" :key="j">
            <span v-if="j" :class="{pending:path.evidence[j-1]!=='CONFIRMED'}">
              {{path.types[j-1]==='DERIVED'?'派生 · ':''}}{{path.evidence[j-1]==='CONFIRMED'?'已确认':path.evidence[j-1]==='INFERRED'?'推断':'待核验'}} →
            </span>
            <button :disabled="node.datasetId===assetId" @click="emit('open',node.datasetId,node.fieldId||undefined)">
              {{node.table}}<strong v-if="node.column">.{{node.column}}</strong>
            </button>
          </template>
        </div>
      </template>
      <div class="bar" v-if="offset || next!==null">
        <button :disabled="!offset" @click="load(mode,offset-20)">上一页</button>第 {{offset/20+1}} 页
        <button :disabled="next===null" @click="load(mode,next??0)">下一页</button>
      </div>
    </template>
  </section>
</template>
<style scoped>
.paths{border:1px solid var(--dc-border);border-radius:10px;padding:10px 14px;line-height:1.6}
.bar,.path{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
b,button:disabled{color:var(--dc-text)}
button{border:none;color:var(--dc-primary-strong);background:transparent;font:inherit;cursor:pointer;padding:5px 8px;border-radius:6px}
button:disabled{cursor:default}
button:hover:not(:disabled),button[aria-pressed=true]{background:var(--dc-primary-soft)}
.path{border-top:1px solid var(--dc-border);padding:8px 0}
.path button{font-family:var(--dc-mono);text-align:left;flex:1 1 130px;overflow-wrap:anywhere}
.path span{font-size:12px;color:var(--dc-success)}.path .pending{color:#97621d}
@media(max-width:720px){.path{display:grid}.path span{padding-left:10px}}
</style>
