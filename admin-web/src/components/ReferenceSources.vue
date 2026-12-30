<script setup lang="ts">
import {onBeforeUnmount,ref,watch} from 'vue'
import {isUnavailable,reportError} from '@/api/scopedReports'
import {api,type Source} from '../referenceGovernance'

const props=defineProps<{department:string;kind:'codes'|'definitions';period:string}>()
const emit=defineEmits<{unavailable:[];select:[source:Source]}>()
const isCode=props.kind==='codes'
const opened=ref(false),q=ref(''),offset=ref(0),total=ref(0)
const rows=ref<Source[]>([]),busy=ref(false),error=ref('')
let current:AbortController|undefined
async function search(start=0){
  current?.abort()
  opened.value=true
  error.value=''
  rows.value=[]
  total.value=0
  if(!props.period){error.value='请先填写生效日。';return}
  const signal=(current=new AbortController()).signal
  busy.value=true
  try{
    const page=await api.sources({departmentId:props.department,kind:props.kind,period:props.period,
      q:q.value.trim(),offset:start},signal)
    if(signal.aborted)return
    rows.value=page.data
    offset.value=start
    total.value=page.total
  }catch(cause){
    if(signal.aborted)return
    if(isUnavailable(cause))emit('unavailable')
    else error.value=reportError(cause)
  }finally{if(!signal.aborted)busy.value=false}
}
function close(){
  current?.abort()
  opened.value=busy.value=false
  rows.value=[]
}
watch(()=>props.period,close)
onBeforeUnmount(close)
</script>

<template>
  <div>
    <button type="button" @click="opened?close():search()">{{opened?'收起查询':isCode?'从生效日有效码表中选择':'查找并关联报表表项'}}</button>
    <div v-if="opened" class="picker">
      <p>本部门 · {{period}} 有效的{{isCode?'码表':'报表表项'}}</p>
      <input v-model.trim="q" :placeholder="isCode?'码表编号、名称、码值':'报表编号、表项名或 M01/LOAN'"
        aria-label="筛选关联资料" maxlength="128" @keydown.enter.prevent="search()">
      <button type="button" @click="search()">查找</button>
      <p v-if="error" role="alert">{{error}}</p>
      <p v-else-if="busy">查询中…</p>
      <p v-else-if="!rows.length">没有符合条件的资料，请核对关键词和生效日。</p>
      <button v-for="row in rows" :key="row.code||row.reportCode+'/'+row.itemCode" type="button"
        class="pick" :disabled="row.underReview" @click="emit('select',row);close()">
        {{isCode?row.code:row.reportCode+' / '+row.itemCode+' · '+row.reportName+' '+row.position}}
        · {{row.name}} v{{row.version}} {{row.underReview?'（核定中，暂不可引用）':''}}
      </button>
      <div v-if="total>8">
        <button type="button" :disabled="!offset" @click="search(offset-8)">上一页</button>
        <button type="button" :disabled="offset+8>=total" @click="search(offset+8)">下一页</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.picker{margin-top:8px;border:1px solid #dce5f2;padding:12px;background:#fff;border-radius:8px}
button{padding:5px 8px;cursor:pointer;color:#1858a4;background:white;border:0;text-align:left;font:inherit}
button:hover{background:#edf4ff}
button:disabled{cursor:default;color:#75849c}
.pick{display:block;width:100%;border-bottom:1px solid #e7edf7;line-height:1.5}
input{font:inherit;padding:6px;border:1px solid #c9d5e4;width:min(80%,370px);border-radius:6px}
p{margin:4px 0 8px;color:#425775;font-size:13px}
</style>
