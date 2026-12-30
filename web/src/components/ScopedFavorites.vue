<template>
  <section class="dc-page dc-container favorites">
    <header class="dc-page-head">
      <div><h1 class="dc-title">我的收藏</h1><p class="dc-subtitle">只列出当前账号仍有权查看的数据集。</p></div>
      <button class="refresh" @click="load" :disabled="busy"><RefreshCw :size="15"/>刷新收藏</button>
    </header>
    <div class="dc-card">
      <p v-if="busy" role="status" class="dc-empty">正在核对可见范围…</p>
      <p v-else-if="error" role="alert" class="dc-empty">暂时无法读取收藏，请重试。</p>
      <div v-else-if="!rows.length" class="dc-empty">
        <Star :size="28"/><h2>暂无可见收藏</h2>
        <p>在数据集详情中点“收藏”，就能从这里再次打开。</p>
        <button class="refresh" @click="emit('navigate','assets')">浏览数据集目录 <ArrowRight :size="16"/></button>
      </div>
      <button v-for="row in rows" :key="row.assetId" class="saved" @click="emit('navigate','assets',{assetId:row.assetId})">
        <AssetIcon type="TABLE" :size="21"/>
        <span><strong>{{row.bizName || row.tableName}}</strong><code>{{row.tableName}}</code></span>
        <small>{{row.layerCode}}</small><ChevronRight :size="17"/>
      </button>
    </div>
  </section>
</template>
<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowRight, ChevronRight, RefreshCw, Star } from 'lucide-vue-next'
import { scopedAssetApi, type ScopedDataset } from '@/api/client'
import type { NavigationRequest, Section } from '@/api/portalNavigation'
import { usePageRecheck } from '@/composables/usePageRecheck'
import AssetIcon from './AssetIcon.vue'

const emit=defineEmits<{navigate:[page:Section, request?:NavigationRequest]}>()
const rows=ref<ScopedDataset[]>([]), error=ref(false), busy=ref(true)
let revision=0
async function load(){
  const current=++revision
  rows.value=[]
  error.value=false
  busy.value=true
  try {
    const visible=await scopedAssetApi.favorites()
    if(current===revision)rows.value=visible
  } catch {
    if(current===revision)error.value=true
  } finally {
    if(current===revision)busy.value=false
  }
}
onMounted(load)
usePageRecheck(load)
onBeforeUnmount(()=>{++revision})
</script>
<style scoped>
.favorites .dc-card{padding:0 22px}
.saved,.refresh{border:0;display:flex;align-items:center;gap:12px;cursor:pointer;background:white;color:var(--dc-text)}
.saved{width:100%;text-align:left;padding:15px 0}
.saved+.saved{border-top:1px solid var(--dc-border)}
.saved:hover{background:var(--dc-surface-soft);color:var(--dc-primary)}
.saved span:nth-child(2){display:grid;min-width:0;flex:1;overflow-wrap:anywhere}
code,small{color:var(--dc-text-2);font-size:13px}
.refresh{border:1px solid var(--dc-border);padding:7px 13px;border-radius:9px;font-size:14px;color:var(--dc-primary);white-space:nowrap}
.dc-empty .refresh{margin:18px auto 0}
.dc-empty h2{margin:7px 0;font-size:17px;color:var(--dc-text)}
.dc-empty>svg{color:#df9222}
</style>
