<template>
  <article class="facts">
    <div class="identity">
      <span class="dc-chip">{{ row.topic }}</span>
      <span>{{ row.reportName }} · {{ row.reportCode }}</span>
      <span>表样 {{ row.formVersion }}</span>
      <b class="cell" v-if="showPosition">{{ row.position }}</b>
    </div>
    <h3>{{ row.name }} <small>{{ row.itemCode }} · v{{ row.version }}</small></h3>
    <p v-if="row.approvedAlias">批准别名 · {{row.approvedAlias}}</p>
    <p v-if="row.underReview" role="alert">该期依据正在核定，请先联系口径主管确认。</p>
    <h4>报送口径</h4>
    <p class="definition">{{ row.definition }}</p>
    <dl>
      <div><dt>归属口径</dt><dd>{{ row.geography }}</dd></div>
      <div><dt>单位</dt><dd>{{ row.unit }}</dd></div>
      <div><dt>统计粒度</dt><dd>{{ row.grain }}</dd></div>
      <div><dt>聚合方式</dt><dd>{{ row.aggregation }}</dd></div>
      <div><dt>适用期间</dt>
        <dd>{{ row.validFrom }} 起{{ row.validTo ? '，至 ' + row.validTo + ' 前' : '，未设截止日' }}</dd>
      </div>
      <div><dt>来源字段</dt><dd><code>{{ row.tableName }}.{{ row.columnName }}</code></dd></div>
    </dl>
    <details>
      <summary>标准、过滤条件与关联约束</summary>
      <dl>
        <div><dt>标准编号</dt><dd>{{ row.standardNo || '未绑定' }}</dd></div>
        <div><dt>码表编号</dt><dd>{{ row.codeTableNo || '未绑定' }}</dd></div>
        <div><dt>过滤条件</dt><dd>{{ row.filters || '未说明' }}</dd></div>
        <div><dt>空值处理</dt><dd>{{ row.nullPolicy || '未说明' }}</dd></div>
        <div><dt>关联约束</dt><dd>{{ row.joinContract || '未说明' }}</dd></div>
        <div><dt>勾稽关系</dt><dd>{{ row.reconciliation || '未说明' }}</dd></div>
      </dl>
    </details>
    <section class="source">
      <h4>制度依据</h4>
      <strong>{{ row.sourceTitle }}</strong>
      <p>{{ row.sourceClause }}</p>
      <small v-if="row.publishedAt">发布于 {{ new Date(row.publishedAt).toLocaleString('zh-CN', {hour12:false}) }}</small>
    </section>
  </article>
</template>
<script setup lang="ts">
import type { Report } from '@/api/scopedReports'
withDefaults(defineProps<{ row: Report; showPosition?:boolean }>(),{showPosition:true})
</script>
<style scoped>
h4{margin:16px 0 6px}
.cell{color:var(--dc-primary-strong);background:var(--dc-primary-soft);padding:3px 7px;border-radius:5px;font:600 13px var(--dc-mono)}
summary{cursor:pointer;color:var(--dc-primary-strong);font-size:13px}
p[role=alert]{border-radius:7px;background:#fff6e5;padding:8px 10px;color:#854707}
.facts { overflow-wrap: anywhere; font-size: 14px }
.identity { display: flex; gap: 7px 12px; align-items: center; flex-wrap: wrap; font-size: 13px; color: var(--dc-text-2) }
.facts h3 { margin: 12px 0 4px; font-size: 20px }
.facts small { color: var(--dc-text-2); font-weight: 400; font-size: 13px }
.facts p { white-space: pre-wrap; line-height: 1.75; margin: 6px 0 }
.definition { font-size: 14px }
.facts dl { margin:12px 0; border-block:1px solid var(--dc-border);padding:8px 0 }
.facts dl div { display:grid;grid-template-columns:78px minmax(0,1fr);align-items:baseline;line-height:1.55;padding:5px 0 }
.facts code {font:13px var(--dc-mono);color:#214b82}
.facts dt { color: var(--dc-text-2); font-size: 13px }
.facts dd { margin: 0; white-space: pre-wrap }
.source { padding: 14px 16px; margin: 12px 0; border-radius: 10px; background: var(--dc-surface-soft) }
.source h4 { margin: 0 0 6px; color: var(--dc-primary-strong); font-size: 13px }
.facts h3{display:flex;align-items:baseline;gap:6px 12px;flex-wrap:wrap;font-size:19px;line-height:1.45}
.facts h3 small{font-family:var(--dc-mono)}
.facts h4{font-size:15px;color:var(--dc-text)}
.facts .source{background:#f5f8fc}
.facts .source h4{color:var(--dc-primary-strong);font-size:13px}
.facts .source p{font-size:13px}
.facts dt{align-self:start}
.facts dl div:last-child code{display:inline-block;padding:4px 7px;border-radius:6px;background:var(--dc-primary-soft);line-height:1.5}
</style>
