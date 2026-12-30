<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import type { ScopedColumn,ScopedDatasetDetail } from '@/api/client'
import { ArrowRight, Braces, Calculator, CalendarDays, CheckCheck, Database, GitMerge, NotebookText, ListTree } from 'lucide-vue-next'
import { fieldKind } from '@/utils/fieldUsage'
import { makeCsv } from '@/utils/assetExport'
const props=defineProps<{row:ScopedDatasetDetail;column:ScopedColumn;readOnly?:boolean;validate?:()=>Promise<boolean>}>()
const info=computed(()=>props.column.fieldInfo||{})
const kind=computed(()=>fieldKind(props.column))
const description=computed(()=>props.column.bizDefinition||props.column.description||'待补充')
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
  <div class="facts" :data-kind="kind">
    <section class="definition">
      <h3>{{kind==='measure'?'指标定义':'字段定义'}}</h3>
      <p>{{description}}</p>
    </section>
    <section v-if="kind==='dimension'||column.dimensions?.length" class="dimensions">
      <h3><GitMerge :size="16"/>关联维表</h3>
      <article v-for="d in column.dimensions" :key="d.table+'.'+d.column" class="mapping">
        <code>{{column.columnName}}</code><ArrowRight :size="18"/>
        <div><code>{{d.table}}.{{d.column}}</code><span>{{d.label}}</span></div>
      </article>
      <p v-if="!column.dimensions?.length" class="note">暂无当前可见的已核准 DIM 关联</p>
    </section>
    <section v-if="kind==='measure'||info.formula||info.pseudocode" class="math">
      <h3><Calculator :size="16"/>计算公式</h3>
      <div class="expression">{{info.formula||'待补充'}}</div>
      <div class="additive">可加性 <b>{{info.additive||'待核实'}}</b>{{column.snapshotMeasure?' · 不跨期加总':''}}</div>
      <h4><Braces :size="15"/>计算伪代码</h4>
      <pre>{{info.pseudocode||'待补充'}}</pre>
    </section>
    <p v-if="info.aggregation" class="aggregate">聚合方式　<b>{{labels[info.aggregation]}}</b>
      <span v-if="info.weight"> · 权重 <code>{{fieldName(info.weight) || '待核实'}}</code></span>
      <span v-if="info.groupBy"> · 按 {{fieldName(info.groupBy) || '待核实'}} 分组</span>
    </p>
    <section v-if="column.partitionOrder||column.isBusinessDate" class="dates">
      <h3><CalendarDays :size="16"/>日期与分区</h3>
      <div v-if="column.isBusinessDate"><span>统计日期</span><b>{{column.dateFormat||'格式待补充'}}</b>数据所属业务日</div>
      <template v-if="column.partitionOrder">
        <div><span>分区 {{column.partitionOrder}}</span><b>{{period?column.dateFormat:column.dateFormat==='manual'?'非日期分区':'格式待确认'}}</b>
          {{row.queryProfile?.requiredPartition?'必填':'选填'}}
          <template v-if="period && row.queryProfile?.partitionDayOffset"> · 统计日偏移 {{row.queryProfile.partitionDayOffset}} 天</template>
        </div>
        <div><span>已登记分区</span><b>{{partitions.length?partitions.length+(period?' 期':' 个'):'暂无分区清单，数量未知'}}</b>
          <template v-if="row.queryProfile?.inventory?.asOf">截至 {{row.queryProfile.inventory.asOf}}</template>
        </div>
      </template>
    </section>
    <section v-if="kind==='business'" class="business">
      <h3><NotebookText :size="16"/>业务说明</h3>
      <p>{{column.businessRole||info.notes||'待补充'}}</p>
      <p v-if="column.businessRole&&info.notes">{{info.notes}}</p>
    </section>
    <slot/>
    <div v-if="codes.length&&partitions.length" class="bar">
      <el-button :aria-pressed="!showPartitions" @click="showPartitions=false">查看码值</el-button>
      <el-button :aria-pressed="showPartitions" @click="showPartitions=true">查看分区</el-button>
    </div>
    <h3 v-if="!showPartitions && (column.codeTableNo||codes.length||kind==='code')"><ListTree :size="16"/>码值 · {{column.codeTableNo||'未绑定码表'}}</h3>
    <p v-if="column.codeTableNo && !codes.length">暂无当前可见的码值</p>
    <h3 v-if="partitions.length&&!browsingCodes">分区清单</h3>
    <section v-if="values.length" class="preview-values" :class="{partitions:!browsingCodes}">
      <div class="bar">
        <input v-model="term" type="search" :aria-label="browsingCodes?'搜索码值或名称':'搜索分区'" :placeholder="browsingCodes?'搜索码值或名称':'搜索分区'">
        <span>{{matches.length}} / {{values.length}}</span>
        <el-button v-if="browsingCodes&&!readOnly" link type="primary" :disabled="exporting||!matches.length" @click="download">导出匹配码值</el-button>
      </div>
      <p v-if="!matches.length" class="note">未找到匹配项，请修改关键词。</p>
      <ul v-else :key="page+'-'+term+'-'+showPartitions"><li v-for="v in matches.slice((page-1)*size,page*size)" :key="v.value"><code>{{v.value}}</code>{{v.name}}</li></ul>
      <el-pagination v-if="matches.length>size" v-model:current-page="page" :page-size="size" :total="matches.length" :pager-count="5" size="small" layout="prev, pager, next"/>
    </section>
    <p v-if="kind!=='business' && (column.businessRole||info.notes)" class="note">业务说明　{{[column.businessRole,info.notes].filter(Boolean).join(' · ')}}</p>
    <div class="rules">
      <section><h3><Database :size="15"/>采集规则</h3><p>{{info.collection||'待补充'}}</p></section>
      <section><h3><CheckCheck :size="16"/>校验规则</h3><p>{{info.validation||'待补充'}}</p></section>
    </div>
    <p v-if="info.status">字段状态　{{info.status}}</p>
  </div>
</template>
<style scoped>
.facts{font-size:14px;line-height:1.65;overflow-wrap:anywhere;color:#344d6a}
.facts h3,h4{display:flex;gap:7px;align-items:center;margin:18px 0 8px;font-size:14px;color:#1e395b}
.facts p{margin:6px 0;white-space:pre-line}
.rules{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:16px;margin:19px 0;padding:15px;border-radius:10px;background:#f6f8fb}
.rules h3{font-size:13px;margin:0}
.rules p{font-size:13px;margin-bottom:0}
.rules svg,.facts h3 svg{color:#5281bc}
.note,.business,.mapping,.expression,.dates>div{padding:10px 14px;border-radius:8px}
.note{background:#f5f8fc;color:#526b87;font-size:13px}
.mapping{display:flex;align-items:center;gap:16px;flex-wrap:wrap;background:linear-gradient(105deg,#f5f9ff,#ebf2fe);margin-bottom:6px}
.mapping code{text-transform:lowercase;color:#325f9f}
.mapping span{display:block;color:#506f92;font-size:12px}
.expression{background:#edf8f5;color:#116859;font-size:15px;font-weight:600}
.additive,.aggregate{font-size:13px;color:#536980;margin:10px 0}
.additive b{margin-left:8px;color:#116858}
h4{font-size:13px}
pre{font:13px/1.75 var(--dc-mono);color:#244461;white-space:pre-wrap;overflow-wrap:anywhere;padding:12px 14px;background:#f4f7fb;border-left:3px solid #96b4dd;margin:6px 0 12px}
.dates>div{display:flex;flex-wrap:wrap;align-items:baseline;gap:12px;background:#f1f4fa;margin:5px 0;color:#536783;font-size:13px}
.dates span{min-width:75px}.dates b{color:#243e65;font-size:15px}
.business{margin-top:16px;background:linear-gradient(110deg,#fffaec,#fffdf9);border-left:3px solid #edca81}
.business h3,.business h3 svg{color:#785721;margin-top:0}
.bar,li{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.bar{font-size:13px;margin:10px 0}
input{min-width:120px;flex:1;border:1px solid var(--dc-border-strong);border-radius:7px;padding:7px 10px}
ul{max-height:260px;overflow:auto;margin:8px 0;padding:0;list-style:none;border:1px solid #e5eaf2;border-radius:8px}
li{display:grid;grid-template-columns:minmax(70px,28%) 1fr;gap:12px;padding:8px 12px}
li:nth-child(odd){background:#f7f9fc}
li code{font:bold 13px/1.6 var(--dc-mono);color:#674799}
.partitions ul{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,104px),1fr));gap:7px;border:0}
.partitions li{display:block;text-align:center;background:#f1f5fb;border-radius:6px}
.partitions code{color:#365788}
</style>
