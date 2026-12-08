<template>
  <section v-if="visible" class="evidence-area">
    <div class="evidence-head">
      <span>内部可信证据</span>
      <small><ShieldCheck :size="13" />仅使用 DataControl 内部治理事实</small>
    </div>
    <div v-if="evidence?.taskContext" class="context-summary">
      <div class="context-summary-head"><b>业务上下文</b><small>{{ evidence.taskContext.status === 'assembled' ? '证据已组装 · 非SQL校验' : '存在待确认信息' }}</small></div>
      <p>{{ evidence.taskContext.tableCount }} 张表 · {{ evidence.taskContext.metricCount }} 个指标 · {{ evidence.taskContext.lineageCount }} 条血缘</p>
      <p v-if="evidence.taskContext.businessRuleState === 'unavailable'" class="context-gap">业务规则服务不可用</p>
      <div v-if="evidence.taskContext.businessRules?.length" class="rule-evidence">
        <b>召回的已发布业务规则（适用范围待核验）</b>
        <small>规则已召回不代表 SQL 已落实，业务口径仍需核验。</small>
        <div v-for="rule in evidence.taskContext.businessRules" :key="rule.ruleCode + ':' + rule.version">
          <span>{{rule.name}} · {{rule.ruleCode}} v{{rule.version}}</span>
          <small>{{rule.matchBasis === 'asset_link' ? '资产关联' : '文字候选'}}<template v-if="rule.sourceRef"> · {{rule.sourceRef}}</template></small>
        </div>
      </div>
      <p v-if="evidence.taskContext.sqlExampleState === 'unavailable'" class="context-gap">SQL 案例服务不可用</p>
      <div v-if="evidence.taskContext.sqlExamples?.length" class="rule-evidence"><b>已审核 SQL 参考案例（非当前 SQL 校验）</b><div v-for="item in evidence.taskContext.sqlExamples" :key="item.sqlCode + ':' + item.version"><span>{{item.title}} · {{item.sqlCode}} v{{item.version}}</span><small>{{item.verifiedAt || ''}}<template v-if="item.truncated"> · 内容截断</template></small></div></div>
      <p v-for="(gap, index) in evidence.taskContext.blockingGaps" :key="index" class="context-gap">{{ gap.subject ? gap.subject + '：' : '' }}{{ gap.message }}</p>
    </div>
    <div v-if="evidence?.period" class="evidence-row"><span>统计期间</span><b>{{ evidence.period.label }}</b></div>
    <div v-if="evidence?.assets?.length" class="evidence-row">
      <span>可访问资产</span>
      <div class="chips">
        <RouterLink v-for="asset in evidence.assets.slice(0, 12)"
          :key="`${asset.assetType}-${asset.assetId}`"
          :to="assetRoute(asset)"
          class="evidence-asset-link">
          <Database :size="14" />
          <span>{{ asset.title || asset.technicalName || asset.assetId }}</span>
          <small>{{ asset.assetType }}</small>
        </RouterLink>
      </div>
    </div>
    <div v-if="evidence?.metrics?.length" class="evidence-row">
      <span>使用指标</span>
      <div class="chips">
        <span v-for="(metric, index) in evidence.metrics" :key="metric.code || metric.name || `metric-${index}`" class="evidence-chip metric">
          <BarChart3 :size="14" />{{ metric.name || metric.code }}
          <code v-if="metric.code">{{ metric.code }}</code>
        </span>
      </div>
    </div>
    <div v-if="evidence?.datasets?.length" class="evidence-row">
      <span>引用资产</span>
      <div class="chips">
        <span v-for="(table, index) in evidence.datasets.slice(0, 4)" :key="table.tableName || table.name || `dataset-${index}`" class="evidence-chip">
          <Database :size="14" />{{ shortTable(table.tableName || table.name || '') }}
        </span>
      </div>
    </div>
    <div v-if="evidence?.dimensions?.length" class="evidence-row">
      <span>分析维度</span>
      <div class="chips">
        <span v-for="dimension in evidence.dimensions" :key="dimension" class="evidence-chip neutral">{{ dimensionName(dimension) }} <code>{{ dimension }}</code></span>
      </div>
    </div>
    <div v-if="codeValues.length" class="evidence-row">
      <span>标准码值</span>
      <div class="code-values">
        <div v-for="(item, index) in codeValues" :key="`${item.field}-${item.phrase}-${index}`" class="code-value-card">
          <div><b>{{ item.phrase || item.field }}</b><span>{{ item.field }}</span><code>{{ item.codeTableNo }}</code></div>
          <p v-for="match in item.matches.slice(0, 3)" :key="String(match.value)"><span>{{ match.name || '码值' }}</span><code>{{ match.value }}</code></p>
        </div>
      </div>
    </div>
    <div v-if="evidence?.caliber" class="caliber"><span>统计口径</span><p>{{ evidence.caliber }}</p></div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { BarChart3, Database, ShieldCheck } from 'lucide-vue-next'
import type { AgentEvidence } from '@/api/client'

interface CodeValueEvidence {
  tableName?: string | null
  field?: string | null
  phrase?: string | null
  codeTableNo?: string | null
  matches: Array<{ value?: unknown; name?: string | null; description?: string | null }>
}

type P2Evidence = AgentEvidence & { codeValues?: CodeValueEvidence[] }

const props = defineProps<{ evidence?: AgentEvidence }>()
const codeValues = computed(() => (props.evidence as P2Evidence | undefined)?.codeValues || [])

const visible = computed(() => !!(
  props.evidence?.taskContext ||
  props.evidence?.assets?.length ||
  props.evidence?.metrics?.length ||
  props.evidence?.datasets?.length ||
  props.evidence?.dimensions?.length ||
  props.evidence?.period ||
  props.evidence?.caliber ||
  codeValues.value.length
))

function assetRoute(asset: { assetId: string; assetType: string; technicalName?: string }) {
  const code = asset.technicalName || asset.assetId
  switch (asset.assetType) {
    case 'TABLE': return { name: 'dataset', params: { id: asset.assetId } }
    case 'COLUMN': return { name: 'field', params: { id: asset.assetId } }
    case 'METRIC': return { name: 'metric', params: { code } }
    case 'CODE_TABLE': return { name: 'codeTable', params: { no: code } }
    case 'STANDARD': return { name: 'standard', params: { no: code } }
    case 'WORD_ROOT': return { name: 'wordRoot', params: { root: code } }
    case 'STAT_SYSTEM': return { name: 'statSystem', params: { code } }
    default: return { name: 'search', query: { q: code } }
  }
}

function shortTable(value: string) {
  return value.includes('.') ? value.split('.').pop() || value : value
}

function dimensionName(value: string) {
  return ({
    region_code: '地区',
    org_code: '机构',
    org_id: '机构',
    customer_type: '客户类型',
    loan_type: '贷款类型',
    currency_cd: '币种',
    product_code: '产品',
  } as Record<string, string>)[value] || '维度'
}
</script>

<style scoped>
.context-summary { border:1px solid #bfd8e3; border-radius:8px; padding:10px 12px; background:#fff; color:#315b71; font-size:12px; }
.context-summary-head { display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; }
.context-summary-head small { color:#55798c; font-size:11px; }
.context-summary p { margin:5px 0 0; line-height:1.5; }
.context-summary .context-gap { color:#986224; }
.rule-evidence{display:grid;gap:6px;margin-top:9px;padding-top:8px;border-top:1px solid #d3e4ed}.rule-evidence>div{display:grid;gap:3px}.rule-evidence small{color:#607f8e}
.evidence-area { margin-top: 15px; padding: 14px 16px; background: #e7f2f8; border: 1px solid #9fc5d6; border-left: 4px solid #237fa7; border-radius: 12px; display: grid; gap: 11px; }
.evidence-head { display:flex; align-items:center; justify-content:space-between; gap:12px; padding-bottom:9px; border-bottom:1px solid #bfd8e3; }
.evidence-head > span { font-size:13px; font-weight:850; color:#235c75; }
.evidence-head small { display:inline-flex; align-items:center; gap:4px; color:#3e7187; font-size:11px; font-weight:700; }
.evidence-row { display: grid; grid-template-columns: 82px minmax(0,1fr); gap: 10px; align-items: flex-start; }
.evidence-row > span,.caliber > span { font-size: 13px; font-weight: 800; color: #57798b; padding-top: 4px; }
.evidence-row > b { font-size: 14px; color: #204d63; padding-top: 3px; }
.chips { display: flex; flex-wrap: wrap; gap: 7px; }
.evidence-chip { display: inline-flex; align-items: center; gap: 5px; border-radius: 8px; padding: 7px 9px; background: #cee6f1; color: #155f7e; font-size: 13px; font-weight: 700; }
.evidence-chip.metric { background: #d9efe5; color: #1c6b4d; }
.evidence-chip.neutral { background: #fff; border: 1px solid #bed4df; color: #3f6679; font-weight: 650; }
.evidence-chip code { font-size: 11px; color: #5f8293; }
.code-values { display:grid; gap:7px; }
.code-value-card { padding:9px 10px; background:#fff; border:1px solid #b9d3df; border-radius:9px; }
.code-value-card > div { display:flex; align-items:center; gap:7px; flex-wrap:wrap; }
.code-value-card b { color:#174f69; font-size:13px; }
.code-value-card span { color:#607f8e; font-size:12px; }
.code-value-card code { padding:2px 5px; border-radius:5px; background:#edf5f8; color:#326a82; font-size:11px; }
.code-value-card p { margin:6px 0 0; display:flex; gap:7px; align-items:center; font-size:12px; color:#476d7f; }
.caliber { display: grid; grid-template-columns: 82px minmax(0,1fr); gap: 10px; border-top: 1px solid #bfd7e2; padding-top: 10px; }
.caliber p { margin: 0; font-size: 14px; line-height: 1.7; color: #365f72; }
@media(max-width:760px){.evidence-row,.caliber{grid-template-columns:1fr;gap:4px}.evidence-head{align-items:flex-start;flex-direction:column;gap:4px}}
 .evidence-asset-link { display:inline-flex;align-items:center;gap:7px;padding:8px 11px;border:1px solid var(--dc-border);border-radius:9px;background:#fff;color:var(--dc-primary);font-size:13px;text-decoration:none;font-weight:650; }
 .evidence-asset-link:hover { border-color:var(--dc-primary);background:var(--dc-primary-soft); }
 .evidence-asset-link small {font-size:12px;color:var(--dc-text-2);}
</style>
