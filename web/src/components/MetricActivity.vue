<template>
  <header>
    <h2>{{ ranking ? '指标访问排名' : '我的最近访问' }}</h2>
    <div role="group" aria-label="访问统计范围">
      <button v-for="n in windows" :key="n" :aria-pressed="days===n"
        @click="emit('setDays',n)">近 {{ n }} 天</button>
    </div>
  </header>
  <p class="scope">{{ systemName || '全部业务' }} · 仅含 {{ period }} 可见的指标，最多显示 10 项</p>
  <p class="scope" v-if="ranking">按最近 {{ days }} 天的实际访问排序，同一账号访问同一指标每天计 1 次（UTC）。</p>
  <p class="scope" v-else>仅显示你最近 {{ days }} 天访问过的指标，按最后访问时间排列。</p>
  <div class="activity-list" :class="{recent:!ranking}" v-if="items.length">
    <div class="grid legend" aria-hidden="true">
      <span>{{ ranking ? '排名' : '' }}</span><span>指标名称 / 编码</span>
      <span>业务归属 / 类型</span><span>{{ ranking ? '访问次数' : '最后访问' }}</span><span v-if="ranking">访问人数</span>
    </div>
    <button v-for="(item,index) in items" :key="item.id" class="grid entry"
      :aria-label="'查看指标 '+item.name+' '+item.code" :data-metric="item.id" @click="emit('open', item.id)">
      <b v-if="ranking" class="rank" :class="{top:index<3}">{{ index+1 }}</b>
      <History v-else :size="17" class="icon"/>
      <span class="name"><b>{{ item.name }}</b><code class="dc-tech">{{ item.code }}</code></span>
      <span class="topic">{{ item.systemName }} / {{ item.topic }}<small>{{ metricKinds[item.kind] }}</small></span>
      <template v-if="ranking">
        <span class="views">{{ item.views.toLocaleString() }} 次<span class="track"><i :style="{width: width(item.views)}"/></span></span>
        <span class="visitors">{{ item.visitors.toLocaleString() }} 人</span>
      </template>
      <time v-else :datetime="item.lastViewedAt || undefined">{{ formatDate(item.lastViewedAt) }}</time>
      <ChevronRight :size="16" class="icon"/>
    </button>
  </div>
  <div v-else class="dc-empty">
    <p>近 {{ days }} 天{{ ranking ? '暂无可见指标的访问记录' : '你尚未访问当前范围内的指标' }}。</p>
    <button class="go" @click="emit('browse')">去检索指标</button>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ChevronRight, History } from 'lucide-vue-next'
import { metricKinds, type MetricDays, type MetricSummary } from '@/api/metricLibrary'
const props = defineProps<{
  ranking: boolean
  items: MetricSummary[]
  period: string
  days: MetricDays
  systemName?: string
}>()
const emit = defineEmits<{ open:[id:string]; setDays:[days:MetricDays]; browse:[] }>()
const windows = [7,30] as const
const maxViews = computed(() => Math.max(1,...props.items.map(row => row.views)))
const width = (value:number) => (100*value/maxViews.value)+'%'
const dateFormat = new Intl.DateTimeFormat('zh-CN',{dateStyle:'medium',timeStyle:'short'})
function formatDate(raw:string|null) {
  if (!raw) return '未登记时间'
  const value = new Date(raw)
  return Number.isNaN(value.getTime()) ? '未登记时间' : dateFormat.format(value)
}
</script>

<style scoped>
button{border:0;padding:0;background:none;color:inherit;cursor:pointer}
header,[role=group]{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
header{justify-content:space-between;margin-bottom:9px}
h2{font-size:18px;margin:0}
[role=group]{background:var(--dc-surface-soft);padding:3px;border-radius:8px}
[role=group] button{padding:4px 10px;font-size:13px;border-radius:6px;color:var(--dc-text-2)}
[role=group] button[aria-pressed=true]{color:var(--dc-primary-strong);background:#fff;box-shadow:var(--dc-shadow-sm);font-weight:650}
.scope{margin:2px 0;font-size:13px;color:var(--dc-text-2)}
.activity-list{border:1px solid var(--dc-border);border-radius:10px;overflow:hidden;margin-top:16px}
.grid{display:grid;grid-template-columns:34px minmax(0,1.4fr) minmax(0,1.1fr) minmax(0,1fr) auto 16px;gap:16px;align-items:center;text-align:left;width:100%;padding:14px 16px}
.recent .grid{grid-template-columns:24px minmax(0,1.4fr) minmax(0,1.2fr) minmax(0,1fr) 16px}
.legend{padding-block:10px;background:#eff5ff;color:#4a6484;font-size:13px;font-weight:650}
.entry{font-size:14px;border-top:1px solid var(--dc-border);scroll-margin-top:76px}
.entry:hover{background:var(--dc-surface-soft)}
.entry:focus-visible{outline-offset:-2px}
.rank{width:30px;text-align:center;color:var(--dc-text-2);font-variant-numeric:tabular-nums}
.top{padding:2px 0;border-radius:7px;color:#2459c7;background:#e6efff}
.entry:nth-child(2) .top{background:var(--dc-primary);color:#fff}
.name b{font-size:15px}
.name code,small{display:block;margin-top:4px}
.icon,.views,.entry:hover .name b,.go{color:var(--dc-primary-strong)}
.views{font-weight:650}
.track,.track i{display:block;border-radius:3px;height:5px;margin-top:5px}
.track{background:#e9f0fb}
.track i{background:linear-gradient(90deg,#76acfa,var(--dc-primary))}
time,small{color:var(--dc-text-2);font-size:13px}
time{font-variant-numeric:tabular-nums}
.visitors,.legend span:last-child:nth-child(5){text-align:right;min-width:60px}
@container metrics (max-width:920px){
  .grid{padding-inline:10px;gap:10px}
}
@container metrics (max-width:640px){
  .legend{display:none}
  .entry,.recent .entry{grid-template-columns:25px minmax(0,1fr) auto;gap:6px 10px}
  .entry:nth-child(2){border-top:0}
  .entry svg:last-child{display:none}
  .name{grid-column:2/4}
  .topic{grid-column:2/4;color:var(--dc-text-2);font-size:13px}
  .topic small{display:inline;margin-left:10px}
  .views,time{grid-column:2}
  time{grid-column:2/4}
}
</style>
