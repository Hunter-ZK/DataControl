<script setup lang="ts">
import type {Component} from 'vue'
defineProps<{icon:Component;title:string;eyebrow:string;stats?:[string|number,string][]}>()
</script>
<template>
  <header class="catalog-banner">
    <div class="banner-mark"><component :is="icon" :size="30"/></div>
    <div><span>{{eyebrow}}</span><h1 class="dc-title">{{title}}</h1></div>
    <div class="banner-end">
      <div class="banner-metrics" v-for="[n,label] in stats" :key="label"><strong>{{n}}</strong><span>{{label}}</span></div>
      <slot/>
    </div>
  </header>
</template>
<style scoped>
.catalog-banner{display:flex;align-items:center;gap:21px;position:relative;overflow:hidden;padding:22px 27px;margin-bottom:20px;border-radius:16px;background:linear-gradient(108deg,#17427e,#317be4);color:#fff;box-shadow:0 13px 31px rgba(33,91,166,.16)}
.catalog-banner:after{content:'';position:absolute;width:340px;height:220px;right:45px;top:-60px;background:radial-gradient(circle,rgba(147,207,255,.28),transparent 72%);pointer-events:none}
.banner-mark{display:grid;place-items:center;width:60px;height:60px;flex:none;border:1px solid #86b7ef;border-radius:16px;background:rgba(255,255,255,.15)}
.catalog-banner span{font-size:12px;color:#c0e2ff;letter-spacing:.09em;font-weight:720}
.banner-metrics{margin-left:auto;display:grid;justify-items:center;gap:2px;min-width:108px;z-index:1}
.banner-metrics strong{font-size:31px}
.catalog-banner{isolation:isolate;padding:19px 26px;min-height:100px;gap:19px;box-shadow:0 7px 20px #215ba61c}
.catalog-banner h1{margin:3px 0 0;color:#fff;font-size:23px;line-height:1.4;letter-spacing:0}
.catalog-banner:before{content:"";position:absolute;z-index:-1;inset:0;background-image:linear-gradient(#ffffff0d 1px,transparent 1px),linear-gradient(90deg,#ffffff0d 1px,transparent 1px);mask-image:linear-gradient(90deg,transparent 18%,#000 95%);background-size:28px 28px}
.catalog-banner:after{z-index:-1}
.banner-mark svg{width:29px;height:29px}
.banner-end{display:flex;margin-left:auto;align-items:center;gap:8px;flex-wrap:wrap}
.banner-metrics{margin:0;padding:0 21px;min-width:102px}
.banner-metrics+.banner-metrics{border-left:1px solid #ffffff40}
.banner-metrics strong{font-size:26px;line-height:1.18;letter-spacing:-.6px;font-variant-numeric:tabular-nums}
.banner-metrics span{color:#def1ff;font-size:12px;font-weight:500;letter-spacing:.04em}
.catalog-banner{color:white;flex-wrap:wrap;container-type:inline-size}
.catalog-banner :deep(.wallgo){display:inline-flex;align-items:center;gap:8px;min-height:38px;font-size:14px;font-weight:600;color:white;border-radius:9px;padding:7px 14px;background:#ffffff1f;border:1px solid #ffffff80;cursor:pointer}
.catalog-banner :deep(.wallgo:hover){background:white;color:#245ac3}
@container(max-width:800px){.banner-end{width:100%;gap:10px}.banner-metrics{min-width:0;padding:0 10px}.banner-metrics strong{font-size:20px}.banner-mark{display:none}}
@media(max-width:620px){.catalog-banner{padding:15px;gap:12px}}
</style>
