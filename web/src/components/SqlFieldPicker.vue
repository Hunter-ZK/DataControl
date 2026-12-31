<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ClipboardPaste, Search } from 'lucide-vue-next'
import type { ScopedColumn } from '@/api/client'
import { fieldKind, kindLabels, fieldGroups } from '@/utils/fieldUsage'
const props=defineProps<{columns:ScopedColumn[];modelValue:string[];disabled:boolean;aggregate?:boolean}>()
const emit=defineEmits<{'update:modelValue':[ids:string[]]}>()
const query=ref(''),group=ref(''),onlyChosen=ref(false),page=ref(1)
const fullNames=ref(false), pasting=ref(false), list=ref<HTMLElement>()
const pageSize=50
const selected=computed(()=>new Set(props.modelValue))
const aggregation={sum:'求和',weighted:'加权平均',distinct:'去重计数',count:'非空计数'}
const groups=computed(()=>fieldGroups(props.columns))
function pasteColumns(event:ClipboardEvent){
  const text=event.clipboardData?.getData('text/plain')
  if(!text || !/[\t\r\n]/.test(text))return
  // Single-line inputs otherwise concatenate Excel rows before Vue sees the value.
  event.preventDefault()
  const input=event.target as HTMLInputElement
  input.setRangeText(text.trim().replace(/[\t\r\n]+/g,', '),input.selectionStart||0,input.selectionEnd||0,'end')
  query.value=input.value.trim()
}
const terms=computed(()=>query.value.toLowerCase().split(/[\s,，、;；]+/).filter(Boolean))
const matches=computed(()=>{
  const names=new Set(terms.value)
  return props.columns.filter(c=>{
    if(onlyChosen.value && !selected.value.has(c.assetId))return false
    if(group.value==='period' ? !(c.isBusinessDate||c.partitionOrder) :
      group.value && fieldKind(c)!==group.value)return false
    const key=c.columnName.toLowerCase(),cn=(c.cnName||'').toLowerCase()
    return terms.value.length>1 ? names.has(key)||names.has(cn) : !terms.value.length || key.includes(terms.value[0])||cn.includes(terms.value[0])
  })
})
const problems=computed(()=>{
  if(terms.value.length<2)return []
  const counts=new Map<string,number>()
  for(const col of matches.value){
    for(const name of new Set([col.columnName.toLowerCase(),col.cnName?.toLowerCase()])){
      if(name)counts.set(name,(counts.get(name)||0)+1)
    }
  }
  const names=[...new Set(terms.value)]
  const missing=names.filter(name=>!counts.has(name))
  const repeated=names.filter(name=>(counts.get(name)||0)>1)
  const explain=(label:string,items:string[])=>items.length?label+' '+items.length+' 项 · '+items.slice(0,5).join('、')+(items.length>5?'…':''):''
  return [explain('当前范围未匹配',missing),explain('同名多列',repeated)].filter(Boolean)
})
const noBatch=computed(()=>props.disabled || !matches.value.length || problems.value.length>0)
const last=computed(()=>Math.max(1,Math.ceil(matches.value.length/pageSize)))
const visible=computed(()=>matches.value.slice((page.value-1)*pageSize,page.value*pageSize))
const filtered=computed(()=>!!(query.value||group.value||onlyChosen.value))
watch([query,group,onlyChosen],()=>page.value=1)
watch([page,query,group,onlyChosen],()=>{if(list.value)list.value.scrollTop=0},{flush:'post'})
watch(last,n=>page.value=Math.min(n,page.value))
function pick(cols:ScopedColumn[],add:boolean,replace=false){
  if(props.disabled)return
  const next=new Set(replace?[]:props.modelValue)
  for(const c of cols)if(add)next.add(c.assetId);else next.delete(c.assetId)
  emit('update:modelValue',[...next])
}
const pasted=ref('')
const pasteResult=computed(()=>{
  const found=new Set<ScopedColumn>()
  const invalid:string[]=[]
  const lookup=new Map<string,Set<ScopedColumn>>()
  for(const c of props.columns){
    for(const name of [c.columnName,c.cnName]){
      if(!name)continue
      const key=name.trim().toLowerCase()
      if(!lookup.has(key))lookup.set(key,new Set())
      lookup.get(key)!.add(c)
    }
  }
  for(const name of new Set(pasted.value.trim().toLowerCase().split(/[\s,，、;；]+/).filter(Boolean))){
    const items=lookup.get(name)
    if(items?.size===1)items.forEach(c=>found.add(c))
    else invalid.push(name)
  }
  return {found:[...found],invalid}
})
function applyPaste(){
  if(props.disabled||!pasteResult.value.found.length||pasteResult.value.invalid.length)return
  pick(pasteResult.value.found,true,true)
  query.value=group.value=pasted.value=''
  pasting.value=false
  onlyChosen.value=true
  page.value=1
}
</script>
<template>
  <section class="picker" aria-label="选择字段">
    <header>
      <strong>选择字段 ({{modelValue.length}}/{{columns.length}})</strong>
      <button v-if="aggregate" :disabled="disabled" class="accent" @click="pick(columns.filter(c=>c.fieldInfo?.aggregation),true,true)">聚合推荐</button>
      <button :disabled="disabled" @click="pick(columns,true)">全选</button>
      <button :disabled="disabled" @click="pick(columns,false)">清空</button>
      <button class="accent" :aria-expanded="pasting" @click="pasting=!pasting"><ClipboardPaste :size="13"/>粘贴列</button>
    </header>
    <div class="paste" v-if="pasting">
      <textarea v-model="pasted" aria-label="粘贴字段清单" rows="3" placeholder="粘贴 Excel 列名或中文名，用逗号、空格或换行分隔"/>
      <p v-if="pasteResult.invalid.length" role="alert">未匹配或同名 {{pasteResult.invalid.length}} 项，请核对 {{pasteResult.invalid.slice(0,4).join('、')}}</p>
      <div class="tools">
        <span>匹配 {{pasteResult.found.length}} 个字段</span>
        <button @click="pasting=false">取消</button>
        <button class="accent" :disabled="disabled||!!pasteResult.invalid.length||!pasteResult.found.length" @click="applyPaste">用清单替换已选</button>
      </div>
    </div>
    <div class="filter">
      <label><Search :size="14"/><input v-model.trim="query" type="search" aria-label="搜索待选字段" @paste="pasteColumns" placeholder="过滤字段名、中文名"/></label>
      <select v-model="group" aria-label="按字段用途选择">
        <option value="">全部用途</option>
        <option v-for="g in groups" :key="g.key" :value="g.key">{{g.label}} · {{g.count}}</option>
        <option value="period">统计日期与分区</option>
      </select>
    </div>
    <div class="tools filters">
      <span aria-live="polite">匹配 {{matches.length}} 列</span>
      <button :aria-pressed="onlyChosen" @click="onlyChosen=!onlyChosen">只看已选</button>
      <button :aria-pressed="fullNames" @click="fullNames=!fullNames">{{fullNames?'紧凑显示':'显示全名'}}</button>
    </div>
    <p v-if="problems.length" class="warning" role="alert">{{problems.join('。')}}。请核对清单或逐列勾选。</p>
    <div class="tools batch" v-if="filtered">
      <button :disabled="noBatch" @click="pick(matches,true)">选中匹配项</button>
      <button :disabled="noBatch" @click="pick(matches,true,true)">仅保留匹配项</button>
      <button :disabled="noBatch" @click="pick(matches,false)">移除匹配项</button>
    </div>
    <div class="fields" ref="list" :class="{full:fullNames}">
      <label v-for="col in visible" :key="col.assetId" :class="{chosen:selected.has(col.assetId)}"
        :title="[col.columnName,col.cnName,col.dataType].filter(Boolean).join(' · ')">
        <input type="checkbox" :checked="selected.has(col.assetId)" :value="col.assetId" :disabled="disabled"
          @change="pick([col],($event.target as HTMLInputElement).checked)"/>
        <span class="names"><code>{{col.columnName}}</code><span>{{col.cnName||'—'}}</span></span>
        <small v-if="col.fieldInfo?.aggregation">{{aggregation[col.fieldInfo.aggregation]}}</small>
        <small class="group" v-else-if="aggregate">分组</small>
        <i :data-kind="fieldKind(col)" :title="kindLabels[fieldKind(col)]" :aria-label="kindLabels[fieldKind(col)]" role="img"/>
      </label>
      <p v-if="!visible.length">没有匹配字段。</p>
    </div>
    <footer v-if="last>1">
      <button :disabled="page<=1" @click="page--">上一页</button>{{page}} / {{last}}
      <button :disabled="page>=last" @click="page++">下一页</button>
    </footer>
  </section>
</template>
<style scoped>
.picker{container-type:inline-size;min-width:0;border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;background:white;font:12px/1.5 var(--el-font-family);font-variant-numeric:tabular-nums}
header,.tools,.filter,footer,button,.fields label,.names{display:flex;align-items:center;gap:8px}
header,.tools,footer{flex-wrap:wrap}
header{padding:8px 12px;background:#f8fafccc;border-bottom:1px solid #f1f5f9}
strong,.tools span{margin-right:auto}
strong{color:#334155;font-size:12px;font-weight:600}
button{cursor:pointer;gap:3px;font:inherit;font-size:11.5px;font-weight:500;background:none;border:0;border-radius:4px;color:#475569;padding:2px}
button:hover:enabled,button[aria-pressed=true],.accent{color:#2563eb}
button[aria-pressed=true]{background:#eff6ff}
button:disabled{opacity:.45;cursor:default}
.filter{padding:9px 12px 6px}
.filter label{flex:1;min-width:0;position:relative}
.filter svg{position:absolute;top:50%;transform:translateY(-50%);left:8px;color:#94a3b8;pointer-events:none}
.filter input,select,textarea{box-sizing:border-box;min-width:0;border:1px solid #e2e8f0;border-radius:6px;background:white;color:#334155;font:inherit;padding:6px 8px}
.filter input{padding-left:28px;width:100%;text-overflow:ellipsis}
select{max-width:37%;height:32px;text-overflow:ellipsis}
textarea{resize:vertical;width:100%}
.paste,.batch{padding:9px 12px;background:#eff6ff80}
.filters{font-size:11.5px;color:#64748b;padding:0 12px 6px}
.filters button{padding:2px 5px}
.batch button{color:#1d4ed8}
.fields{max-height:260px;overflow:auto;scrollbar-width:thin;border-top:1px solid #f1f5f9;overscroll-behavior:contain}
.fields label{cursor:pointer;padding:7px 12px;gap:8px;min-height:32px;box-sizing:border-box}
.fields .chosen{background:#eff6ff75}
.fields label:hover,.fields label:focus-within{background:#dbeafe99}
.fields input{flex:none;width:14px;height:14px;accent-color:#2563eb;margin:0;cursor:inherit}
.names{flex:1;min-width:0}
.names>*{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#64748b}
.names code{font:500 12px/1.5 var(--dc-mono);color:#0f172a;flex:0 1 auto}
.names span{flex:1 0 36%}
.full .names{display:grid;grid-template-columns:minmax(0,1fr);gap:2px}
.full .names>*{white-space:normal;overflow-wrap:anywhere}
small{flex:none;background:#d1fae5;color:#047857;border-radius:4px;font-size:10.5px;padding:0 5px}
small.group{color:#475569;background:#e2e8f0}
i{width:6px;height:6px;flex:none;border-radius:50%;background:var(--dot)}
p{padding:8px 12px;margin:0}
.warning,.paste p{background:#fffbeb;color:#92400e;overflow-wrap:anywhere}
footer{justify-content:center;padding:6px 12px;border-top:1px solid #e2e8f0;gap:14px}
@container(max-width:310px){.names{display:grid;grid-template-columns:minmax(0,1fr);gap:1px}.fields label{padding-inline:8px}.filter{flex-wrap:wrap}.filter label{flex-basis:100%}select{max-width:100%;width:100%}}
</style>
