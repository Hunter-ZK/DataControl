<script setup lang="ts">
import type {ScopedDataset} from '@/api/client'
import { Columns3, Clock3 } from 'lucide-vue-next'
defineProps<{row:Pick<ScopedDataset,'tableName'|'bizName'|'layerCode'|'previewFields'|'fieldCount'> & {description?:string|null;updateFreq?:string|null;dataUpdatedAt?:string|null};catalog?:string}>()
</script>
<template>
  <section class="table-summary" aria-label="数据集摘要">
    <header>
      <div><strong>{{row.tableName}}</strong><span :data-layer="row.layerCode">{{row.layerCode}}</span></div>
      <div>{{row.bizName}}<small v-if="catalog">{{catalog}}</small></div>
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
    <footer><Clock3 :size="14"/>{{row.updateFreq||'频率待补充'}}
      <span>最近更新　{{row.dataUpdatedAt?.replace('T',' ').slice(0,16)||'—'}}</span>
    </footer>
  </section>
</template>
<style scoped>
.table-summary{max-height:min(72vh,520px);overflow:auto;font:13px/1.55 var(--el-font-family);color:#324a68;overflow-wrap:anywhere}
header{background:linear-gradient(110deg,#eff5ff,#fafcfe);padding:15px 19px 12px}
header>div,.preview-meta,footer{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header>div+div{margin-top:4px}header strong{font:650 16px/1.45 var(--dc-mono);color:#18375b}
small{font-size:12px;padding-left:9px;border-left:1px solid #c4d3e7;color:#536b88}
p{margin:12px 19px;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.preview-meta{font-weight:650;margin:14px 19px 6px}
.preview-meta span,footer span{margin-left:auto;font-weight:400;color:#596f89}
ul{list-style:none;padding:0;margin:0 18px 13px}
li{display:grid;grid-template-columns:1.25fr 1fr 1fr;gap:8px;padding:6px 8px}
li:nth-child(odd){background:#f5f8fc;border-radius:4px}
code{font:12px/1.65 var(--dc-mono);color:#245696}code:last-child{text-align:right;color:#536987}
footer{padding:10px 18px;border-top:1px solid #e5edf5;font-size:12px;color:#536987}
</style>
