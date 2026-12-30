<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronDown, ListChecks } from 'lucide-vue-next'
import type { ScopedColumn } from '@/api/client'
import { kindLabels, fieldGroups } from '@/utils/fieldUsage'
const props=defineProps<{columns:ScopedColumn[];modelValue:string[];disabled:boolean}>()
const emit=defineEmits<{'update:modelValue':[ids:string[]]}>()
const query=ref(''),group=ref(''),onlyChosen=ref(false),page=ref(1),open=ref(false)
const pageSize=12
const selected=computed(()=>new Set(props.modelValue))
const groups=computed(()=>fieldGroups(props.columns))
const matches=computed(()=>{
  const terms=query.value.toLowerCase().split(/[\s,，、;；]+/).filter(Boolean)
  const names=new Set(terms)
  return props.columns.filter(c=>{
    if(onlyChosen.value && !selected.value.has(c.assetId))return false
    if(group.value==='key' ? !(c.isPrimaryKey||c.businessKey) :
      group.value==='period' ? !(c.isBusinessDate||c.partitionOrder) :
      group.value && (c.fieldKind||'unknown')!==group.value)return false
    const key=c.columnName.toLowerCase(),cn=(c.cnName||'').toLowerCase()
    return terms.length>1 ? names.has(key)||names.has(cn) : !terms.length || key.includes(terms[0])||cn.includes(terms[0])
  })
})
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
        <input v-model.trim="query" type="search" aria-label="搜索待选字段" placeholder="搜索字段，或粘贴多个完整字段名（空格、逗号分隔）"/>
        <select v-model="group" aria-label="按字段用途选择">
          <option value="">全部用途</option>
          <option v-for="g in groups" :key="g.key" :value="g.key">{{g.label}} · {{g.count}}</option>
          <option value="key">主键或业务键</option><option value="period">统计日期与分区</option>
        </select>
        <button :aria-pressed="onlyChosen" @click="onlyChosen=!onlyChosen">只看已选</button>
      </div>
      <div class="options">
        <span aria-live="polite">匹配 {{matches.length}} 列</span>
        <button :disabled="disabled || !matches.length" @click="pick(matches,true)">{{filtered?'选中匹配项':'全选'}}</button>
        <button v-if="filtered" :disabled="disabled || !matches.length" @click="pick(matches,true,true)">仅保留匹配项</button>
        <button :disabled="disabled || !matches.length" @click="pick(matches,false)">{{filtered?'移除匹配项':'清空'}}</button>
        <template v-if="last>1">
          <button :disabled="page<=1" @click="page--">上一页</button>{{page}} / {{last}}
          <button :disabled="page>=last" @click="page++">下一页</button>
        </template>
      </div>
      <div class="fields">
        <label v-for="col in visible" :key="col.assetId">
          <input type="checkbox" :checked="selected.has(col.assetId)" :value="col.assetId" :disabled="disabled"
            @change="pick([col],($event.target as HTMLInputElement).checked)"/>
          <span><code>{{col.columnName}}</code>{{col.cnName}} · {{kindLabels[col.fieldKind||'unknown']}}</span>
        </label>
        <p v-if="!visible.length">没有匹配字段，已选字段保持不变。</p>
      </div>
    </template>
  </details>
</template>
<style scoped>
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
