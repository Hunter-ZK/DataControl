<script setup lang="ts">
import {computed,ref} from 'vue'
import type {CodeValue} from '@/api/assetReferences'

const props=defineProps<{items:CodeValue[]; query:string; official?:boolean}>()
const emit=defineEmits<{update:[term:string]}>()
const matches=computed(()=>{
  const term=props.query.trim().toLowerCase()
  return props.items.filter(o=>o.value.toLowerCase().includes(term) || o.name.toLowerCase().includes(term))
})
const batch=ref('')
const tokens=computed(()=>[...new Set(batch.value.split(/[,，、;；\n\t]/).map(v=>v.trim()).filter(Boolean))])
const checks=computed(()=>tokens.value.slice(0,50).map(input=>({
  input, found:props.items.filter(row=>input===row.value || input===row.name),
})))
</script>
<template>
  <section class="values">
    <header><h3>码值与含义</h3>
      <template v-if="items.length">
        <span>{{official?'正式版本':'合成字典'}} · {{matches.length}} / {{items.length}} 项</span>
        <input :value="query" @input="emit('update',($event.target as HTMLInputElement).value)" type="search"
          aria-label="筛选码值" maxlength="128" placeholder="按代码或含义筛选">
      </template>
    </header>
    <div v-if="matches.length" class="value-list">
      <div v-for="row in matches" :key="row.value"><code>{{row.value}}</code><span>{{row.name}}</span></div>
    </div>
    <p v-else-if="items.length">没有匹配的码值。<button @click="emit('update','')">查看所有码值</button></p>
    <p v-else>暂无获授权的码值明细。可在上方临时核对 Excel 码表，或在下方查看字段引用。</p>
    <details v-if="items.length" class="bulk">
      <summary>批量核对编码或含义</summary>
      <p>按完整字典逐项精确匹配，区分大小写并保留前导零。仅在本页核对，勿填业务明细。</p>
      <textarea v-model="batch" rows="2" maxlength="1600" aria-label="待核对的编码或含义"
        placeholder="每行一项，或用逗号分隔。最多 50 项。"/>
      <p v-if="tokens.length>50" role="alert">超过 50 个不同输入，已暂停核对，请分批输入。</p>
      <div v-else-if="checks.length" aria-live="polite">
        <p>核对 {{checks.length}} 项 · 未匹配 {{checks.filter(row=>!row.found.length).length}} 项 · 多项匹配 {{checks.filter(row=>row.found.length>1).length}} 项</p>
        <ul>
          <li v-for="row in checks" :key="row.input" :class="{warn:row.found.length!==1}">
            <code>{{row.input}}</code>
            <span v-if="row.found.length">{{row.found.map(r=>r.value+' · '+r.name).join(' / ')}}</span>
            <span v-else>本码表未匹配</span>
          </li>
        </ul>
      </div>
    </details>
  </section>
</template>
<style scoped>
.values{margin-top:15px}
h3,p{margin:0}
h3{font-size:15px;color:var(--dc-text)}
.values,textarea,input{color:var(--dc-text-2);font-size:13px}
header,.value-list>div,li{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header{margin-bottom:12px}
header span{margin-right:auto}
input,textarea{outline-offset:2px;border:1px solid var(--dc-border-strong);border-radius:7px;max-width:100%;padding:8px 10px;background:white;font-family:inherit}
.value-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr));gap:8px;max-height:330px;overflow:auto}
.value-list>div{border:1px solid #e0eaf9;padding:11px 13px;font-size:14px;background:#f7faff;border-radius:7px;color:var(--dc-text)}
.value-list code{font-size:15px;color:var(--dc-primary-strong);font-weight:700}
button,summary{cursor:pointer;color:var(--dc-primary-strong);font:inherit;border:0;background:transparent}
.bulk{border-bottom:1px solid var(--dc-border);padding:12px 0}
.bulk p{margin:8px 0}
textarea{display:block;width:100%;resize:vertical}
ul{list-style:none;margin:0;padding:0;max-height:240px;overflow:auto}
li{padding:5px 10px;background:#f9fbff;border-top:1px solid #fff}
li code{min-width:80px}
.warn{color:#825a09;background:#fff8e5}
</style>
