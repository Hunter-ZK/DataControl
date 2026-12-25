<template>
  <section class="related-metrics" aria-label="关联指标">
    <h4>关联指标 <small>{{ day }}</small></h4>
    <p v-if="failed" role="status">暂时无法确认指标关联。<button @click="load(0)">重试</button></p>
    <p v-else-if="!data">正在核对指标口径…</p>
    <p v-else-if="!data.total">当前统计日无可见的指标绑定。</p>
    <template v-else>
      <button class="metric" v-for="item in data.data" :key="item.id" @click="emit('open',{metricId:item.id,period:day})">
        <span>{{item.name}}<small> {{item.code}} · v{{item.version}}</small></span>
        <span v-if="item.underReview">待核定</span><ArrowUpRight v-else :size="16"/>
      </button>
      <div v-if="offset>0 || data.nextOffset!==null" class="pager">
        <button :disabled="!offset" @click="load(offset-size)">上一页</button>
        {{offset+1}}–{{offset+data.data.length}} / {{data.total}}
        <button :disabled="data.nextOffset===null" @click="load(offset+size)">下一页</button>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUpRight } from 'lucide-vue-next'
import { http } from '@/api/client'
import { today } from '@/api/scopedReports'
import type { MetricPage } from '@/api/metricLibrary'

const props=defineProps<{datasetId?:string; reportVersionId?:string; period?:string}>()
const emit=defineEmits<{open:[target:{metricId:string;period:string}]}>()
const day=computed(()=>props.period || today())
const data=ref<MetricPage>(), failed=ref(false), offset=ref(0)
const size=5
let active:AbortController|undefined
async function load(from:number) {
  active?.abort()
  const controller=new AbortController()
  active=controller
  data.value=undefined
  failed.value=false
  if(!props.datasetId && !props.reportVersionId) {failed.value=true;return}
  try {
    const result=await http.get<MetricPage>('/scoped/metrics',{signal:controller.signal,
      params:{datasetId:props.datasetId,reportVersionId:props.reportVersionId,period:day.value,offset:from,limit:size}})
    if(!controller.signal.aborted){data.value=result.data;offset.value=from}
  } catch {if(!controller.signal.aborted)failed.value=true}
}
watch(()=>[props.datasetId,props.reportVersionId,props.period],()=>void load(0),{immediate:true})
onBeforeUnmount(()=>active?.abort())
</script>

<style scoped>
.related-metrics{font-size:13px;padding:14px 0 4px;border-top:1px solid var(--dc-border);margin-top:12px}
h4{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:0 0 6px}
p,small,.pager{color:var(--dc-text-2);font-size:12px;font-weight:400}
button{color:var(--dc-primary);text-align:left;background:none;border:0;cursor:pointer;padding:5px 0;font:inherit}
button:disabled{color:var(--dc-text-2);cursor:default}
button:hover:not(:disabled){text-decoration:underline}
.metric,.pager{display:flex;justify-content:space-between;width:100%;align-items:center;gap:8px;overflow-wrap:anywhere}
.metric svg{flex:none}
</style>
