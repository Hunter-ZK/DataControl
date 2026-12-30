<script setup lang="ts">
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import type { Metric, MetricDecision } from '@/api/metricLibrary'
import { caseApi, caseError, targetLabel, type CaseTarget, type CaseTemplate } from '@/api/metricCases'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'

const props=defineProps<{target:CaseTarget; choices:{metric:Metric;decisions:MetricDecision[]}[]; source?:CaseTemplate}>()
const emit=defineEmits<{mine:[]}>()
const options=computed(()=>props.choices.flatMap(c=>c.decisions.filter(d=>['DIRECT','AGGREGATE'].includes(d.decision))
  .map(cell=>({metric:c.metric,cell}))))
const sameScope=computed(()=>new Set(props.choices.map(c=>c.metric.departmentId)).size===1)
const chosen=ref(0)
const selected=computed(()=>options.value[chosen.value])
const excluded=computed(()=>props.choices.filter(c=>c.metric.id!==selected.value?.metric.id).map(c=>c.metric))
const title=ref(props.source?.title||''), scope=ref(props.source?.scope||''), rationale=ref('')
const reasons=ref<Record<string,string>>({})
const submitted=ref(false),busy=ref(false),error=ref('')
const ready=computed(()=>title.value.trim().length>=4 && scope.value.trim().length>=6 &&
  rationale.value.trim().length>=6 && excluded.value.every(x=>(reasons.value[x.id]||'').trim().length>=4))
let key=''
const controller=new AbortController()
watch(chosen,()=>{rationale.value='';reasons.value={}})
watch([chosen,title,scope,rationale,reasons],()=>{key='';error.value=''},{deep:true})
onBeforeUnmount(()=>controller.abort())
async function save(){
  if(!ready.value||busy.value||submitted.value||!selected.value||!sameScope.value)return
  if(containsSensitiveInput(title.value,scope.value,rationale.value,...Object.values(reasons.value))){
    error.value=metadataWarning;return
  }
  const {metric,cell}=selected.value
  const {formCode,formVersion,itemCode,position,datasetId,columnId}=cell
  busy.value=true
  try{
    key ||= crypto.randomUUID()
    await caseApi.submit({
      title:title.value,scope:scope.value,rationale:rationale.value,target:props.target,requestKey:key,
      sourceId:props.source?.id,selected:{id:metric.id,versionId:metric.versionId,formCode,formVersion,itemCode,position,datasetId,columnId},
      excluded:excluded.value.map(m=>({id:m.id,versionId:m.versionId,reason:reasons.value[m.id]}))
    },controller.signal)
    if(!controller.signal.aborted)submitted.value=true
  }catch(cause){if(!controller.signal.aborted)error.value=caseError(cause)}
  finally{busy.value=false}
}
</script>
<template>
  <section class="proposal" v-if="options.length" aria-label="沉淀复用案例">
    <p v-if="!sameScope||choices.some(x=>x.metric.underReview)">仅当全部候选在同一部门且依据有效时可以送审。请移除跨部门或待核定的候选。</p>
    <p v-else-if="submitted" role="status">案例已提交审核，通过后在所属部门共享。<button @click="emit('mine')">查看我的送审</button></p>
    <details v-else>
      <summary>将本次判断提交为复用案例</summary>
      <p>{{target.period}} · {{targetLabel(target)}} · {{selected?.metric.departmentName}}</p>
      <form @submit.prevent="save">
        <fieldset :disabled="busy">
          <label>选用的固定报表位置
            <select v-model="chosen" aria-label="选用结果">
              <option v-for="({metric,cell},i) in options" :key="i" :value="i">
                {{metric.name}} v{{metric.version}} · {{cell.formCode}} {{cell.position}} · {{cell.itemCode}} · {{cell.decision==='DIRECT'?'直接复用':'汇总后复用'}}
              </option>
            </select>
          </label>
          <label>需求名称<input v-model="title" maxlength="120" required placeholder="例如，按机构核对月末存款余额"/></label>
          <label>统计范围与排除条件<textarea v-model="scope" rows="2" maxlength="800" required placeholder="说明对象范围、地区、过滤和例外情况，至少 6 字"/></label>
          <label>选用理由与汇总办法<textarea v-model="rationale" rows="2" maxlength="800" required placeholder="说明为什么符合口径，如何排除合计行和重复分组，至少 6 字"/></label>
          <label v-for="item in excluded" :key="item.id">排除 {{item.name}} 的理由
            <input v-model="reasons[item.id]" maxlength="400" required :aria-label="'排除 '+item.code+' 的理由'" placeholder="说明不选该指标的口径或使用限制，至少 4 字"/>
          </label>
          <p>送审内容仅限元数据，不填写业务数值、客户资料或密钥。审核通过后同部门获授权人员可见。</p>
          <p v-if="error" role="alert">{{error}}</p>
          <button :disabled="busy||!ready" type="submit">{{busy?'正在核验…':'提交案例审核'}}</button>
        </fieldset>
      </form>
    </details>
  </section>
</template>
<style scoped>
.proposal{border-top:1px solid var(--dc-border);margin-top:16px;padding-top:14px}
summary{font-weight:600;color:var(--dc-primary-strong);cursor:pointer}
fieldset{display:grid;gap:12px;min-width:0;padding:0;margin:0;border:none}
label{display:grid;gap:5px;min-width:0}
input,select,textarea,button{font:inherit;padding:8px 11px;border-radius:7px;max-width:100%;min-width:0;color:inherit;background:white;border:1px solid var(--dc-border-strong)}
textarea{resize:vertical}
p{color:var(--dc-text-2);font-size:13px}
[role=alert]{color:var(--dc-danger)}
button{justify-self:start;background:var(--dc-primary);border:0;color:white;cursor:pointer}
button:disabled{opacity:.5;cursor:default}
</style>
