<script setup lang="ts">
import { eventLabels, statusLabels, targetLabel, type CaseDetails } from '@/api/metricCases'
import { behaviors, frequencies } from '@/api/metricLibrary'
defineProps<{row:CaseDetails}>()
</script>
<template>
  <div class="case-evidence">
    <header><span>{{row.departmentName}} · {{statusLabels[row.status]}}</span>
      <span v-if="row.sourceId">依据既有案例重新送审</span>
    </header>
    <h3>{{row.title}}</h3>
    <p class="day">原统计日 {{row.target.period}}<template v-if="row.period!==row.target.period">　当前核对日 {{row.period}}</template></p>
    <section v-if="row.flags.length" class="warn" role="alert">
      <b>原方案不能直接沿用</b>
      <p v-for="(flag,i) in row.flags" :key="i">{{flag}}</p>
    </section>
    <h4>需求范围</h4>
    <b>{{targetLabel(row.target)}}</b>
    <p>{{row.scope}}</p>
    <h4>选用理由与结果位置</h4>
    <p>{{row.rationale}}</p>
    <template v-if="row.metric">
      <p v-if="!row.cell">当前候选为 {{row.metric.name}} · {{row.metric.code}} v{{row.metric.version}}，请重新选择结果位置。</p>
      <div class="source" v-else>
        <b>{{row.metric.name}} · {{row.metric.code}} v{{row.metric.version}}</b>
        <p>{{row.cell.formCode}} · 表样 {{row.cell.formVersion}} · {{row.cell.position}} · {{row.cell.itemCode}}</p>
        <code>{{row.cell.tableName}}.{{row.cell.columnName}}</code>
        <p>来源粒度　{{frequencies[row.cell.frequency]}} × {{row.cell.dimensions.join(' × ') || '全部合计'}}</p>
        <p>{{row.cell.conditions}}</p>
        <p>指标定义　{{row.metric.definition}}</p>
        <p>统计范围　{{row.metric.filters}}</p>
        <p>汇总规则　{{row.metric.aggregation}}</p>
        <p>空值处理　{{row.metric.nullPolicy}}</p>
        <p>制度依据　{{row.metric.sourceTitle}} · {{row.metric.sourceClause}}</p>
      </div>
      <template v-if="!row.flags.length">
        <h4>{{row.rollup.length?'按'+row.rollup.join('、')+'汇总':'保留原结果粒度'}}</h4>
        <p v-for="line in row.reasons" :key="line">{{line}}</p>
      </template>
    </template>
    <template v-if="row.excluded.length">
      <h4>排除其他候选的原因</h4>
      <article v-for="m in row.excluded" :key="m.id">
        <b>{{m.name}} · {{m.code}} · {{behaviors[m.timeBehavior]}}</b>
        <span v-if="m.changed" class="warn">已换至 v{{m.version}}</span>
        <p>原排除理由　{{m.reason}}</p>
        <p>当前定义　{{m.definition}} {{m.filters}}</p>
      </article>
    </template>
    <h4>审核记录</h4>
    <p v-for="(event,i) in row.events" :key="i" class="event">
      <time>{{new Date(event.at).toLocaleString('zh-CN',{hour12:false})}}</time>
      <b>{{eventLabels[event.action]}}</b> {{event.note}}
    </p>
  </div>
</template>
<style scoped>
.case-evidence{font-size:14px;color:var(--dc-text-2,#475569);line-height:1.65;overflow-wrap:anywhere}
header,.event{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
header{justify-content:space-between;color:var(--dc-primary-strong,#1855a7)}
time,.day,header{font-size:13px}
h3,h4,b{color:var(--dc-text,#172a42)}
p,h3{margin:4px 0}
h3{font-size:19px}
h4{font-size:15px;margin:15px 0 6px;border-top:1px solid var(--dc-border,#dae4ef);padding-top:12px}
article,.source,.warn{padding:9px 13px;border-radius:8px;margin-top:8px;background:#f5f8fc}
.warn{color:#854d0e;background:#fff7e3}
span.warn{padding:3px 7px;margin-left:8px;display:inline-block}
</style>
