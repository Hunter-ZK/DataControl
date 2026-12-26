<template>
  <section class="dc-card comparison" tabindex="-1" aria-label="口径比较结果">
    <div class="dc-toolbar">
      <h2 class="dc-section-title">逐项核对</h2>
      <el-tag :type="result.comparable ? 'success' : 'warning'">
        {{ result.comparable ? '口径可比' : '不可直接比较' }}
      </el-tag>
      <label><input type="checkbox" v-model="differencesOnly"> 只看差异和未确认项</label>
      <el-button link @click="emit('close')">收起比较</el-button>
    </div>
    <p v-if="result.left.underReview || result.right.underReview" role="alert" class="review-note">
      可对照原文，核定中的口径暂不能引用或合并使用。
    </p>
    <p v-if="rows.some(row=>row.diff)" class="diff-key">按左侧基准对照，划线为基准独有文字，下划线为右侧独有文字。</p>
    <div class="dc-table-wrap">
      <table class="dc-table">
        <thead><tr><th>比较维度</th>
          <th v-for="(item,index) in [result.left,result.right]" :key="index">
            {{ index ? rightPeriod : leftPeriod }} · {{ item.reportCode }} / {{ item.itemCode }} · v{{ item.version }}<br>
            {{ item.reportName }} · {{ item.name }}
            <span v-if="item.underReview" class="review-note"> · 核定中</span>
            <div v-if="index ? rightAsOf : leftAsOf">
              截止 {{ new Date((index ? rightAsOf : leftAsOf)!).toLocaleString('zh-CN') }}
            </div>
          </th>
          <th>核对结果</th>
        </tr></thead>
        <tbody>
          <tr v-for="entry in rows" :key="entry.key" :class="{ change: entry.status !== 'same' }">
            <th scope="row">{{ entry.label }}</th>
            <td><InlineDiff v-if="entry.diff" :runs="entry.diff.before"/><template v-else>{{ entry.left || '未提供' }}</template></td>
            <td><InlineDiff v-if="entry.diff" :runs="entry.diff.after" addition/><template v-else>{{ entry.right || '未提供' }}</template></td>
            <td>{{ status[entry.status] || '未确认' }}</td>
          </tr>
          <tr v-if="rows.length === 0"><td colspan="4">未找到符合筛选条件的维度。</td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { diffText } from './textDiff'
import InlineDiff from './InlineDiff.vue'
import type { Comparison } from '@/api/scopedReports'
const props = defineProps<{ result: Comparison; leftPeriod: string; rightPeriod: string; leftAsOf?: string; rightAsOf?: string }>()
const emit = defineEmits<{ close: [] }>()
const differencesOnly = ref(false)
const rows = computed(() => props.result.dimensions
  .filter(row => !differencesOnly.value || row.status !== 'same')
  .map(row => ({
    ...row,
    diff: row.status==='different' && row.left && row.right ? diffText(row.left, row.right) : undefined,
  })))
const status = { same: '相同', different: '不同', unknown: '未确认', incomparable: '不可比' }
</script>
<style scoped>
.comparison { padding: 20px; margin-top: 16px; scroll-margin-top: 20px }
.dc-toolbar { margin-bottom: 12px }
.review-note { color: #945110 }
label { margin-left: auto; font-size: 14px }
h2 { margin: 0 }
th, td { overflow-wrap: anywhere; white-space: pre-wrap }
.diff-key{font-size:13px;color:var(--dc-text-2)}
.dc-table tr.change td:last-child { background: #fff8eb }
.change td:last-child { color: #945110; font-weight: 650 }
th:first-child, td:last-child { width: 110px }
.dc-table th { font-size: 14px }
</style>
