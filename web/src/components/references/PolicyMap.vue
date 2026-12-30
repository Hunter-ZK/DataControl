<script setup lang="ts">
import {computed} from 'vue'
import {BookOpen, ArrowUpRight, Files} from 'lucide-vue-next'
import type {PolicyItem, PolicyView, ReferencePage} from '@/api/assetReferences'

const props=defineProps<{page?:ReferencePage<PolicyItem>; layout:PolicyView}>()
const emit=defineEmits<{change:[view:PolicyView]; open:[item:PolicyItem]; topic:[name:string]}>()
const groups=computed(()=>{
  const all=new Map<string,PolicyItem[]>()
  for(const row of props.page?.data ?? []){
    const key=props.layout==='topic'?row.topic||'':row.clause
    const list=all.get(key) ?? []
    list.push(row)
    all.set(key,list)
  }
  return Array.from(all,([key,items])=>({key,items}))
})
</script>
<template>
  <section aria-label="制度引用关系">
    <p>按已发布表项中的来源标题归集条款摘录。同一份制度可用于多张报表，专题按报送业务组织，可引用多份制度。</p>
    <header>
      <div role="group" aria-label="制度引用查看方式">
        <button :aria-pressed="layout==='clause'" @click="emit('change','clause')">按条款查报表</button>
        <button :aria-pressed="layout==='topic'" @click="emit('change','topic')">按专题查条款</button>
      </div>
      <small v-if="page && page.total>page.data.length">按当页表项分组，下一页可能继续列出同一组</small>
    </header>
    <article v-for="group in groups" :key="group.key" class="clause">
      <template v-if="layout==='clause'">
        <h3><BookOpen :size="16"/>条款摘录</h3>
        <p class="quote">{{group.key}}</p>
      </template>
      <h3 v-else>
        <Files :size="16"/>报送专题 · {{group.key||'未登记'}}
        <button class="open" v-if="group.key" @click="emit('topic',group.key)">查看完整专题 <ArrowUpRight :size="13"/></button>
      </h3>
      <div class="clause-items">
        <div v-for="item in group.items" :key="item.versionId">
          <button v-if="layout==='clause' && item.topic" class="topic" @click="emit('topic',item.topic)"
            :aria-label="'查看报送专题 '+item.topic">报送专题 · {{item.topic}} <ArrowUpRight :size="13"/></button>
          <strong>{{item.reportCode}} · {{item.reportName}}</strong>
          <span>表样 {{item.formVersion}}　{{item.position}}</span>
          <p><b>{{item.name}}</b>　{{item.itemCode}} · 表项 v{{item.version}}</p>
          <p class="quote" v-if="layout==='topic'">{{item.clause}}</p>
          <small v-if="item.geography || item.unit || item.grain">
            {{[item.geography,item.grain,item.unit].filter(Boolean).join(' · ')}}
          </small>
          <small>表项自 {{item.validFrom}} 起生效{{item.validTo?'，至 '+item.validTo+' 前':''}}</small>
          <small v-if="item.underReview" class="warning">正在核定，暂停引用</small>
          <button class="open" @click="emit('open',item)">查看表项 <ArrowUpRight :size="14"/></button>
        </div>
      </div>
    </article>
  </section>
</template>
<style scoped>
section{font-size:13px;color:var(--dc-text-2)}
p,h3{margin:0}
section>p{margin:14px 0;line-height:1.7}
header,header div,h3,.topic,.open{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header{justify-content:space-between}
header div{background:#eef3fb;border-radius:8px;padding:3px;gap:1px}
button{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer}
header button{padding:6px 10px;border-radius:6px}
header button[aria-pressed=true]{background:white;box-shadow:0 1px 4px #14397416;color:var(--dc-primary-strong);font-weight:600}
.clause{border:1px solid var(--dc-border);border-radius:10px;overflow:hidden;margin-top:14px;background:#f7faff}
.clause h3{padding:12px 16px 8px;color:var(--dc-primary-strong);font-size:14px}
h3 .open{margin-left:auto;font-size:13px}
.quote{color:var(--dc-text);white-space:pre-wrap;font-size:14px;line-height:1.7}
.clause>.quote{margin:0 16px 14px}
.clause-items{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(255px,100%),1fr));gap:1px;padding-top:1px;background:var(--dc-border)}
.clause-items>div{display:flex;flex-direction:column;align-items:flex-start;gap:5px;background:white;padding:14px 16px}
.clause-items>div:hover{background:#fafdff}
.topic,.open{gap:4px;color:var(--dc-primary-strong)}
.topic:hover,.open:hover{text-decoration:underline}
.clause-items strong{font-size:15px;color:var(--dc-text)}
.clause-items p{margin:5px 0 2px}
.clause-items small{font-size:12px;line-height:1.5}
.clause-items .open{padding-top:6px;margin-top:auto}
.warning{background:#fff7dc;color:#825a09;border-radius:7px;padding:5px 9px}
</style>
