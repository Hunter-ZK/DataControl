<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, Clock3, Layers, Sparkles } from 'lucide-vue-next'
import type { ScopedDataset } from '@/api/client'
import { displayKind, kindLabels } from '@/utils/fieldUsage'

const props=defineProps<{
  row:Pick<ScopedDataset,'tableName'|'bizName'|'layerCode'|'previewFields'|'fieldCount'> & {description?:string|null;updateFreq?:string|null;dataUpdatedAt?:string|null}
  fields?:ScopedDataset['previewFields']
  catalog?:string
}>()
defineEmits<{open:[];field:[id:string]}>()
const items=computed(()=>props.fields??props.row.previewFields??[])
const different=computed(()=>items.value.some(item=>item.reason==='diff'))
</script>
<template>
  <section class="table-summary" aria-label="数据集摘要">
    <header>
      <div>
        <div class="identity"><span v-if="row.layerCode" :data-layer="row.layerCode">{{row.layerCode}}</span><strong>{{row.tableName}}</strong></div>
        <div class="subtitle">{{row.bizName}}<span v-if="catalog"> · {{catalog}}</span></div>
      </div>
      <button type="button" @click="$emit('open')">进入详情<ArrowUpRight :size="14"/></button>
    </header>
    <div class="definition"><p>{{row.description?.replace(/^(【合成元数据】.*?) 粒度为.*。$/,'$1')||'数据集定义待补充'}}</p></div>
    <div class="preview-meta"><Layers :size="14"/>代表字段
      <small v-if="different"><Sparkles :size="11"/>同层区别字段优先</small>
      <span v-if="row.fieldCount!=null">共 {{row.fieldCount}} 个字段</span>
    </div>
    <ul v-if="items.length">
      <li v-for="field in items" :key="field.assetId||field.columnName">
        <button type="button" :disabled="!field.assetId" @click="field.assetId && $emit('field',field.assetId)">
          <i :data-kind="displayKind(field.fieldKind)" :title="kindLabels[displayKind(field.fieldKind)]"/>
          <code :title="field.columnName">{{field.columnName}}</code><span :title="field.cnName||''">{{field.cnName||'—'}}</span>
          <small v-if="field.reason==='matched'" class="match">命中</small>
          <small v-else-if="field.reason==='diff'">区别项</small>
          <code>{{field.dataType||'—'}}</code>
        </button>
      </li>
    </ul>
    <p v-else class="empty">{{row.fieldCount===0?'暂无字段':'暂无可预览的字段'}}</p>
    <footer><Clock3 :size="12"/>数据更新 {{row.dataUpdatedAt?.slice(0,10)||'—'}}<span>{{row.updateFreq||'频率待补充'}}</span>
      <span v-if="items.some(f=>f.assetId)">点击字段查看详情</span>
    </footer>
  </section>
</template>
<style scoped>
.table-summary{max-height:min(76vh,510px);overflow:auto;font:12.5px/1.55 var(--el-font-family);color:#475569;overflow-wrap:anywhere;border-radius:12px;background:white}
header,.identity,.preview-meta,button,footer,small{display:flex;align-items:center;gap:7px}
header{justify-content:space-between;align-items:flex-start;padding:14px 16px 12px}
header strong{font:600 14px/1.4 var(--dc-mono);color:#0f172a;min-width:0}
.subtitle{margin-top:4px;color:#334155;font-size:12px}.subtitle span{color:#64748b}
button{font:inherit;border:0;background:none;cursor:pointer}
header button{font-size:12px;flex:none;color:#2563eb;padding:4px 7px;gap:4px;border-radius:6px}
button:enabled:hover{background:#eff6ff}button:disabled{cursor:default}
.definition,footer{background:#f8fafc;border-top:1px solid #f1f5f9}
.definition{padding:10px 16px;border-bottom:1px solid #f1f5f9}
p{margin:0;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.preview-meta{font-size:11.5px;font-weight:600;margin:12px 16px 8px;color:#334155;flex-wrap:wrap}
.preview-meta span,footer span:last-child:not(:first-of-type){margin-left:auto;color:#64748b;font-weight:400}
ul,.empty{padding:0;margin:0 16px 12px;list-style:none;border:1px solid #e2e8f0;border-radius:8px;overflow:hidden}
li+li{border-top:1px solid #f1f5f9}
li button{width:100%;text-align:left;padding:6px 10px;gap:8px;color:#64748b;font-size:12px}
li i{flex:none;width:6px;height:6px;border-radius:50%;background:var(--dot,#94a3b8)}
li span,li code{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
li code{font:500 12px/1.55 var(--dc-mono);color:#0f172a}
li code:last-child{margin-left:auto;color:#64748b;font:11px/1.5 var(--dc-mono);max-width:35%;flex-shrink:0}
small{font-size:10.5px;gap:3px;flex:none;background:#eef2ff;border:1px solid #c7d2fe;color:#4338ca;padding:0 4px;border-radius:4px}
.match{background:#fffbeb;border-color:#fde68a;color:#92400e}
footer{gap:6px;padding:8px 16px;flex-wrap:wrap;font-size:11.5px;color:#64748b}
footer span:first-of-type{border-left:1px solid #cbd5e1;margin-left:5px;padding-left:11px}
</style>
