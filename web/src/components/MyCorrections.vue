<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError } from 'axios'
import { actions, corrections, labels, states, type State, type Ticket } from '@/api/corrections'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'
const props=defineProps<{reminders?:boolean}>()
const filter=ref<State|''>(props.reminders?'ANSWERED':'')
const rows=ref<Ticket[]>([]), offset=ref(0), next=ref<number|null>(null)
const drafts=ref<Record<string,string>>({})
const message=ref(''), busy=ref(false)
let generation=0
function stamp(value:string){return new Date(value).toLocaleString('zh-CN',{hour12:false})}
async function load(start=0,notice=''){
  const n=++generation
  rows.value=[]
  next.value=null
  message.value=notice
  busy.value=true
  try{
    const page=await corrections.mine(filter.value,start)
    if(n!==generation)return
    rows.value=page.data
    offset.value=start
    next.value=page.nextOffset
  }catch{
    if(n===generation){
      drafts.value={}
      message.value='暂时无法核对纠错记录，请重新加载。'
    }
  }finally{if(n===generation)busy.value=false}
}
async function act(row:Ticket,action:'close'|'reopen'){
  if(busy.value || row.status!=='ANSWERED')return
  const note=action==='reopen'?drafts.value[row.id]?.trim()||'':''
  if(action==='reopen' && !note){message.value='请填写异议说明。';return}
  if(containsSensitiveInput(note)){message.value=metadataWarning;return}
  const token=++generation
  busy.value=true
  try{
    const result=await corrections.decide(row,action,note)
    if(token!==generation)return
    if(result?.id!==row.id || result.revision<=row.revision)throw Error()
    delete drafts.value[row.id]
    await load(0,action==='close'?'已关闭纠错工单。':'已向维护员反馈异议。')
  }catch(error){
    if(token===generation)await load(0,isAxiosError(error)&&error.response?.status===409
      ?'这条记录有更新，请查看最新处理情况。':'未能确认操作结果，已重新核对工单。')
  }
}
onMounted(()=>void load())
usePageRecheck(()=>load(offset.value))
onBeforeUnmount(()=>{generation++})
</script>
<template>
  <section v-if="!reminders || rows.length || message" class="dc-card corrections">
    <header>
      <h2>{{reminders?'纠错答复待确认':'我的纠错'}}</h2>
      <select v-if="!reminders" v-model="filter" aria-label="纠错状态" :disabled="busy" @change="load()">
        <option value="">全部状态</option><option v-for="(label,key) in states" :key="key" :value="key">{{label}}</option>
      </select>
      <button :disabled="busy" @click="load()">刷新</button>
    </header>
    <p role="status" v-if="message || busy">{{busy?'正在核对纠错记录…':message}}</p>
    <p v-else-if="!rows.length">暂无可见记录。可在表、字段、血缘、指标、标准或码表详情中提交纠错。</p>
    <details v-for="row in rows" :key="row.id">
      <summary><span class="state" :class="{answered:row.status==='ANSWERED'}">{{states[row.status]}}</span>
        {{labels[row.kind]}} · {{row.label}} · {{row.attribute}}
        <small>{{row.departmentName}} · {{stamp(row.updatedAt)}}</small></summary>
      <p><b>问题</b>　{{row.description}}</p><p><b>建议</b>　{{row.proposal}}</p>
      <ol>
        <li v-for="(event,i) in row.events" :key="i">
          <small>{{stamp(event.at)}}　{{actions[event.action]}}</small> {{event.note}}
        </li>
      </ol>
      <div v-if="row.status==='ANSWERED'" class="actions">
        <button class="primary" :disabled="busy" @click="act(row,'close')">确认关闭</button>
        <input v-model="drafts[row.id]" aria-label="异议说明" placeholder="如有异议，请说明仍需核对的内容" maxlength="1000"/>
        <button :disabled="busy||!drafts[row.id]?.trim()" @click="act(row,'reopen')">提出异议</button>
      </div>
    </details>
    <footer v-if="offset || next!==null">
      <button :disabled="busy||!offset" @click="load(offset-10)">上一页</button>
      第 {{offset/10+1}} 页
      <button :disabled="busy||next===null" @click="load(next??0)">下一页</button>
    </footer>
  </section>
</template>
<style scoped>
.corrections{padding:20px;margin-top:16px;font-size:14px;line-height:1.7;overflow-wrap:anywhere;color:var(--dc-text)}
header,.actions,footer{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
h2{font-size:16px;margin:0 auto 0 0}
button,select,input{background:white;color:var(--dc-primary-strong);font:inherit;border:1px solid var(--dc-border-strong);border-radius:7px;padding:4px 10px;cursor:pointer}
input{min-width:160px;flex:1;color:var(--dc-text);cursor:text}
button:disabled{opacity:.45;cursor:default}
button.primary{background:var(--dc-primary);color:white}
summary{cursor:pointer}
details{margin-top:12px;padding-top:12px;border-top:1px solid var(--dc-border)}
p,li{margin:6px 0;white-space:pre-line}
small,p{color:var(--dc-text-2)}small{margin-right:8px}summary small{margin-left:8px}
.state{display:inline-block;background:var(--dc-surface-soft);border-radius:6px;padding:2px 8px;font-size:12px;margin-right:6px}
.answered{background:var(--dc-primary-soft);color:var(--dc-primary-strong)}
footer{margin-top:14px;justify-content:flex-end}
</style>
