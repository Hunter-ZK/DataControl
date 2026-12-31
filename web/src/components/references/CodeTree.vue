<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ChevronRight, List, Network} from 'lucide-vue-next'
import type {CodeValue} from '@/api/assetReferences'
const props=defineProps<{items:CodeValue[];query:string}>()
const emit=defineEmits<{clear:[]}>()
const page=ref(1), size=ref(20), tree=ref(true), focus=ref('')
const expanded=ref(new Set<string>())
const index=computed(()=>{
  const byId=new Map(props.items.map(r=>[r.value,r]))
  const children=new Map<string,CodeValue[]>()
  for(const row of props.items){
    const key=row.parentValue && byId.has(row.parentValue)?row.parentValue:''
    if(!children.has(key))children.set(key,[])
    children.get(key)!.push(row)
  }
  return {byId,children}
})
const hierarchical=computed(()=>index.value.children.size>1)
const term=computed(()=>props.query.toLowerCase().trim())
const outline=computed(()=>tree.value && hierarchical.value && !term.value)
function ancestors(row:CodeValue){
  const path:CodeValue[]=[],seen=new Set([row.value])
  let parent=row.parentValue
  while(parent&&!seen.has(parent)){
    const item=index.value.byId.get(parent)
    if(!item)break
    seen.add(parent)
    path.push(item)
    parent=item.parentValue
  }
  return path.reverse()
}
const visible=computed(()=>{
  if(!outline.value)return props.items.filter(r=>!term.value||r.value.toLowerCase().includes(term.value)||
    r.name.toLowerCase().includes(term.value)).map(row=>({row,depth:0}))
  const {children}=index.value
  const stack=(children.get('')||[]).map(row=>({row,depth:0})).reverse()
  const rows:typeof stack=[]
  while(stack.length){
    const node=stack.pop()!
    rows.push(node)
    if(!expanded.value.has(node.row.value))continue
    const next=children.get(node.row.value)||[]
    for(let i=next.length-1;i>=0;i--)stack.push({row:next[i],depth:node.depth+1})
  }
  return rows
})
const pages=computed(()=>Math.max(1,Math.ceil(visible.value.length/size.value)))
const slice=computed(()=>visible.value.slice((page.value-1)*size.value,page.value*size.value))
function toggle(id:string){
  if(expanded.value.has(id))expanded.value.delete(id)
  else expanded.value.add(id)
}
function locate(row:CodeValue){
  ancestors(row).forEach(r=>expanded.value.add(r.value))
  focus.value=row.value
  tree.value=true
  emit('clear')
}
watch(()=>props.items,()=>{
  expanded.value=new Set()
  const first=index.value.children.get('')?.find(r=>index.value.children.has(r.value))
  if(first)expanded.value.add(first.value)
  focus.value=''
  page.value=1
},{immediate:true})
watch([term,tree,size],()=>{
  if(term.value||!tree.value)focus.value=''
  const at=visible.value.findIndex(r=>r.row.value===focus.value)
  page.value=at<0?1:Math.floor(at/size.value)+1
})
watch(pages,n=>page.value=Math.min(page.value,n))
</script>

<template>
  <div class="codes">
    <div class="rail">
      <template v-if="hierarchical">
        <button :aria-pressed="outline" @click="tree=true;emit('clear')"><Network :size="15"/>层级</button>
        <button :aria-pressed="!outline" @click="tree=false"><List :size="15"/>列表</button>
        <button v-if="outline" @click="expanded.clear();page=1;focus=''">全部收起</button>
      </template>
      <span>{{outline?'已展开':'匹配'}} {{visible.length}} 项</span>
      <select v-model="size" aria-label="每页码值数"><option v-for="n in [20,50,100]" :key="n" :value="n">{{n}} 项 / 页</option></select>
    </div>
    <div class="scroll value-list" :key="page">
      <div v-for="{row,depth} in slice" :key="row.value" class="entry" :class="{highlight:focus===row.value}">
        <div :style="{paddingLeft:Math.min(8,depth)*16+'px'}">
          <button v-if="outline&&index.children.has(row.value)" :aria-expanded="expanded.has(row.value)"
            :aria-label="'展开或收起 '+row.name" @click="toggle(row.value)"><ChevronRight :size="16"/></button>
          <i v-else-if="outline"/>
          <code>{{row.value}}</code>
        </div>
        <div>{{row.name}}<small v-if="hierarchical&&(!outline||depth>8||row.value===focus)">{{ancestors(row).map(r=>r.name).join(' / ')}}</small></div>
        <button v-if="hierarchical&&!outline" @click="locate(row)">定位</button>
        <small v-else-if="outline">{{depth+1}} 级</small>
      </div>
    </div>
    <div v-if="pages>1" class="rail">
      <button :disabled="page<=1" @click="page--">上一页</button>
      <input aria-label="跳转页码" type="number" min="1" :max="pages" :value="page"
        @change="page=Math.min(pages,Math.max(1,Math.floor(Number(($event.target as HTMLInputElement).value)||1)))">
      / {{pages}} 页
      <button :disabled="page>=pages" @click="page++">下一页</button>
    </div>
  </div>
</template>
<style scoped>
.codes{font-size:13px}
.rail,.entry>div:first-child,button{display:flex;align-items:center}
.rail{gap:8px;flex-wrap:wrap;margin:8px 0;justify-content:flex-end}
.rail span{margin-left:auto}
button,select,input{background:white;border:1px solid #dce6f5;border-radius:7px;padding:6px 9px;gap:5px;cursor:pointer;color:#315989;font:inherit}
input{width:72px}
button:disabled{opacity:.5;cursor:default}
button[aria-pressed=true],button:hover,.entry.highlight{background:#e6f0ff;color:#135ec9}
.scroll{max-height:420px;overflow:auto;border:1px solid #e1eafa;border-radius:9px}
.entry{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr) auto;align-items:center;padding:9px 12px;gap:12px;overflow-wrap:anywhere}
.entry:nth-child(even):not(.highlight){background:#f6f9fe}
.entry>div:first-child button,i{width:26px;flex:none;border:none;padding:4px;background:none}
button[aria-expanded=true] svg{transform:rotate(90deg)}
small{display:block;color:#647894;font-size:12px}
code{font-size:14px;color:#205ab7;font-weight:650;min-width:0}
</style>
