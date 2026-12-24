<template>
  <section class="relation">
    <header><h3>表级血缘</h3><span>已授权的直接关系 · 虚线为推断或待核验</span></header>
    <p v-if="status==='loading'">正在读取关联表…</p>
    <p v-else-if="status==='error'" role="alert">关联表加载失败 <el-button link type="primary" @click="emit('retry')">重试关联表</el-button></p>
    <p v-else-if="!edges.length" class="dc-empty">暂无可见直接关联</p>
    <div v-else class="chart">
      <template v-for="lane in lanes" :key="lane.label">
        <div class="lane"><small>{{lane.label}}</small>
          <div v-if="lane.center" class="node center"><Database :size="20"/><b>{{row.bizName}}</b><code>{{row.tableName}}</code></div>
          <template v-else>
            <button v-for="link in lane.items" :key="link.id" class="node" :class="{maybe:link.proof!=='已确认'}" @click="emit('open',link.id)">
              <small>{{link.proof}} ↗</small><b>{{link.name}}</b><code>{{link.table}}</code>
            </button>
            <p v-if="!lane.items.length">暂无已授权记录</p>
          </template>
        </div>
      </template>
    </div>
    <header><h3>字段级血缘</h3><el-input v-model="term" clearable placeholder="筛选字段关系" /></header>
    <p v-if="row.fieldLinksTruncated">只显示前 200 条直接映射。</p>
    <article v-for="(link,i) in fields" :key="i">
      <button @click="go(link.source)">{{link.source.table}}.{{link.source.column}}</button><ArrowRight :size="18"/>
      <button @click="go(link.target)">{{link.target.table}}.{{link.target.column}}</button>
      <small>{{link.evidence==='CONFIRMED'?'已确认':link.evidence==='INFERRED'?'推断':'待核验'}}</small>
    </article>
    <p v-if="!fields.length" class="dc-empty">未查到授权范围内的字段映射。</p>
  </section>
</template>
<script setup lang="ts">
import {computed,ref} from 'vue'
import {Database, ArrowRight} from 'lucide-vue-next'
import type {ScopedDatasetDetail,ScopedFieldEnd} from '@/api/client'
const props=defineProps<{row:ScopedDatasetDetail;edges:{id:string;name:string;table:string;direction:string;proof:string}[];status:string}>()
const emit=defineEmits<{open:[id:string,field?:string]}>()
const term=ref('')
function go(endpoint:ScopedFieldEnd){emit('open',endpoint.datasetId,endpoint.id)}
const lanes=computed(()=>[
  {label:'上游来源 →',center:false,items:props.edges.filter(e=>e.direction.startsWith('上游'))},
  {label:'当前数据集',center:true,items:[]},
  {label:'→ 下游使用',center:false,items:props.edges.filter(e=>e.direction.startsWith('下游'))},
])
const fields=computed(()=>(props.row.fieldLinks||[]).filter(f=>
  [f.source,f.target].some(e=>(e.table+'.'+e.column).toLowerCase().includes(term.value.trim().toLowerCase()))))
</script>
<style scoped>
.relation{color:var(--dc-text-2);font-size:13px}
header,article{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
h3{color:var(--dc-text);font-size:15px}.el-input{max-width:190px}
.chart{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:18px;gap:20px;background:radial-gradient(#d9e4f7 1px,transparent 1px) 0 0/15px 15px,#f7faff;border-radius:14px}
.lane{display:grid;gap:9px;align-content:center;text-align:center}
button{font:inherit;cursor:pointer;overflow-wrap:anywhere;background:white;border:none;color:var(--dc-primary-strong);padding:0}
.node{padding:12px;border-radius:10px;display:grid;gap:6px;text-align:left;background:white;border:1px solid #ccdaf2;overflow-wrap:anywhere}
.node:hover{box-shadow:0 5px 15px #1f44811f}.maybe{border-style:dashed}.center{background:var(--dc-primary);color:white}
article{padding:13px 0;border-top:1px solid var(--dc-border)}article button{flex:1;font-family:var(--dc-mono);text-align:left}
@media(max-width:850px){.chart{grid-template-columns:1fr}.lane{gap:7px}}
</style>
