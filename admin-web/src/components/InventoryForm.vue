<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ContractField, GrainDraft } from '@/api/metadataContracts'
const props=defineProps<{value:GrainDraft;fields:ContractField[];editable?:boolean}>()
const inventory=computed(()=>props.value.inventory||{})
const id=ref('')
const choices=computed(()=>props.fields.filter(f=>props.editable || props.value.fieldInfo?.[f.id]))
const info=computed(()=>props.value.fieldInfo?.[id.value])
function pick(){
  const map=props.value.fieldInfo
  if(props.editable && map && id.value && !Object.prototype.hasOwnProperty.call(map,id.value))map[id.value]={}
}
const values=computed({
  get:()=>info.value?.partitionValues?.join(', ')||'',
  set:(s:string)=>{if(info.value)info.value.partitionValues=s.split(/[，,\s]+/).filter(Boolean)},
})
const labels={business:'主业务名称',office:'指导处室',updateMode:'更新方式',batch:'盘点批次'} as const
const rules={collection:'采集规则',validation:'校验规则',notes:'业务说明',formula:'计算公式',pseudocode:'计算伪代码（文字描述）'} as const
</script>
<template>
  <details class="inventory">
    <summary>盘点信息与字段规则</summary>
    <fieldset :disabled="!editable">
      <label v-for="(label,key) in labels" :key="key">{{label}}<input v-model.trim="inventory[key]" maxlength="160"></label>
      <label>基准日期<input type="date" v-model="inventory.asOf"></label>
      <label>是否公共表<select v-model="inventory.shared"><option :value="null">待确认</option><option :value="true">是</option><option :value="false">否</option></select></label>
      <label>表类型<select v-model="inventory.objectType"><option :value="undefined">待确认</option><option>TABLE</option><option>VIEW</option></select></label>
      <label>盘点状态<select v-model="inventory.status"><option :value="undefined">未登记</option><option v-for="s in ['待采集','待业务补充','待确认','已确认','已停用','采集失败']" :key="s">{{s}}</option></select></label>
    </fieldset>
    <label v-if="choices.length">字段规则 · {{choices.length}} 列
      <select v-model="id" @change="pick"><option value="">选择字段</option>
        <option v-for="f in choices" :key="f.id" :value="f.id">{{f.name}} · {{f.label}}</option>
      </select>
    </label>
    <fieldset v-if="info" :disabled="!editable">
      <label v-for="(label,key) in rules" :key="key">{{label}}<input v-model.trim="info[key]" maxlength="160"></label>
      <label>字段信息状态<select v-model="info.status"><option :value="undefined">未登记</option><option>待补充</option><option>待确认</option><option>已确认</option></select></label>
      <label>可加性<select v-model="info.additive"><option :value="undefined">未登记</option><option>可加</option><option>半可加</option><option>不可加</option></select></label>
      <label>聚合口径<select v-model="info.aggregation" @change="info.weight=null;info.groupBy=null">
        <option :value="null">不聚合</option><option value="sum">求和</option><option value="weighted">正权重加权平均</option><option value="distinct">去重计数</option><option value="count">非空计数</option>
      </select></label>
      <label v-if="info.aggregation==='weighted'">权重字段<select v-model="info.weight" required>
        <option v-for="f in fields" :key="f.id" :value="f.id">{{f.name}}</option>
      </select></label>
      <label v-if="info.aggregation">必要分组（如币种）<select v-model="info.groupBy">
        <option :value="null">无</option><option v-for="f in fields" :key="f.id" :value="f.id">{{f.name}}</option>
      </select></label>
      <label v-if="value.partitionKeys.includes(id)">分区清单（按基准日，逗号分隔）<textarea v-model.lazy="values" rows="3"/></label>
    </fieldset>
  </details>
</template>
<style scoped>
.inventory{padding:12px 0}
fieldset{display:grid;grid-template-columns:repeat(auto-fit,minmax(195px,1fr));border:0;gap:12px;padding:12px 0}
label{display:grid;gap:5px;min-width:0;font-size:13px}
input,select,textarea{border:1px solid var(--dc-border);border-radius:6px;min-width:0;padding:7px;color:inherit;background:white}
:disabled{opacity:1}
</style>
