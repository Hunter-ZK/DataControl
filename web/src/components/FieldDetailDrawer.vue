<script setup lang="ts">
import {computed,onBeforeUnmount,ref} from 'vue'
import { Check, Copy, GitBranch, X } from 'lucide-vue-next'
import { fieldKind,kindLabels,usageLabels } from '@/utils/fieldUsage'
import type { ScopedColumn,ScopedDatasetDetail } from '@/api/client'
import AssetOperationBar from './AssetOperationBar.vue'
import CorrectionForm from './CorrectionForm.vue'
import FieldFacts from './FieldFacts.vue'
import '@/styles/fieldDrawer.css'

const props=defineProps<{row:ScopedDatasetDetail;column:ScopedColumn;readOnly?:boolean;validate?:()=>Promise<boolean>}>()
const emit=defineEmits<{close:[];operation:[op:string];jump:[id:string]}>()
const actions=ref<InstanceType<typeof AssetOperationBar>>()
const kind=computed(()=>fieldKind(props.column))
const badges=computed(()=>usageLabels(props.column))
const copied=ref(false)
let timer:ReturnType<typeof setTimeout>|undefined
function markCopied(){
  copied.value=true
  clearTimeout(timer)
  timer=setTimeout(()=>copied.value=false,1600)
}
onBeforeUnmount(()=>clearTimeout(timer))
</script>
<template>
  <section class="field-profile" :data-kind="kind">
    <header class="field-heading shrink-0 border-b border-slate-200/80 px-5 py-4">
      <div class="flex items-start justify-between gap-3">
        <div class="min-w-0 flex-1">
          <div class="flex flex-wrap items-center gap-2">
            <h2 id="field-drawer-title" class="font-mono text-[17px] font-semibold text-slate-900 break-all">{{column.columnName}}</h2>
            <span class="kind-badge inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11.5px] font-semibold border"><span class="kind-dot h-1.5 w-1.5 rounded-full"/>{{kindLabels[kind]}}</span>
          </div>
          <div class="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[13px] text-slate-600">
            <span class="font-medium text-slate-800">{{column.cnName||'未登记中文名'}}</span>
            <span class="text-slate-300">·</span><span class="font-mono text-[12px] text-slate-500">{{column.dataType}}</span>
            <template v-if="column.unit"><span class="text-slate-300">·</span><span class="text-[12px] text-slate-600">单位：{{column.unit}}</span></template>
          </div>
          <div v-if="badges.length" class="mt-2 flex flex-wrap gap-1.5"><span v-for="badge in badges" :key="String(badge)" class="rounded border border-slate-200 bg-white/90 px-2 py-0.5 text-[11px] font-medium text-slate-700">{{badge}}</span></div>
        </div>
        <button class="close-field flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-500 hover:bg-white/80 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-blue-600" @click="emit('close')" aria-label="关闭字段详情抽屉"><X class="h-4.5 w-4.5"/></button>
      </div>
      <div class="field-commands mt-3 flex flex-wrap items-center gap-2">
        <button @click="actions?.execute('copy')" class="inline-flex h-7 items-center gap-1.5 rounded-md border border-slate-200/90 bg-white px-2.5 text-[12px] font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-blue-600">
          <Check v-if="copied" class="h-3.5 w-3.5 text-emerald-600"/><Copy v-else class="h-3.5 w-3.5 text-slate-400"/>{{copied?'已复制':'复制字段名'}}
        </button>
        <button @click="actions?.execute('lineage')" class="inline-flex h-7 items-center gap-1.5 rounded-md border border-slate-200/90 bg-white px-2.5 text-[12px] font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-blue-600"><GitBranch class="h-3.5 w-3.5 text-slate-400"/>在血缘中追踪</button>
        <span v-if="column.standardNo" class="ml-auto font-mono text-[11px] text-slate-400">标准号 {{column.standardNo}}</span>
      </div>
    </header>
    <FieldFacts :row="row" :column="column" :validate="validate" :read-only="readOnly" @jump="emit('jump',$event)">
      <slot/>
      <div class="field-extras">
        <CorrectionForm v-if="!readOnly" :name="row.tableName+'.'+column.columnName" :target="{kind:'field',targetId:column.assetId}"/>
        <AssetOperationBar ref="actions" kind="COLUMN" :asset="column" scoped secondary-only :validate="validate"
          :read-only="readOnly" @operation="emit('operation',$event)" @copied="markCopied"/>
      </div>
    </FieldFacts>
  </section>
</template>
