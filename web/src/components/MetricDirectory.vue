<template>
  <aside class="dc-card directory" aria-label="指标业务体系">
    <header><FolderTree :size="17"/><h2>业务体系</h2>
      <button v-if="canExpand" class="fold" :aria-label="allOpen?'收起所有主题':'展开所有主题'"
        :title="allOpen?'收起所有主题':'展开所有主题'" @click="toggleAll">
        <ChevronsDownUp v-if="allOpen" :size="16"/><ChevronsUpDown v-else :size="16"/>
      </button>
    </header>
    <section class="folders">
      <button class="node root" :aria-pressed="!system && !topic" @click="select()">
        <Layers :size="16"/>全部业务<span>{{ discovery?.total }}</span>
      </button>
      <div v-for="group in discovery?.systems" :key="group.code" class="group">
        <div class="branch" :class="{current:group.code===system}">
          <button v-if="canExpand" class="toggle" :aria-label="(isOpen(group.code)?'收起':'展开')+group.name"
            :aria-expanded="isOpen(group.code)" @click="toggle(group.code)">
            <ChevronDown v-if="isOpen(group.code)" :size="15"/><ChevronRight v-else :size="15"/>
          </button>
          <button class="node parent" :aria-label="'业务体系 '+group.name" :aria-pressed="group.code===system && !topic"
            @click="select(group.code)">{{ group.name }}<span>{{ group.count }}</span></button>
        </div>
        <div class="leaves" v-if="canExpand && isOpen(group.code)">
          <button class="node" v-for="item in group.topics" :key="item.name" :aria-label="item.name"
            :aria-pressed="(!system || group.code===system) && topic===item.name"
            @click="select(group.code, item.name)">{{ item.name }}<span>{{ item.count }}</span></button>
        </div>
      </div>
      <template v-if="!discovery && view==='search'">
        <button class="node" v-for="item in topics" :key="item" :aria-pressed="topic===item"
          @click="select(undefined,item)">{{ item }}</button>
      </template>
      <p v-if="discovery && !discovery.systems.length">当前统计日暂无可见业务。</p>
    </section>
  </aside>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, FolderTree, Layers } from 'lucide-vue-next'
import type { MetricDiscovery, MetricView } from '@/api/metricLibrary'

const props = defineProps<{
  discovery?: MetricDiscovery
  view: MetricView
  topics: string[]
  system?: string
  topic?: string
}>()
const emit = defineEmits<{ select:[system?:string, topic?:string] }>()
const canExpand = computed(() => props.view==='search' && !!props.discovery?.systems.length)
const state = ref(new Map<string,boolean>())
const allOpen = computed(() => props.discovery?.systems.every(group => isOpen(group.code)))
function isOpen(code:string) {
  return state.value.get(code) ?? (code===props.system || (props.discovery?.total || 0)<=20)
}
function toggle(code:string) {
  state.value.set(code, !isOpen(code))
}
function toggleAll() {
  state.value = new Map((props.discovery?.systems || []).map(group => [group.code,!allOpen.value]))
}
function select(system?:string, topic?:string) {
  if (system) state.value.set(system,true)
  emit('select',system,topic)
}
watch(()=>props.system, code=>{ if(code) state.value.set(code,true) })
</script>

<style scoped>
.directory{padding:15px 10px;min-width:0}
button{font-size:14px;cursor:pointer;border:0;padding:0;background:none;color:var(--dc-text-2)}
header,.branch,.toggle,.node{display:flex;align-items:center;gap:6px}
header{padding:0 7px 11px;gap:9px;color:var(--dc-primary)}
h2{margin:0;color:var(--dc-text);font-size:16px}
.fold{margin-left:auto;padding:4px;line-height:0}
.folders{max-height:64vh;overflow:auto;scrollbar-width:thin}
.node{width:100%;text-align:left;padding:7px 10px;line-height:1.55;border-radius:7px;min-width:0}
.node span{margin-left:auto;font-size:12px;font-variant-numeric:tabular-nums;color:#587093}
.node svg{flex:none}
.root,.parent{font-weight:650;color:var(--dc-text)}
.group{margin-top:4px}
.branch{gap:0}
.toggle{padding:9px 3px 9px 8px}
.toggle+.node{padding-left:5px}
.current .parent,.toggle:hover,.fold:hover{color:var(--dc-primary-strong)}
.leaves{margin-left:15px;border-left:1px solid var(--dc-border);padding-left:6px}
.leaves .node{font-size:13px;padding-block:6px}
.node:hover{background:var(--dc-surface-soft)}
.node[aria-pressed=true]{background:var(--dc-primary-soft);color:var(--dc-primary-strong);font-weight:650;box-shadow:inset 3px 0 var(--dc-primary)}
.node:focus-visible,.toggle:focus-visible{outline-offset:-2px}
p{font-size:13px;color:var(--dc-text-2);padding:0 7px}
@container metrics (max-width:820px){
  .directory{padding:12px}
  .folders{max-height:180px;display:flex;flex-wrap:wrap;gap:6px;align-items:flex-start}
  .group{margin:0;max-width:100%}
  .node{width:auto;font-size:13px;border:1px solid var(--dc-border);padding:6px 9px}
  .leaves{display:flex;flex-wrap:wrap;margin:5px 0 0 14px;gap:4px}
  .leaves .node{font-size:12px;border:0}
}
</style>
