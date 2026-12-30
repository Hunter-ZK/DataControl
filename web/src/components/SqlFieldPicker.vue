<script setup lang="ts">
import { fieldKind } from '@/utils/fieldUsage'
import { computed, ref, watch } from 'vue'
import { ChevronDown, ListChecks } from 'lucide-vue-next'
import type { ScopedColumn } from '@/api/client'
import { kindLabels, fieldGroups } from '@/utils/fieldUsage'
const props=defineProps<{columns:ScopedColumn[];modelValue:string[];disabled:boolean;aggregate?:boolean}>()
const emit=defineEmits<{'update:modelValue':[ids:string[]]}>()
const query=ref(''),group=ref(''),onlyChosen=ref(false),page=ref(1),open=ref(false)
const pageSize=12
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
watch(last,n=>page.value=Math.min(n,page.value))
function pick(cols:ScopedColumn[],add:boolean,replace=false){
  if(props.disabled)return
  const next=new Set(replace?[]:props.modelValue)
  for(const c of cols)if(add)next.add(c.assetId);else next.delete(c.assetId)
  emit('update:modelValue',[...next])
}
</script>

<template>
  <details class="picker" @toggle="open=($event.target as HTMLDetailsElement).open">
    <summary><ListChecks :size="16"/>选择字段 <span>已选 {{ modelValue.length }} / {{ columns.length }}</span><ChevronDown :size="15"/></summary>
    <template v-if="open">
      <div class="options">
        <input v-model.trim="query" type="search" aria-label="搜索待选字段" @paste="pasteColumns" placeholder="搜索字段，或粘贴 Excel 字段列、逗号分隔的字段名"/>
        <select v-model="group" aria-label="按字段用途选择">
          <option value="">全部用途</option>
          <option v-for="g in groups" :key="g.key" :value="g.key">{{g.label}} · {{g.count}}</option>
          <option value="period">统计日期与分区</option>
        </select>
        <button :aria-pressed="onlyChosen" @click="onlyChosen=!onlyChosen">只看已选</button>
      </div>
      <p v-if="problems.length" class="warning" role="alert">{{problems.join('。')}}。请修改名单或按英文名逐列勾选，已选字段未变。</p>
      <div class="options">
        <span aria-live="polite">匹配 {{matches.length}} 列</span>
        <button :disabled="noBatch" @click="pick(matches,true)">{{filtered?'选中匹配项':'全选'}}</button>
        <button v-if="filtered" :disabled="noBatch" @click="pick(matches,true,true)">仅保留匹配项</button>
        <button :disabled="noBatch" @click="pick(matches,false)">{{filtered?'移除匹配项':'清空'}}</button>
        <template v-if="last>1">
          <button :disabled="page<=1" @click="page--">上一页</button>{{page}} / {{last}}
          <button :disabled="page>=last" @click="page++">下一页</button>
        </template>
      </div>
      <div class="fields">
        <label v-for="col in visible" :key="col.assetId">
          <input type="checkbox" :checked="selected.has(col.assetId)" :value="col.assetId" :disabled="disabled"
            @change="pick([col],($event.target as HTMLInputElement).checked)"/>
          <span><code>{{col.columnName}}</code>{{col.cnName}} · {{aggregate?(col.fieldInfo?.aggregation?aggregation[col.fieldInfo.aggregation]:'分组'):kindLabels[fieldKind(col)]}}</span>
        </label>
        <p v-if="!visible.length">没有匹配字段，已选字段保持不变。</p>
      </div>
    </template>
  </details>
</template>
<style scoped>
.warning{margin:0 14px 10px;padding:8px;border-radius:6px;background:#fff8e7;color:#805216;overflow-wrap:anywhere;line-height:1.6}
.picker{border:1px solid var(--dc-border);border-radius:10px;overflow:hidden}
.options,summary{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
summary{padding:10px 14px;cursor:pointer;font-weight:650;color:var(--dc-text);list-style:none}
summary::-webkit-details-marker{display:none}
summary span{font-size:12px;margin-left:auto;font-weight:500;color:var(--dc-text-2)}
details[open] summary svg:last-child{transform:rotate(180deg)}
.options{padding:0 14px 8px}.options input,.options select{border:1px solid var(--dc-border);border-radius:7px;padding:7px;font:inherit;color:var(--dc-text);background:white}
.options input{flex:1;min-width:160px}
button{cursor:pointer;font:inherit;background:transparent;color:var(--dc-primary-strong);border:0;border-radius:7px;padding:6px 9px}
button:hover:not(:disabled),button[aria-pressed=true]{background:var(--dc-primary-soft)}button:disabled{opacity:.5;cursor:default}
.fields{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,210px),1fr));max-height:220px;overflow:auto;padding:0 10px 10px;gap:4px}
.fields label{cursor:pointer;display:flex;align-items:center;gap:9px;padding:7px;overflow-wrap:anywhere;border-radius:8px;font-size:12px}
.fields label:hover{background:var(--dc-surface-soft)}.fields input{accent-color:var(--dc-primary)}
.fields code{display:block;color:var(--dc-text);font-size:13px;margin-bottom:3px}
</style>
