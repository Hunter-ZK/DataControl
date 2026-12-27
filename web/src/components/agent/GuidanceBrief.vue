<template>
  <section class="brief" :class="{paired:row.perspective && (row.assumptions?.length || row.state==='ready')}" aria-label="岗位解读与核对条件">
    <div v-if="row.perspective" class="brief-main">
      <div class="profile">
        <component :is="icons[row.perspective.key] || UserRound" :size="19"/>
        <strong>{{ row.perspective.label }}视角</strong>
        <span>指引 v{{ row.perspective.version }}</span>
      </div>
      <h4>{{row.perspective.focus}}</h4>
      <ul v-if="row.perspective.lines.length" :class="{steps:row.perspective.layout==='steps'}">
        <li v-for="line in row.perspective.lines" :key="line">{{line}}</li>
      </ul>
    </div>
    <div v-if="row.assumptions?.length || row.state==='ready'" class="conditions">
      <div class="profile">
        <SlidersHorizontal :size="16"/><strong>本次口径</strong>
        <button v-if="row.state==='ready'" type="button" :disabled="disabled" @click="emit('revise')">
          <RefreshCcw :size="14"/>更换口径
        </button>
      </div>
      <dl>
        <div v-for="item in row.assumptions" :key="item.label+item.value"><dt>{{item.label}}</dt><dd>{{item.value}}</dd></div>
      </dl>
    </div>
    <div v-if="row.checks?.length" class="checks" aria-label="本次核验">
      <span v-for="check in row.checks" :key="check"><ListChecks :size="15"/>{{check}}</span>
    </div>
    <details v-if="row.hints?.length" class="suggestions">
      <summary>相关线索 · {{row.hints.length}} 项，适用性待核对</summary>
      <p v-for="hint in row.hints" :key="hint.label+hint.detail"><b>{{hint.label}}</b> {{hint.detail}}</p>
    </details>
  </section>
</template>
<script setup lang="ts">
import { BookOpenCheck, BriefcaseBusiness, ChartNoAxesCombined, Code2, ListChecks, RefreshCcw,
  ShieldCheck, SlidersHorizontal, UserRound, Workflow } from 'lucide-vue-next'
import type {GuidanceAnswer} from '@/api/guidance'
defineProps<{row:GuidanceAnswer;disabled:boolean}>()
const emit=defineEmits<{revise:[]}>()
const icons={business:BriefcaseBusiness,report:BookOpenCheck,developer:Code2,governance:Workflow,manager:ChartNoAxesCombined,auditor:ShieldCheck}
</script>
<style scoped>
.brief{margin:14px 0 18px;overflow:hidden;border:1px solid #ccdef6;border-radius:13px;background:#fff;font-size:14px;text-align:left;line-height:1.65;color:#2c476d}
.brief:empty{display:none}
.brief-main,.conditions,.suggestions,.checks{padding:13px 18px}
.brief-main{background:#f2f7ff;border-left:3px solid var(--dc-primary)}
.profile,.profile button,.checks,.checks span{display:flex;align-items:center;gap:7px}
.profile{color:#2253a2;flex-wrap:wrap}
.profile span,.profile button{margin-left:auto;font-size:12px;color:#546e90}
.profile button{border:1px solid #ccdff6;background:white;color:#2557a2;cursor:pointer;padding:5px 10px;border-radius:7px}
.profile button:hover{background:#eff6ff}
h4{margin:7px 0 2px;font-size:16px;color:#183967}
ul{margin:5px 0 0;padding-left:20px}
/* Steps are already numbered by the published template. */
ul.steps{list-style:none;padding-left:0}
ul.steps li{padding-left:1.3em;text-indent:-1.3em}
li+li{margin-top:4px}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(180px,100%),1fr));gap:9px 14px;margin:9px 0 0}
dt{font-size:12px;color:#587190}
dd{margin:0;font-weight:600;font-variant-numeric:tabular-nums}
.checks,.suggestions{border-top:1px solid #e3edfb;font-size:13px}
.checks{gap:8px 16px;flex-wrap:wrap;color:#345d7a;background:#f8fbff}
.checks svg{flex:none}
summary{cursor:pointer;color:#845307;font-weight:600}
p{margin:6px 0}
@media(min-width:1350px){
  .brief.paired{display:grid;grid-template-columns:1.15fr 1fr}
  .conditions{border-left:1px solid var(--dc-border)}
  .checks,.suggestions{grid-column:1/-1}
  dl{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:520px){.brief-main,.conditions,.suggestions,.checks{padding:10px 12px}}
</style>
