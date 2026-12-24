<template>
  <section class="task-journey" aria-label="任务执行阶段">
    <div class="journey-title">
      <span class="journey-icon"><ListChecks :size="17"/></span>
      <div><b>{{ tier === 'multi' ? '多步任务进度' : '本轮处理进度' }}</b>
        <p>按用途归类工具调用。任务结论和校验结果请查看回答。</p>
      </div>
      <span class="journey-count">{{ steps.length }} 次调用</span>
    </div>
    <ol class="journey-stages">
      <li v-for="(stage, index) in stages" :key="stage.id" :class="stage.state">
        <span class="stage-number">
          <Check v-if="stage.state==='done'" :size="13"/>
          <X v-else-if="stage.state==='error'" :size="13"/>
          <LoaderCircle v-else-if="stage.state==='running'" :size="13" class="spin"/>
          <template v-else>{{index+1}}</template>
        </span>
        <span class="stage-main"><b>{{stage.title}}</b><small>{{stage.description}}</small></span>
        <span class="stage-status">{{ stage.state === 'idle' ? '暂无记录' : toolStatusLabel[stage.state] }}</span>
      </li>
    </ol>
  </section>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { Check, ListChecks, LoaderCircle, X } from 'lucide-vue-next'
import type { AgentActivity } from '@/api/client'

import { journeyStages, processSteps, toolStatusLabel } from './presentation'
const props = withDefaults(defineProps<{
  events?: AgentActivity[]
  tier?: 'standard' | 'multi'
  running?: boolean
}>(), { tier: 'standard', running: false })
const steps = computed(() => processSteps(props.events, props.running))
const stages = computed(() => journeyStages(steps.value, props.tier))
</script>
<style scoped>
.task-journey{padding:15px 16px;margin:14px 0;border:1px solid var(--dc-border);border-radius:11px;background:#fbfcff}
.journey-title{display:flex;align-items:center;gap:10px}
.journey-icon{display:grid;place-items:center;width:31px;height:31px;border-radius:8px;color:var(--dc-primary);background:#e8f1ff;flex:none}
.journey-title div{flex:1;min-width:0}
.journey-title b{font-size:13px;color:var(--dc-text)}
.journey-title p{font-size:12px;color:var(--dc-text-3);margin:1px 0 0;line-height:1.5}
.journey-count{color:var(--dc-primary);font-size:12px;font-weight:740;font-variant-numeric:tabular-nums}
.journey-stages{list-style:none;padding:13px 0 0;margin:0;display:grid;gap:2px}
.journey-stages li{display:flex;gap:10px;align-items:center;padding:9px 5px;position:relative}
.journey-stages li+li:before{content:'';position:absolute;left:16px;top:-11px;width:1px;height:18px;background:#dfe7f3}
.stage-number{width:23px;height:23px;border-radius:50%;display:grid;place-items:center;flex:none;font-size:12px;font-weight:700;color:#96a4b7;background:#edf1f7;z-index:1}
.stage-main{flex:1;min-width:0;display:grid;gap:1px}
.stage-main b{font-size:12px;color:#52657f;font-weight:650}
.stage-main small{font-size:12px;color:#99a6b8}
.stage-status{font-size:12px;color:#8798ad}
li.done .stage-number{background:#e0f5eb;color:#087e66}
li.done .stage-main b,li.done .stage-status{color:#087e66}
li.running .stage-number{background:#e9f1ff;color:#2563eb}
li.running .stage-main b,li.running .stage-status{color:#2563eb}
li.error .stage-number{background:#fee9e9;color:#cb3845}
li.unknown .stage-status{color:#85520a}
li.error .stage-status{color:#cb3845}
.spin{animation:turn 1s linear infinite}
@keyframes turn{to{transform:rotate(360deg)}}
@media(max-width:600px){.task-journey{padding:11px}.journey-title p{font-size:12px}.stage-main small{font-size:12px}}

/* Atlas 2.1 — premium AI workspace without fabricated progress */

.task-journey{border-color:#c8ddf7;background:linear-gradient(135deg,#f2f7ff,#fff);box-shadow:0 5px 16px #2867ab0c}
.journey-icon{width:39px;height:39px;border-radius:11px;background:#dcecff;color:#276de4}
.journey-title b{font-size:14px;color:#25456e}
.journey-count{background:#e5efff;border-radius:8px;padding:6px 10px;color:#2867ce;font-size:13px}
.journey-stages{gap:5px}
.journey-stages li{padding:11px 12px;border:1px solid #e2eafa;background:#fff;border-radius:9px}
.journey-stages li:nth-child(even){background:#f7faff}
.journey-stages li.done{background:#f0faf6;border-color:#ccece0}
.journey-stages li.running{background:#edf4ff;border-color:#b5d4fa;box-shadow:inset 3px 0 #3478ea}
.journey-stages li.unknown{background:#fff9ed;border-color:#eed6aa}
.journey-stages li.error{background:#fff4f4;border-color:#f0cece}
.journey-stages li+li:before{display:none}
.stage-number{width:27px;height:27px}
.stage-main b{font-size:13px}
.stage-main small{font-size:12px}

</style>
