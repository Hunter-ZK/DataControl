<template>
  <div class="dc-page"><div class="dc-container">
    <section class="dc-page-head"><div><span class="dc-eyebrow">DATA OVERVIEW</span><h1 class="dc-title">数据资产概览</h1><p class="dc-subtitle">{{ scopedPortal ? '按当前授权范围汇总数据表、字段、业务目录与数仓分层。' : '从资产规模、数仓分层和业务目录查看整体数据资产情况。' }}</p></div></section>
    <el-alert v-if="error" title="资产概览暂时不可用，请稍后刷新。" type="error" :closable="false" />
    <section v-if="scopedPortal" class="dc-grid-4">
      <article class="dc-card dc-stat" v-for="stat in stats" :key="stat.name"><AssetIcon :type="stat.type" :size="22"/><small>{{stat.name}}</small><strong>{{index ? fmt(stat.count) : '—'}}</strong><span>{{stat.hint}}</span></article>
    </section>
    <section v-else class="dc-grid-4"><article class="dc-card dc-stat"><AssetIcon type="TABLE" :size="22"/><small>数据集</small><strong>{{fmt(data.tableCount)}}</strong><span>已登记资产表</span></article><article class="dc-card dc-stat"><AssetIcon type="COLUMN" :size="22"/><small>字段</small><strong>{{fmt(data.columnCount)}}</strong><span>字段级元数据</span></article><article class="dc-card dc-stat"><AssetIcon type="METRIC" :size="22"/><small>业务指标</small><strong>{{fmt(data.metricCount)}}</strong><span>已定义指标口径</span></article><article class="dc-card dc-stat"><AssetIcon type="CODE_TABLE" :size="22"/><small>标准码表</small><strong>{{fmt(data.codeTableCount)}}</strong><span>统一标准与码值</span></article></section>
    <div class="overview-grid">
      <section class="dc-card panel"><div class="panel-head"><div><span class="dc-eyebrow">BUSINESS CATALOG</span><h2>业务目录分布</h2></div><el-button v-if="scopedPortal" link type="primary" @click="emit('catalog','')">进入资产目录</el-button><RouterLink v-else to="/catalog">进入资产目录</RouterLink></div><div class="catalog-grid"><article v-for="c in data.topCatalogs||[]" :key="c.code"><div><el-button v-if="scopedPortal" link type="primary" @click="emit('catalog',c.code)">{{c.name}}</el-button><b v-else>{{c.name}}</b><code>{{c.code}}</code></div><strong>{{c.tableCount}}</strong></article></div></section>
      <section class="dc-card panel"><span class="dc-eyebrow">WAREHOUSE LAYERS</span><h2>数仓分层</h2><div class="layers"><div v-for="x in data.layers||[]" :key="x.layerCode"><span><b>{{x.layerCode}}</b><em>{{x.tableCount}} 个数据集</em></span><div class="bar"><i :style="{width:bar(x.tableCount)}"/></div></div></div></section>
    </div>
    <section v-if="!scopedPortal" class="dc-card standards"><span class="dc-eyebrow">REFERENCE ASSETS</span><h2>标准资产规模</h2><div class="reference-stats"><RouterLink to="/standards"><AssetIcon type="STANDARD" :size="20"/><strong>{{fmt(data.standardCount)}}</strong><span>数据标准</span></RouterLink><RouterLink to="/word-roots"><AssetIcon type="WORD_ROOT" :size="20"/><strong>{{fmt(data.wordRootCount)}}</strong><span>词根</span></RouterLink><RouterLink to="/stat-systems"><AssetIcon type="STAT_SYSTEM" :size="20"/><strong>{{fmt(data.statSystemCount)}}</strong><span>统计制度</span></RouterLink></div></section>
  </div></div>
</template>
<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { assetApi, scopedAssetApi, type ScopedCatalogIndex } from '@/api/client'
import AssetIcon from '@/components/AssetIcon.vue'
const props=defineProps<{scopedPortal?:boolean}>()
const emit=defineEmits<{catalog:[code:string]}>()
const index=ref<ScopedCatalogIndex>()
const error=ref(false)
const stats=computed(()=>[
  {type:'TABLE',name:'数据集',count:index.value?.datasets||0,hint:'当前可访问的表'},
  {type:'COLUMN',name:'字段',count:index.value?.fields||0,hint:'授权表包含的字段'},
  {type:'CATALOG',name:'业务目录',count:index.value?.data.length||0,hint:'含可用数据集的目录'},
  {type:'TABLE',name:'数仓分层',count:index.value?.layers.length||0,hint:'可见资产所处分层'},
])
const data=reactive<any>({tableCount:0,columnCount:0,metricCount:0,codeTableCount:0,standardCount:0,wordRootCount:0,statSystemCount:0,layers:[],topCatalogs:[]})
function fmt(v:number){return Number(v||0).toLocaleString()}
function bar(v:number){const max=Math.max(...(data.layers||[]).map((x:any)=>Number(x.tableCount||0)),1);return `${Math.max(8,Math.round(Number(v||0)/max*100))}%`}
onMounted(async()=>{
  try {
    if(!props.scopedPortal){Object.assign(data,await assetApi.overview());return}
    const result=await scopedAssetApi.catalogs()
    index.value=result
    data.topCatalogs=result.data.map(row=>({...row,tableCount:row.total}))
    data.layers=result.layers.map(row=>({layerCode:row.code,tableCount:row.total}))
  } catch {error.value=true}
})
</script>
<style scoped>
.overview-grid{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(300px,.8fr);gap:16px;margin-top:16px}.panel,.standards{padding:22px}.panel-head{display:flex;align-items:flex-end;justify-content:space-between;margin-bottom:16px}.panel h2,.standards h2{font-size:18px;margin:5px 0 0}.panel-head a{font-size:12px;color:var(--dc-primary-strong)}.catalog-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}.catalog-grid article{padding:15px;border:1px solid var(--dc-border);border-radius:11px;display:flex;justify-content:space-between;align-items:center}.catalog-grid article div{display:grid;gap:4px}.catalog-grid b{font-size:13px}.catalog-grid code{font-size:9px;color:var(--dc-text-3)}.catalog-grid strong{font-size:22px;color:#2c7294}.layers{margin-top:14px;display:grid;gap:14px}.layers span{display:flex;justify-content:space-between;align-items:center}.layers b{font-size:12px}.layers em{font-size:10px;color:var(--dc-text-3);font-style:normal}.bar{height:7px;background:#edf4f7;border-radius:999px;overflow:hidden;margin-top:7px}.bar i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#74c7dc,#49a3cd)}.standards{margin-top:16px}.reference-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:14px}.reference-stats a{padding:16px;border:1px solid var(--dc-border);border-radius:11px;background:#fbfdff}.reference-stats strong{display:block;font-size:23px;color:#2b7091}.reference-stats span{font-size:11px;color:var(--dc-text-2)}@media(max-width:980px){.overview-grid{grid-template-columns:1fr}}@media(max-width:650px){.catalog-grid,.reference-stats{grid-template-columns:1fr}}
 .dc-stat{border-top:0;display:grid;justify-items:start;gap:3px}
 .dc-stat small{font-weight:650}
 .dc-stat strong{color:var(--dc-text);margin:5px 0}
 .reference-stats a{display:grid;justify-items:start;gap:6px;background:#fff}
 .reference-stats strong{color:var(--dc-primary);margin:2px 0}
 .bar i{background:linear-gradient(90deg,#93c5fd,var(--dc-primary))}
 .catalog-grid article,.reference-stats a{border-color:var(--dc-border)}

.overview-grid{grid-template-columns:minmax(0,1.4fr) minmax(300px,.85fr)}
.panel,.standards{padding:22px;border-radius:12px}
.catalog-grid article,.reference-stats a{background:#fff;border-radius:9px}
.catalog-grid code,.layers em,.reference-stats span{font-size:12px}
.catalog-grid strong,.reference-stats strong{color:var(--dc-text);font-size:22px}
.layers{gap:16px}
.bar{height:7px;background:#edf2fb}
.bar i{background:linear-gradient(90deg,#80b2ff,#2563eb)}
.dc-grid-4{gap:17px}.dc-stat{position:relative;overflow:hidden;padding:25px;background:linear-gradient(145deg,#fff,#f2f7ff);border-color:#d0e0f7;border-radius:15px;box-shadow:var(--dc-shadow-md)}.dc-stat:before{content:'';position:absolute;left:0;top:0;height:4px;width:100%;background:linear-gradient(90deg,#2869e7,#8ac5ff)}.dc-stat strong{font-size:34px;color:#214e98}.dc-stat small{font-size:14px}.dc-stat span{font-size:13px}.overview-grid{gap:18px;margin-top:18px}.panel,.standards{padding:25px;border-color:#d0e2f9}.panel h2,.standards h2{font-size:20px}.catalog-grid article{padding:18px;border-color:#d9e8f9;background:linear-gradient(145deg,#fff,#f7faff)}.catalog-grid b{font-size:15px;color:#25446c}.catalog-grid code{font-size:12px}.catalog-grid strong{font-size:25px;color:#2164d2}.reference-stats a{padding:20px;background:linear-gradient(135deg,#fff,#f4f9ff);border-color:#d0e2f9;box-shadow:0 5px 15px rgba(41,96,181,.065)}.reference-stats a:hover{border-color:#9ebff3;background:#eaf3ff}.reference-stats strong{color:#225fcf;font-size:29px}.reference-stats span{font-size:13px}.bar{height:9px}
</style>
