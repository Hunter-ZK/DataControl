<script setup lang="ts">
import type {ScopedDataset} from '@/api/client'
import { Columns3, Clock3, RefreshCw } from 'lucide-vue-next'
defineProps<{row:Pick<ScopedDataset,'tableName'|'bizName'|'layerCode'|'previewFields'|'fieldCount'> & {description?:string|null;updateFreq?:string|null;dataUpdatedAt?:string|null};catalog?:string}>()
</script>
<template>
  <section class="table-summary" aria-label="数据集摘要">
    <header>
      <div><span v-if="row.layerCode" :data-layer="row.layerCode">{{row.layerCode}}</span><strong>{{row.tableName}}</strong></div>
      <div v-if="row.bizName || catalog">{{row.bizName}}<small v-if="catalog">{{catalog}}</small></div>
    </header>
    <p>{{row.description?.replace(/^(【合成元数据】.*?) 粒度为.*。$/,'$1')||'数据集定义待补充'}}</p>
    <div class="preview-meta"><Columns3 :size="15"/>字段预览
      <span v-if="row.fieldCount!=null">共 {{row.fieldCount}} 个字段</span>
    </div>
    <ul v-if="row.previewFields?.length">
      <li v-for="field in row.previewFields" :key="field.columnName">
        <code>{{field.columnName}}</code><span>{{field.cnName||'—'}}</span><code>{{field.dataType||'—'}}</code>
      </li>
    </ul>
    <p v-else>{{row.fieldCount===0?'暂无字段':'暂无可预览的字段'}}</p>
    <footer>
      <span><RefreshCw :size="13"/>{{row.updateFreq||'频率待补充'}}</span>
      <span><Clock3 :size="14"/>最近更新 {{row.dataUpdatedAt?.replace('T',' ').slice(0,16)||'—'}}</span>
    </footer>
  </section>
</template>
<style scoped>
.table-summary{max-height:min(74vh,540px);overflow:auto;font:13px/1.6 var(--el-font-family);color:#445873;overflow-wrap:anywhere;border-radius:12px}
header{background:linear-gradient(108deg,#eef4ff,#f7faff);padding:16px 20px 13px;border-bottom:1px solid #e3ecfb}
header>div,.preview-meta,footer,footer span{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header>div+div{margin-top:5px;font-size:14px}header strong{font:650 16px/1.45 var(--dc-mono);color:var(--dc-text);flex:1;min-width:0}
small{font-size:12px;padding-left:9px;border-left:1px solid #c4d3e7;color:#536b88}
p{margin:13px 20px;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.preview-meta{font-weight:650;color:var(--dc-text);margin:15px 20px 7px}
.preview-meta svg{color:var(--dc-primary)}
.preview-meta span{margin-left:auto;font-weight:400;color:var(--dc-text-2);font-size:12px}
ul{list-style:none;padding:0;margin:0 19px 16px;border:1px solid #e5ebf4;border-radius:8px;overflow:hidden}
li{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) minmax(0,1fr);align-items:center;gap:8px;padding:6px 10px}
li+li{border-top:1px solid #edf1f6}
li:nth-child(odd){background:#f8fafd}
code{font:600 12px/1.65 var(--dc-mono);color:#285498}
code:last-child{justify-self:end;color:#536581;background:#edf1f7;font-size:11px;font-weight:500;border-radius:4px;padding:1px 5px}
footer{justify-content:space-between;padding:10px 19px;background:#f8fafd;border-top:1px solid #e5edf5;font-size:12px;color:#536987}
</style>
