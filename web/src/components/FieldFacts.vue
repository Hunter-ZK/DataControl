<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import type { ScopedColumn,ScopedDatasetDetail } from '@/api/client'
import { fieldKind } from '@/utils/fieldUsage'
import { makeCsv } from '@/utils/assetExport'
const props=defineProps<{row:ScopedDatasetDetail;column:ScopedColumn;readOnly?:boolean;validate?:()=>Promise<boolean>}>()
const info=computed(()=>props.column.fieldInfo||{})
const kind=computed(()=>fieldKind(props.column))
const term=ref(''),page=ref(1),size=15
const codes=computed(()=>props.column.codeValues||[])
const partitions=computed(()=>info.value.partitionValues||[])
const period=computed(()=>props.column.dateFormat&&props.column.dateFormat!=='manual')
const showPartitions=ref(false)
const browsingCodes=computed(()=>codes.value.length>0&&!showPartitions.value)
const values=computed(()=>browsingCodes.value?codes.value:partitions.value.map(value=>({value,name:''})))
watch(showPartitions,()=>{page.value=1;term.value=''})
const matches=computed(()=>{
  const q=term.value.toLowerCase().trim()
  return q?values.value.filter(x=>(x.value+' '+x.name).toLowerCase().includes(q)):values.value
})
watch(term,()=>{page.value=1})
const exporting=ref(false)
async function download(){
  if(exporting.value||props.readOnly||!browsingCodes.value)return
  const rows=matches.value
  exporting.value=true
  try{
    if(!await props.validate?.()||props.readOnly||rows!==matches.value||!live)return
    const csv=makeCsv([['码表编号','码值','名称'],...rows.map(x=>[props.column.codeTableNo,x.value,x.name])])
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
    a.download='datacontrol_codes.csv'
    try{a.click()}finally{setTimeout(()=>URL.revokeObjectURL(a.href),0)}
  }finally{exporting.value=false}
}
let live=true
onBeforeUnmount(()=>{live=false})
const fieldName=(id?:string|null)=>props.row.columns.find(c=>c.assetId===id)?.columnName
const labels={weighted:'加权平均（仅正权重）',sum:'求和',count:'非空计数',distinct:'去重计数'}
</script>
<template>
  <div class="facts">
    <dl>
      <dt>{{kind==='measure'?'指标定义':'字段定义'}}</dt><dd>{{column.bizDefinition||column.description||'待补充'}}</dd>
      <dt>存储类型</dt><dd>{{column.dataType}} {{column.unit}}</dd>
      <dt>采集规则</dt><dd>{{info.collection||'待补充'}}</dd>
      <dt>校验规则</dt><dd>{{info.validation||'待补充'}}</dd>
      <template v-if="info.status"><dt>字段状态</dt><dd>{{info.status}}</dd></template>
      <template v-if="column.businessRole||info.notes||kind==='business'">
        <dt>业务说明</dt><dd>{{[column.businessRole,info.notes].filter(Boolean).join(' · ')||'待补充'}}</dd>
      </template>
      <template v-if="kind==='dimension'||column.dimensions?.length">
        <dt>关联维表</dt><dd><div v-for="d in column.dimensions" :key="d.table+'.'+d.column"><code>{{d.table}}.{{d.column}}</code> {{d.label}}</div>
          <span v-if="!column.dimensions?.length">暂无当前可见的已核准 DIM 关联</span></dd>
      </template>
      <template v-if="kind==='measure'||info.formula||info.pseudocode">
        <dt>计算公式</dt><dd>{{info.formula||'待补充'}}</dd>
        <dt>计算伪代码</dt><dd><code>{{info.pseudocode||'待补充'}}</code></dd>
        <dt>可加性</dt><dd>{{info.additive||'待核实'}}{{column.snapshotMeasure?' · 不跨期加总':''}}</dd>
      </template>
      <template v-if="info.aggregation"><dt>聚合方式</dt><dd>{{labels[info.aggregation]}}
        <span v-if="info.weight"> · 权重 {{fieldName(info.weight)}}</span>
        <span v-if="info.groupBy"> · 按 {{fieldName(info.groupBy)}} 分组</span></dd></template>
      <template v-if="column.isBusinessDate"><dt>统计日期</dt><dd>数据所属业务日 · {{column.dateFormat||'格式待补充'}}</dd></template>
      <template v-if="column.partitionOrder">
        <dt>分区 {{column.partitionOrder}}</dt><dd>{{period?column.dateFormat:column.dateFormat==='manual'?'非日期分区':'格式待确认'}} · {{row.queryProfile?.requiredPartition?'必填':'选填'}}
          <span v-if="period && row.queryProfile?.partitionDayOffset"> · 统计日偏移 {{row.queryProfile.partitionDayOffset}} 天</span></dd>
        <dt>已登记分区</dt><dd>{{partitions.length?partitions.length+(period?' 期':' 个'):'暂无分区清单，数量未知'}}
          <span v-if="row.queryProfile?.inventory?.asOf"> · 截至 {{row.queryProfile.inventory.asOf}}</span></dd>
      </template>
    </dl>
    <slot/>
    <div v-if="codes.length&&partitions.length" class="bar">
      <el-button :aria-pressed="!showPartitions" @click="showPartitions=false">查看码值</el-button>
      <el-button :aria-pressed="showPartitions" @click="showPartitions=true">查看分区</el-button>
    </div>
    <h3 v-if="!showPartitions && (column.codeTableNo||kind==='code')">码值 · {{column.codeTableNo||'未绑定码表'}}</h3>
    <p v-if="column.codeTableNo && !codes.length">暂无当前可见的码值</p>
    <h3 v-if="partitions.length&&!browsingCodes">分区清单</h3>
    <section v-if="values.length" class="preview-values">
      <div class="bar">
        <input v-model="term" type="search" :aria-label="browsingCodes?'搜索码值或名称':'搜索分区'" :placeholder="browsingCodes?'搜索码值或名称':'搜索分区'">
        <span>{{matches.length}} / {{values.length}}</span>
        <el-button v-if="browsingCodes&&!readOnly" link type="primary" :disabled="exporting||!matches.length" @click="download">导出匹配码值</el-button>
      </div>
      <ul><li v-for="v in matches.slice((page-1)*size,page*size)" :key="v.value"><code>{{v.value}}</code>{{v.name}}</li></ul>
      <el-pagination v-if="matches.length>size" v-model:current-page="page" :page-size="size" :total="matches.length" :pager-count="5" small layout="prev, pager, next"/>
    </section>
  </div>
</template>
<style scoped>
.facts{font-size:14px;line-height:1.65;overflow-wrap:anywhere}
dl{display:grid;grid-template-columns:85px minmax(0,1fr);gap:12px;padding-block:15px;border-block:1px solid var(--dc-border)}
dt{color:var(--dc-text-2)}dd{margin:0}
.bar,li{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
input{min-width:120px;flex:1;border:1px solid var(--dc-border);border-radius:6px;padding:8px}
ul{max-height:280px;overflow:auto;margin:8px 0;padding:0}
li{padding:7px 10px}li:nth-child(odd){background:#f3f7fc}li code{min-width:90px}
</style>
