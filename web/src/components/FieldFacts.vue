<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { ArrowRight, Calculator, CalendarRange, ChevronLeft, ChevronRight, Download, Info, Link2, RotateCcw, Search, Tag, X } from 'lucide-vue-next'
import type { ScopedColumn,ScopedDatasetDetail } from '@/api/client'
import { fieldKind } from '@/utils/fieldUsage'
import { makeCsv } from '@/utils/assetExport'

const props=defineProps<{row:ScopedDatasetDetail;column:ScopedColumn;readOnly?:boolean;validate?:()=>Promise<boolean>}>()
defineEmits<{jump:[id:string]}>()
const info=computed(()=>props.column.fieldInfo||{})
const kind=computed(()=>fieldKind(props.column))
const description=computed(()=>props.column.bizDefinition||props.column.description)
const term=ref(''),partQuery=ref(''),page=ref(1),size=15
const codes=computed(()=>props.column.codeValues||[])
const partitions=computed(()=>info.value.partitionValues||[])
const filteredPartitions=computed(()=>partitions.value.filter(value=>value.toLowerCase().includes(partQuery.value.trim().toLowerCase())))
const matches=computed(()=>{
  const q=term.value.toLowerCase().trim()
  return q?codes.value.filter(x=>[x.value,x.name,x.description].some(v=>v?.toLowerCase().includes(q))):codes.value
})
const pages=computed(()=>Math.max(1,Math.ceil(matches.value.length/size)))
watch(term,()=>{page.value=1})
watch(pages,n=>{page.value=Math.min(page.value,n)})
const exporting=ref(false)
async function download(){
  if(exporting.value||props.readOnly||!matches.value.length)return
  const rows=matches.value
  exporting.value=true
  try{
    if(!await props.validate?.()||props.readOnly||rows!==matches.value||!live)return
    const csv=makeCsv([['码表编号','码值','码值名称','说明'],...rows.map(x=>[props.column.codeTableNo,x.value,x.name,x.description||''])])
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
    a.download='datacontrol_codes.csv'
    try{a.click()}finally{setTimeout(()=>URL.revokeObjectURL(a.href),0)}
  }finally{exporting.value=false}
}
let live=true
onBeforeUnmount(()=>{live=false})
const weight=computed(()=>props.row.columns.find(c=>c.assetId===info.value.weight))
const group=computed(()=>props.row.columns.find(c=>c.assetId===info.value.groupBy))
const labels={weighted:'加权平均 (Weighted Avg)',sum:'求和 (SUM)',count:'计数 (COUNT)',distinct:'去重计数 (COUNT DISTINCT)'}
const links=computed(()=>(props.row.fieldLinks||[]).filter(e=>e.source.id===props.column.assetId||e.target.id===props.column.assetId).map(e=>{
  const upstream=e.target.id===props.column.assetId
  const peer=upstream?e.source:e.target
  return {upstream,peer,name:peer.table.toLowerCase()+'.'+peer.column,
    label:e.evidence!=='CONFIRMED'?'待核验':e.relationType==='DERIVED'?'派生':e.relationType==='DIRECT'?'直取':'已确认'}
}))
</script>
<template>
  <div class="field-body flex-1 overflow-y-auto dc-scroll px-5 py-4 space-y-5">
    <section class="space-y-3">
      <div>
        <h3 class="text-[11.5px] font-semibold tracking-wide text-slate-500">业务定义</h3>
        <p class="mt-1 text-[13.5px] leading-relaxed text-slate-900"><template v-if="description">{{description}}</template><span v-else class="italic text-slate-400">未登记业务定义</span></p>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-100">
        <div><h4 class="text-[11.5px] font-semibold text-slate-500">采集规则</h4>
          <p class="mt-1 text-[12.5px] leading-relaxed text-slate-700"><template v-if="info.collection">{{info.collection}}</template><span v-else class="italic text-slate-400">未登记</span></p>
        </div>
        <div><h4 class="text-[11.5px] font-semibold text-slate-500">校验规则</h4>
          <p class="mt-1 text-[12.5px] leading-relaxed text-slate-700"><template v-if="info.validation">{{info.validation}}</template><span v-else class="italic text-slate-400">未登记</span></p>
        </div>
      </div>
    </section>
    <section v-if="kind==='dimension'||column.dimensions?.length" class="rounded-xl border border-blue-200/80 bg-blue-50/40 p-4 space-y-2.5">
      <div class="flex items-center gap-2 text-[13px] font-semibold text-blue-900"><Link2 class="h-4 w-4 text-blue-600"/><span>关联维表与时点条件</span></div>
      <div v-if="column.dimensions?.length" class="space-y-2">
        <div v-for="dim in column.dimensions" :key="dim.table+'.'+dim.column" class="rounded-lg border border-blue-100 bg-white p-3 space-y-1.5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex flex-wrap items-center gap-1.5 font-mono text-[13px]">
              <span class="font-semibold text-slate-800">{{column.columnName}}</span><ArrowRight class="h-3.5 w-3.5 text-blue-500"/>
              <span class="font-semibold text-blue-700">{{dim.table.toLowerCase()}}.{{dim.column}}</span>
            </div>
            <button v-if="dim.datasetId&&!readOnly" class="text-[12px] font-medium text-blue-600 hover:text-blue-800 hover:underline" @click="$emit('jump',dim.datasetId)">查看维表</button>
          </div>
          <p v-if="dim.label" class="text-[12.5px] text-slate-600 leading-relaxed">{{dim.label}}</p>
        </div>
      </div>
      <p v-else class="text-[12.5px] text-slate-500 italic">暂无当前可见的已核准维表关联。维度可用于分组、筛选，不可直接求和。</p>
    </section>
    <section v-if="kind==='measure'||info.formula||info.pseudocode||info.additive||['weighted','sum','count'].includes(info.aggregation||'')" class="rounded-xl border border-emerald-200/80 bg-emerald-50/35 p-4 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2 text-[13px] font-semibold text-emerald-950"><Calculator class="h-4 w-4 text-emerald-600"/><span>计算与聚合口径</span></div>
        <span v-if="info.additive" class="inline-flex items-center rounded px-2 py-0.5 text-[11.5px] font-semibold border"
          :class="info.additive==='不可加'?'border-rose-200 bg-rose-50 text-rose-700':info.additive==='半可加'?'border-amber-200 bg-amber-50 text-amber-800':'border-emerald-200 bg-emerald-50 text-emerald-800'">
          可加性：{{info.additive}}{{info.additive!=='可加'?' · 不跨期加总':''}}
        </span>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-[12.5px]">
        <div class="rounded-lg border border-emerald-100 bg-white px-3 py-2"><div class="text-[11px] text-slate-400">登记聚合方式</div>
          <div class="mt-0.5 font-semibold text-slate-900">{{info.aggregation?labels[info.aggregation]:'未登记'}}</div>
        </div>
        <div class="rounded-lg border border-emerald-100 bg-white px-3 py-2"><div class="text-[11px] text-slate-400">计量单位</div>
          <div class="mt-0.5 font-semibold text-slate-900">{{column.unit||'未登记'}}</div>
        </div>
        <div v-if="info.weight" class="rounded-lg border border-emerald-200 bg-white px-3 py-2 sm:col-span-2">
          <div class="text-[11px] text-emerald-700 font-medium">加权权重字段</div>
          <div class="mt-0.5 flex flex-wrap items-center gap-2"><span class="font-mono font-semibold text-slate-900">{{weight?.columnName||'待核实'}}</span>
            <span class="text-slate-600">{{weight?.cnName}}</span><span v-if="weight?.unit" class="text-[11.5px] text-slate-400">({{weight.unit}})</span>
          </div>
        </div>
        <div v-if="info.groupBy" class="rounded-lg border border-amber-200/80 bg-amber-50/45 px-3 py-2 sm:col-span-2">
          <div class="text-[11px] text-amber-800 font-medium">必要分组范围</div>
          <div class="mt-0.5 flex flex-wrap items-center gap-2"><span class="font-mono font-semibold text-slate-900">{{group?.columnName||'待核实'}}</span>
            <span class="text-slate-600">{{group?.cnName}}</span>
            <span class="text-[11.5px] text-amber-700">汇总时必须包含该分组，避免跨币种/口径混加</span>
          </div>
        </div>
      </div>
      <div v-if="info.formula"><div class="text-[11.5px] font-semibold text-slate-500">计算公式</div><div class="mt-1 rounded-lg border border-slate-200/80 bg-white px-3 py-2 font-mono text-[12.5px] text-slate-900">{{info.formula}}</div></div>
      <div v-if="info.pseudocode"><div class="text-[11.5px] font-semibold text-slate-500">计算伪代码与有效记录条件</div><div class="mt-1 rounded-lg border border-slate-200/80 bg-white px-3 py-2 text-[12.5px] leading-relaxed text-slate-700">{{info.pseudocode}}</div></div>
    </section>
    <section v-if="kind==='business'||info.notes||info.aggregation==='distinct'||column.businessRole" class="rounded-xl border border-amber-200/85 bg-amber-50/45 p-4 space-y-2">
      <div class="flex items-center gap-2 text-[13px] font-semibold text-amber-950"><Info class="h-4 w-4 text-amber-600"/><span>业务说明与适用例外</span></div>
      <p class="text-[13px] leading-relaxed text-slate-800">{{info.notes||column.businessRole||'作为业务属性字段使用，请以字段定义与采集规则为准，勿将其直接当作数据分区或默认统计日。'}}</p>
      <p v-if="info.notes&&column.businessRole&&info.notes!==column.businessRole" class="text-[13px] leading-relaxed text-slate-800">{{column.businessRole}}</p>
      <div v-if="info.aggregation==='distinct'" class="pt-1 text-[12px] text-amber-900 font-medium">聚合口径：按组内去重计数（COUNT DISTINCT），各分组人数不可直接相加。</div>
    </section>
    <section v-if="kind==='technical'||partitions.length" class="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-3">
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 text-[13px] font-semibold text-slate-900"><CalendarRange class="h-4 w-4 text-slate-600"/><span>日期与分区规则</span></div>
        <span v-if="column.partitionOrder" class="rounded bg-slate-200/80 px-2 py-0.5 text-[11px] font-semibold text-slate-700">第 {{column.partitionOrder}} 分区{{row.queryProfile?.requiredPartition?' · 必填':''}}</span>
      </div>
      <div class="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-[12.5px]">
        <div class="rounded-lg border border-slate-200/80 bg-white px-3 py-2"><div class="text-[11px] text-slate-400">日期 / 分区格式</div>
          <div class="mt-0.5 font-mono font-semibold text-slate-900">{{column.dateFormat==='manual'?'非日期分区':column.dateFormat||column.dataType||'未登记'}}</div>
        </div>
        <div class="rounded-lg border border-slate-200/80 bg-white px-3 py-2"><div class="text-[11px] text-slate-400">已登记分区期数</div>
          <div class="mt-0.5 tabular-nums font-semibold text-slate-900">{{partitions.length?partitions.length+' 期':'未登记'}}</div>
        </div>
        <div class="rounded-lg border border-slate-200/80 bg-white px-3 py-2 col-span-2 sm:col-span-1"><div class="text-[11px] text-slate-400">盘点基准日</div>
          <div class="mt-0.5 tabular-nums font-semibold text-slate-900">{{row.queryProfile?.inventory?.asOf||'—'}}</div>
        </div>
      </div>
      <p v-if="column.partitionOrder&&row.queryProfile?.partitionDayOffset" class="text-[12.5px] text-slate-600 leading-relaxed">相对统计日偏移 {{row.queryProfile.partitionDayOffset}} 天</p>
      <div v-if="partitions.length" class="space-y-2">
        <div class="flex items-start gap-1.5 rounded-md border border-slate-200/80 bg-white px-2.5 py-1.5 text-[11.5px] text-slate-600"><Info class="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-600"/>
          <span>下方为元数据<strong>已登记分区清单</strong>（共 {{partitions.length}} 期），仅用于口径与格式核对，<strong>不代表生产实际到数</strong>。</span>
        </div>
        <div class="relative">
          <Search class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"/>
          <input v-model="partQuery" placeholder="检索已登记分区值（如 202611）..." aria-label="检索已登记分区" class="w-full rounded-md border border-slate-200 bg-white py-1.5 pl-8 pr-7 font-mono text-[12px] text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"/>
          <button v-if="partQuery" @click="partQuery=''" aria-label="清空分区搜索" class="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"><X class="h-3.5 w-3.5"/></button>
        </div>
        <div class="partition-values flex flex-wrap gap-1.5 max-h-[140px] overflow-y-auto dc-scroll p-0.5">
          <span v-if="!filteredPartitions.length" class="text-[12px] text-slate-400 py-1">无匹配分区值</span>
          <span v-for="value in filteredPartitions" :key="value" class="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[12px] text-slate-700 tabular-nums">{{value}}</span>
        </div>
      </div>
    </section>
    <section v-if="kind==='code'||column.codeTableNo||codes.length" class="preview-values rounded-xl border border-violet-200/80 bg-violet-50/30 p-4 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2"><Tag class="h-4 w-4 text-violet-600"/><h3 class="text-[13px] font-semibold text-violet-950">码表取值</h3>
          <span v-if="column.codeTableNo" class="rounded bg-violet-100/90 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-violet-800">{{column.codeTableNo}}</span>
        </div>
        <button v-if="codes.length&&!readOnly" @click="download" :disabled="exporting||!matches.length" aria-label="导出匹配码值 CSV" class="inline-flex h-7 items-center gap-1 rounded-md border border-violet-200 bg-white px-2.5 text-[11.5px] font-medium text-violet-800 hover:bg-violet-50 disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-violet-600"><Download class="h-3.5 w-3.5"/>导出 CSV</button>
      </div>
      <p v-if="!codes.length" class="text-[12.5px] text-slate-500 italic">该字段尚未登记或无权查看具体码值清单，请以标准码表为准。</p>
      <template v-else>
        <div class="flex items-center gap-2">
          <div class="relative flex-1">
            <Search class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"/>
            <input v-model="term" placeholder="搜索码值或名称（如 002499、短期）..." aria-label="搜索码值或名称" class="w-full rounded-md border border-slate-200 bg-white py-1.5 pl-8 pr-7 text-[12.5px] text-slate-900 placeholder:text-slate-400 focus:border-violet-500 focus:outline-none focus:ring-2 focus:ring-violet-500/15"/>
            <button v-if="term" @click="term=''" aria-label="清空码值搜索" class="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"><X class="h-3.5 w-3.5"/></button>
          </div>
          <span class="shrink-0 tabular-nums text-[12px] text-slate-500"><strong class="font-semibold text-slate-900">{{matches.length.toLocaleString()}}</strong> / {{codes.length.toLocaleString()}}</span>
        </div>
        <div class="rounded-lg border border-slate-200/90 bg-white overflow-hidden">
          <div v-if="!matches.length" class="py-8 px-4 text-center"><p class="text-[13px] font-medium text-slate-700">未找到匹配 “{{term}}” 的码值</p>
            <button @click="term=''" class="mt-2.5 inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-3 py-1 text-[12px] font-medium text-slate-700 hover:bg-slate-100"><RotateCcw class="h-3.5 w-3.5"/>清空搜索</button>
          </div>
          <table v-else class="w-full border-collapse text-left text-[12.5px]">
            <thead class="bg-slate-50 border-b border-slate-200/80 text-[11px] font-semibold text-slate-500"><tr><th class="w-[120px] py-2 px-3">码值（保真）</th><th class="py-2 px-3">含义 / 名称</th></tr></thead>
            <tbody class="divide-y divide-slate-100">
              <tr v-for="item in matches.slice((page-1)*size,page*size)" :key="item.value" class="hover:bg-slate-50/75">
                <td class="py-1.5 px-3 font-mono font-medium text-slate-900 tabular-nums">{{item.value}}</td><td class="py-1.5 px-3 text-slate-700">{{item.name||'—'}}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="pages>1" class="flex items-center justify-between gap-2 text-[12px] text-slate-600">
          <span class="tabular-nums text-slate-500">第 {{page}} / {{pages}} 页</span>
          <div class="flex items-center gap-1.5">
            <button @click="page--" :disabled="page<=1" class="inline-flex h-7 items-center gap-0.5 rounded border border-slate-200 bg-white px-2 text-[12px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"><ChevronLeft class="h-3.5 w-3.5"/>上一页</button>
            <button @click="page++" :disabled="page>=pages" class="btn-next inline-flex h-7 items-center gap-0.5 rounded border border-slate-200 bg-white px-2 text-[12px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40">下一页<ChevronRight class="h-3.5 w-3.5"/></button>
          </div>
        </div>
      </template>
    </section>
    <section class="direct-edges pt-2 border-t border-slate-200/80 space-y-2.5">
      <div class="flex items-center justify-between"><h3 class="text-[12.5px] font-semibold text-slate-700">直接字段血缘<span class="ml-1.5 tabular-nums font-normal text-slate-400">({{links.length}}{{row.fieldLinksTruncated?'+':''}})</span></h3></div>
      <p v-if="row.fieldLinksTruncated" class="text-[12.5px] text-slate-400">本表仅载入前 200 条直接字段映射，未列出的关联仍可能存在。</p>
      <p v-if="!links.length" class="text-[12.5px] text-slate-400">当前可见范围内没有该字段的直接血缘。</p>
      <div v-else class="space-y-1.5">
        <div v-for="(link,index) in links" :key="index" class="flex items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-slate-50/50 px-3 py-2 text-[12px]">
          <div class="min-w-0 flex items-center gap-2">
            <span class="shrink-0 rounded px-1.5 py-0.5 text-[10.5px] font-semibold" :class="link.upstream?'bg-slate-200/80 text-slate-700':'bg-blue-50 text-blue-700'">{{link.upstream?'上游':'下游'}}</span>
            <button v-if="!readOnly&&link.peer.datasetId" class="font-mono text-blue-700 hover:underline truncate" :title="link.name" @click="$emit('jump',link.peer.datasetId)">{{link.name}}</button>
            <span v-else class="font-mono text-slate-700 truncate" :title="link.name">{{link.name}}</span>
          </div>
          <span class="shrink-0 text-[11px] text-slate-400">{{link.label}}</span>
        </div>
      </div>
    </section>
    <slot/>
  </div>
</template>
