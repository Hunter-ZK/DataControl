<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, CalendarRange, ClipboardCheck, Database } from 'lucide-vue-next'
import type { ScopedColumn, ScopedDatasetDetail } from '@/api/client'

const props=defineProps<{row:ScopedDatasetDetail;columns:ScopedColumn[];interactive:boolean}>()
defineEmits<{inspect:[column:ScopedColumn]}>()
const inv=computed(()=>props.row.queryProfile?.inventory||{})
const grain=computed(()=>(props.row.grain||'').split(/\s*[×*]\s*|\s+[xX]\s+/).map(s=>s.trim()).filter(Boolean))
const dates=computed(()=>props.columns.filter(c=>c.isBusinessDate))
const parts=computed(()=>props.columns.filter(c=>c.partitionOrder).sort((a,b)=>a.partitionOrder!-b.partitionOrder!))
const timing=computed(()=>[inv.value.updateMode,props.row.updateFreq].filter(Boolean).join(' · '))
const slots=computed(()=>[
  {name:'统计日期字段',items:dates.value,empty:'未登记'},
  {name:'分区字段',items:parts.value,empty:props.row.queryProfile?.partitionState==='none'?'无分区':'未登记'},
])
</script>
<template>
  <div class="inventory-groups">
    <section>
      <h3><Database :size="14"/>来源与结构</h3>
      <div class="source">
        <span>数据粒度</span>
        <div v-if="grain.length>1" class="grain">
          <template v-for="(token,i) in grain" :key="i"><i v-if="i">×</i><b>{{token}}</b></template>
        </div>
        <p v-else>{{grain[0]||'—'}}</p>
        <dl>
          <div class="wide"><dt>数据来源</dt><dd>{{row.dataSourceDesc||'—'}}</dd></div>
          <div><dt>对象类型</dt><dd class="mono">{{inv.objectType||'—'}}</dd></div>
          <div><dt>是否公共表</dt><dd>{{(inv.shared??row.isCommon)==null?'待确认':(inv.shared??row.isCommon)?'是':'否'}}</dd></div>
          <div v-if="row.workspaceCode"><dt>工作空间</dt><dd class="mono">{{row.workspaceCode}}</dd></div>
          <div><dt>字段数量</dt><dd>{{columns.length}}</dd></div>
        </dl>
      </div>
    </section>
    <section class="period">
      <h3><CalendarRange :size="14"/>更新与分区<small v-if="timing">{{timing}}</small></h3>
      <dl>
        <div v-for="(group,i) in slots" :key="group.name">
          <dt>{{group.name}}<small v-if="i && row.queryProfile?.requiredPartition">必填</small></dt>
          <dd v-for="c in group.items" :key="c.assetId">
            <button v-if="interactive" @click="$emit('inspect',c)">{{c.columnName}}<ArrowUpRight :size="14"/></button>
            <code v-else>{{c.columnName}}</code>
            <span class="mono">{{i?'第 '+c.partitionOrder+' 分区 · ':'格式 '}}{{c.dateFormat==='manual'?'非日期分区':c.dateFormat||c.dataType||'待确认'}}</span>
          </dd>
          <dd v-if="!group.items.length">{{group.empty}}</dd>
        </div>
      </dl>
      <footer>数据最新更新<time>{{row.dataUpdatedAt?.replace('T',' ').slice(0,19)||'—'}}</time></footer>
    </section>
    <section class="audit">
      <h3><ClipboardCheck :size="14"/>盘点与责任信息</h3>
      <dl>
        <div><dt>盘点批次</dt><dd>{{inv.batch||'—'}}</dd></div>
        <div><dt>盘点基准日</dt><dd class="mono">{{inv.asOf||'—'}}</dd></div>
        <div><dt>业务责任岗</dt><dd>{{row.bizOwner||'—'}}</dd></div>
        <div><dt>技术维护岗</dt><dd>{{row.techOwner||'—'}}</dd></div>
      </dl>
    </section>
  </div>
</template>
<style scoped>
.inventory-groups{display:grid;grid-template-columns:minmax(0,1fr);gap:16px;color:#0f172a;line-height:1.5;container-type:inline-size}
section{border-radius:12px;border:1px solid #e2e8f0;background:#f8fafc99;overflow:hidden}
h3,footer,dt,.grain,button{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
h3{font-size:12.5px;font-weight:600;margin:0;color:#1e293b;padding:10px 16px;background:#ffffffd9;border-bottom:1px solid #e2e8f0}
svg{color:#64748b;flex:none}
.source{padding:16px}
dt,.source>span{color:#64748b;font-size:11.5px}
.grain{margin-top:6px}
.grain i{color:#94a3b8;font-style:normal}
.grain b{padding:2px 8px;font-weight:500;font-size:12px;background:white;border:1px solid #e2e8f0;border-radius:6px;box-shadow:0 1px 2px #0f172a08}
dl{margin:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.source dl{margin-top:14px;border-top:1px solid #e2e8f0;padding-top:12px}
.wide{grid-column:1/-1}
dd,p{margin:2px 0 0;font-weight:500;font-size:12.5px}
.mono,time,button{font-family:var(--dc-mono);font-variant-numeric:tabular-nums}
.period{background:#f5f9ffbf;border-color:#bfdbfe}
.period svg{color:#2563eb}
.period h3{border-color:#dbeafe}
small{margin-left:auto;background:#eff6ff;color:#1d4ed8;padding:2px 7px;font-weight:500;border-radius:4px;font-size:11px}
.period dl{padding:16px 16px 12px;gap:10px}
.period dl>div{background:white;border:1px solid #dbeafe;border-radius:8px;padding:10px 12px}
.period dd{margin-top:5px}
button{font-size:12.5px;background:none;color:#1d4ed8;cursor:pointer;font-weight:600;border:0;padding:0;gap:3px;text-align:left;overflow-wrap:anywhere;max-width:100%}
button:hover{text-decoration:underline}
.period span{display:block;font-size:11px;margin-top:2px;color:#64748b}
footer{justify-content:space-between;font-size:12px;color:#64748b;border-top:1px solid #dbeafe;padding:8px 0 16px;margin:0 16px}
time{color:#334155}
.audit dl{gap:1px;background:#e2e8f0}
.audit dl>div{background:white;padding:10px 14px}
@container(max-width:330px){.period dl{grid-template-columns:minmax(0,1fr)}}
</style>
