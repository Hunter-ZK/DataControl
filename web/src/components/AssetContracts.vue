<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { planApi, type ContractExplorer } from '@/api/contractPlans'
import { cardinalities, contractFields, fieldLabel, term } from '@/api/metadataContracts'
import { today } from '@/api/scopedReports'
import { useCapabilities } from '@/api/portalCapabilities'
import { permits } from '@/api/guidance'
import { usePageRecheck } from '@/composables/usePageRecheck'

const props=defineProps<{assetId:string;period?:string}>()
const emit=defineEmits<{plan:[day:string]}>()
const {access}=useCapabilities()
const visible=computed(()=>access.value.available && access.value.v2 && access.value.contracts
  && permits(access.value,'technical') && permits(access.value,'lineage'))
const draft=computed(()=>access.value.associationPlans &&
  ['draft','sql_generate','sql_validate'].every(key=>permits(access.value,key)))
const day=ref(props.period||today()), data=ref<ContractExplorer>(), busy=ref(false), failure=ref(false)
let epoch=0
async function inspect(){
  const token=++epoch
  data.value=undefined
  failure.value=busy.value=false
  if(!visible.value||!day.value)return
  busy.value=true
  try{
    const row=await planApi.explore(props.assetId,day.value)
    if(epoch===token && row.asset.datasetId===props.assetId)data.value=row
  }catch{if(epoch===token)failure.value=true}
  finally{if(epoch===token)busy.value=false}
}
watch(()=>props.period,p=>{day.value=p||today()})
watch([visible,day,()=>props.assetId],inspect,{immediate:true,flush:'sync'})
usePageRecheck(inspect)
onBeforeUnmount(()=>{epoch++})
</script>
<template>
  <section v-if="visible" class="contracts">
    <header><b>已审核的关联条件</b><label>统计日 <input type="date" v-model="day"/></label>
      <button v-if="data?.relations.length && data.contract" @click="emit('plan',day)">
        {{draft?'按此表和统计日生成关联草案':'进入关联核对'}} →
      </button>
    </header>
    <span v-if="busy">正在核对版本…</span>
    <span v-else-if="failure" role="alert">当前无法确认关联权限或版本。<button @click="inspect">重试</button></span>
    <template v-else-if="data">
      <div v-if="data.contract" class="summary">
        <span>粒度 {{data.contract.grain}}</span>
        <span>统计日期字段 {{fieldLabel(data.asset,data.contract.businessDate)}}</span>
        <span>分区键 {{contractFields(data.asset,data.contract.partitionKeys)}}{{data.contract.requiredPartition?'（必填）':''}}</span>
      </div>
      <article v-for="item in data.relations" :key="item.id">
        <b>左关联 {{item.target.bizName}} · {{cardinalities[item.cardinality]}} · 同日对齐</b>
        <code v-for="pair in item.pairs" :key="pair.left+pair.right">{{data.asset.tableName}}.{{fieldLabel(data.asset,pair.left)}} = {{item.target.tableName}}.{{fieldLabel(item.target,pair.right)}}（{{pair.role}}）</code>
        <small>依据 {{item.source}} · v{{item.version}} · {{term(item)}}</small>
      </article>
      <span v-if="!data.relations.length">该日未查到已审核且可见的关联条件。加工血缘不能直接作为关联键。</span>
    </template>
    <span v-else>请选择统计日。</span>
  </section>
</template>
<style scoped>
.contracts{background:#f7faff;border:1px solid var(--dc-border);border-radius:10px;padding:12px 14px;display:grid;gap:10px;line-height:1.65;overflow-wrap:anywhere}
header,.summary{display:flex;flex-wrap:wrap;align-items:center;gap:6px 16px}
header b{margin-right:auto}b{color:var(--dc-text)}
button,input{font:inherit;background:white;border:1px solid var(--dc-border);border-radius:6px;padding:4px 8px;color:var(--dc-primary-strong)}
button{cursor:pointer}article{display:grid;gap:5px;border-top:1px solid var(--dc-border);padding-top:10px}
code{font-family:var(--dc-mono);font-size:12px}small{font-size:12px}
</style>
