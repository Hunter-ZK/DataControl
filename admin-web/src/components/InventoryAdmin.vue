<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError } from 'axios'
import { FolderTree } from 'lucide-vue-next'
import { http } from '@/api/client'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { containsSensitiveInput } from '@/utils/metadataInput'

interface Asset {id:string;tableName:string;bizName:string;catalog:string;status:string;revision:number;at:string|null}
interface Directory {
  departments:{id:string;name:string}[]
  departmentId:string
  catalogs:Record<string,string>
  items:Asset[]
  more:boolean
}
const root='/admin/organization/inventory'
const data=ref<Directory>(), table=ref<Asset>(), form=ref<HTMLElement>(), destination=ref(''), name=ref('')
const q=ref(''), searched=ref(''), offset=ref(0), message=ref(''), error=ref('')
const busy=ref(false), saving=ref(false)
const options=computed(()=>Object.entries(data.value?.catalogs||{}).filter(
  ([k])=>k!==table.value?.catalog&&!k.startsWith('dict_')&&k!=='PILOT'))
const nameError=computed(()=>name.value.trim()&&(!/^[\u4e00-\u9fffa-zA-Z0-9（）()· _-]{2,48}$/.test(name.value.trim())||
  containsSensitiveInput(name.value)))
const ready=computed(()=>!!(destination.value||name.value.trim()&&!nameError.value))
let reading:AbortController|undefined,active=true
async function load(departmentId?:string,start=0,query=q.value,notice=''){
  reading?.abort()
  const request=reading=new AbortController()
  table.value=undefined
  busy.value=true
  error.value=message.value=''
  try{
    const result=(await http.get<{data:Directory}>(root,{params:{departmentId,offset:start,q:query.trim()},signal:request.signal})).data.data
    if(request.signal.aborted)return
    data.value=result
    q.value=searched.value=query.trim()
    offset.value=start
    message.value=notice
  }catch{
    if(!request.signal.aborted){
      data.value=undefined
      error.value='暂时无法读取目录。请检查当前部门的资产读取与维护权限。'
    }
  }finally{
    if(!request.signal.aborted)busy.value=false
  }
}
async function choose(row:Asset){
  table.value=row
  destination.value=name.value=error.value=message.value=''
  await nextTick()
  form.value?.focus()
}
async function save(action:'classify'|'reconcile'){
  if(!data.value||busy.value||saving.value)return
  const departmentId=data.value.departmentId, row=table.value
  if(action==='classify'&&(!row||!ready.value))return
  error.value=message.value=''
  saving.value=true
  try{
    let notice=''
    if(action==='classify'&&row){
      const label=destination.value?data.value.catalogs[destination.value]:name.value.trim()
      await http.post(root+'/classify',{departmentId,datasetId:row.id,previous:row.catalog,revision:row.revision,
        ...destination.value?{destination:destination.value}:{newName:label}})
      notice=row.bizName+' 已转至「'+label+'」，快照已同步登记。'
    }else{
      const result=(await http.post<{data:{checked:number;recorded:number}}>(root+'/reconcile',{departmentId})).data.data
      notice='核对 '+result.checked+' 张表，新增 '+result.recorded+' 份观测记录。'
    }
    if(active)await load(departmentId,offset.value,searched.value,notice)
  }catch(err){
    if(!active)return
    const reason=isAxiosError(err)&&typeof err.response?.data?.detail==='string'?err.response.data.detail:''
    data.value=undefined
    table.value=undefined
    error.value=reason||'未能核实写入结果，请重新读取目录并核对表版本。'
  }finally{saving.value=false}
}
onMounted(()=>void load())
onBeforeUnmount(()=>{active=false;reading?.abort()})
usePageRecheck(()=>{
  if(saving.value)return
  const dept=data.value?.departmentId
  data.value=undefined
  return load(dept,offset.value,searched.value)
})
</script>

<template>
  <div class="management-layout">
    <nav class="manage-rail" aria-label="可维护部门">
      <div class="group">可维护部门</div>
      <button v-for="d in data?.departments" :key="d.id" :aria-pressed="d.id===data?.departmentId"
        :title="d.name" :aria-label="d.name" :disabled="busy||saving" @click="load(d.id,0,'')">
        <FolderTree :size="19"/><span>{{d.name}}</span>
      </button>
      <p>仅列出同时具有资产读取与维护权限的部门。</p>
    </nav>
    <main class="manage-main">
  <section class="dc-card inventory" :aria-busy="busy||saving">
    <h2>目录归类与快照</h2>
    <p>在部门内调整在线表所属业务，保留原有导入来源和变更凭证。核对快照将检查整个部门，仅记录缺少基线或与最近版本不一致的表，无法补推过去的发生日期。</p>
    <div v-if="error" class="warn" role="alert">{{error}} <button @click="load(undefined,0,'')">重新读取</button></div>
    <p v-if="message" role="status" class="ok">{{message}}</p>
    <p v-if="busy" role="status">核对可维护范围…</p>
    <fieldset v-if="data" :disabled="busy||saving">
      <form class="row" @submit.prevent="load(data.departmentId)">
        <strong>{{data.departments.find(d=>d.id===data?.departmentId)?.name}}</strong>
        <input type="search" aria-label="查找数据表" placeholder="表名或业务名称" maxlength="128" v-model="q"/>
        <button>查询</button>
        <button type="button" class="end" @click="save('reconcile')">核对当前快照</button>
      </form>
      <form ref="form" class="editor" v-if="table" tabindex="-1" @submit.prevent="save('classify')">
        <strong>{{table.bizName}} · {{table.tableName}}　{{data.catalogs[table.catalog]}} → {{data.catalogs[destination]||name||'待选择'}}</strong>
        <p>调整后按新目录统计，已核准的元数据规则可能需要重新复核。请勿填写客户信息。</p>
        <div class="row">
          <select aria-label="目标业务目录" v-model="destination" @change="name=''">
            <option value="">新建业务目录</option><option v-for="[k,v] in options" :key="k" :value="k">{{v}}</option>
          </select>
          <input v-if="!destination" v-model="name" required minlength="2" maxlength="48" aria-label="新业务名称" placeholder="例如 小微贷款"/>
          <button :disabled="!ready" class="primary">确认调整</button>
          <button type="button" @click="table=undefined">取消</button>
        </div>
        <p v-if="nameError" role="alert" class="warn">业务目录限 2 至 48 个常规字符，请检查名称及敏感信息。</p>
      </form>
      <div class="scroll">
        <table v-if="data.items.length">
          <thead><tr><th>数据表</th><th>所属业务</th><th>状态</th><th>最近快照（北京时间）</th><th>操作</th></tr></thead>
          <tbody><tr v-for="r in data.items" :key="r.id" :class="{selected:r.id===table?.id}">
            <td>{{r.bizName}}<small>{{r.tableName}}</small></td><td>{{data.catalogs[r.catalog]}}</td>
            <td>{{r.status==='ONLINE'?'在线':'下线'}}</td>
            <td v-if="r.at">版本 {{r.revision}} · {{new Date(r.at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})}}</td>
            <td v-else class="warn">缺基线</td>
            <td><button v-if="r.status==='ONLINE'" @click="choose(r)">调整业务</button><span v-else>只读</span></td>
          </tr></tbody>
        </table>
        <p v-else>本部门没有匹配的数据表。</p>
      </div>
      <footer v-if="offset||data.more" class="row">
        <button :disabled="offset===0" @click="load(data.departmentId,offset-20,searched)">上一页</button>
        第 {{offset/20+1}} 页
        <button :disabled="!data.more" @click="load(data.departmentId,offset+20,searched)">下一页</button>
      </footer>
    </fieldset>
  </section>
    </main>
  </div>
</template>
<style scoped>
.inventory{min-width:0;padding:22px;font-size:14px;border-radius:12px;background:white}
h2{margin:0;font-size:19px}p,small{color:var(--dc-text-2,#52647d);line-height:1.8}small{display:block}
fieldset{border:0;padding:0;margin:0;min-width:0}.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
button,select,input{padding:8px 12px;border:1px solid #c9d8eb;border-radius:7px;color:inherit;font:inherit;background:white;max-width:100%}
button{cursor:pointer;color:#1652ba}button:hover{background:#f4f8ff}.end{margin-left:auto}
button.primary{background:#215cce;color:white}button:disabled{cursor:default;opacity:.6}
.editor,.selected{background:#eef5ff}.editor{padding:16px;margin:15px 0;border-radius:10px;scroll-margin-top:90px}
.scroll{overflow:auto;margin:15px 0}.warn{color:#9d4f05}.ok{color:#0d795e}
table{border-collapse:collapse;width:100%;white-space:nowrap;text-align:left}th,td{border-bottom:1px solid #e5ecf5;padding:10px}
th{background:#f4f7fb}footer{justify-content:flex-end}
</style>
