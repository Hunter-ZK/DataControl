<script setup lang="ts">
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {ClipboardList, ChevronDown} from 'lucide-vue-next'
import {containsSensitiveInput, metadataWarning} from '@/utils/metadataInput'

// No model bindings or events to the portal. An Excel round-trip temporarily
// hides the form while its original department and codebook are reauthorized.
const props=defineProps<{book?:{departmentId:string; department:string; key:string}; verifying:boolean}>()
const opened=ref(false), draft=ref(''), batch=ref(''), previous=ref(''), compare=ref(false)
const identity=computed(()=>props.book?JSON.stringify([props.book.departmentId,props.book.key]):'')
let owner=''
function clear(){
  draft.value=batch.value=previous.value=''
  compare.value=false
}
watch([identity,()=>props.verifying],([id,verifying])=>{
  if(!id && verifying)return
  if(id!==owner){clear();opened.value=false;owner=id}
},{immediate:true})
onBeforeUnmount(clear)

function parse(source:string){
  const rows=new Map<string,string>()
  let duplicates=0
  function invalid(error:string){return {error,duplicates:0,rows:new Map<string,string>()}}
  if(source.length>80000)return invalid('粘贴内容过长，请拆分核对。')
  if(containsSensitiveInput(source))return invalid(metadataWarning)
  let count=0
  for(const [i,text] of source.split(/\r\n?|\n/).entries()){
    if(!text.trim())continue
    const pair=text.split('\t').map(value=>value.trim())
    const [code,name]=pair
    if(pair.length!==2 || !code || !name)return invalid('第 '+(i+1)+' 行需要两列非空文本，请从 Excel 复制编码和含义。')
    if(!count && /^(编码|代码|码值)$/.test(code) && /^(含义|名称|中文名称|码值名称)$/.test(name))continue
    if(++count>500)return invalid('最多核对 500 行，请拆分码表。')
    if(code.length>64 || name.length>128)return invalid('第 '+(i+1)+' 行超长。编码限 64 字，含义限 128 字。')
    if(rows.has(code)){
      if(rows.get(code)!==name)return invalid('第 '+(i+1)+' 行存在同码异义，请先统一同一编码的含义。')
      duplicates++
    }
    rows.set(code,name)
  }
  if(source.trim() && !rows.size)return invalid('请在表头下粘贴码值。')
  return {rows,error:'',duplicates}
}
const current=computed(()=>parse(draft.value)), prior=computed(()=>parse(previous.value))
const queries=computed(()=>[...new Set(batch.value.split(/[,，、;；\n\t]/).map(v=>v.trim()).filter(Boolean))])
const warning=computed(()=>containsSensitiveInput(batch.value)?metadataWarning:
  queries.value.length>50 || batch.value.length>8000?'请分批输入，每批最多 50 项。':'')
const checks=computed(()=>warning.value ? [] : queries.value.map(input=>({
  input,matches:[...current.value.rows].filter(([code,name])=>input===code || input===name),
})))
const changes=computed(()=>{
  const before=prior.value.rows, after=current.value.rows
  if(!before.size || !after.size)return []
  return [...new Set([...before.keys(),...after.keys()])].filter(code=>before.get(code)!==after.get(code))
    .map(code=>({code,from:before.get(code),to:after.get(code),
      kind:!before.has(code)?'新增':!after.has(code)?'移除':'改义'}))
})
function close(){clear();opened.value=false}
</script>
<template>
  <section v-if="book && !verifying" class="temp dc-card" aria-label="临时码表核对">
    <button class="toggle" :aria-expanded="opened" @click="opened?close():opened=true">
      <ClipboardList :size="16"/>临时核对 Excel 码表
      <small>{{book.department}} · {{book.key}}</small>
      <ChevronDown :size="15" :class="{up:opened}"/>
    </button>
    <template v-if="opened">
      <p>仅在本页核对你粘贴的元数据，不上传、不保存，不作为审核依据。收起、切换码表或失去权限后清空。</p>
      <p>从 Excel 复制编码和含义两列，最多 500 行。保留文本前导零，区分大小写。请勿粘贴业务明细或凭据。</p>
      <div class="inputs">
        <label>本次码表
          <textarea v-model="draft" autocomplete="off" spellcheck="false" rows="4" aria-label="本次临时码表" placeholder="每行一个编码和含义，列间用制表符分隔"/>
          <span v-if="current.error" role="alert">{{current.error}}</span>
          <span v-else-if="current.rows.size">已识别 {{current.rows.size}} 个编码，合并 {{current.duplicates}} 个重复项</span>
        </label>
        <label>待核对的编码或含义
          <textarea v-model="batch" autocomplete="off" spellcheck="false" rows="4" aria-label="临时字典待核对项" placeholder="逐行输入或用逗号分隔，精确核对，最多 50 项"/>
          <span v-if="warning" role="alert">{{warning}}</span>
        </label>
      </div>
      <div v-if="current.rows.size && checks.length" aria-live="polite">
        <p>临时核对 {{checks.length}} 项 · 未匹配 {{checks.filter(c=>!c.matches.length).length}} 项 · 多项匹配 {{checks.filter(c=>c.matches.length>1).length}} 项</p>
        <ul><li v-for="row in checks" :key="row.input" :class="{warn:row.matches.length!==1}">
          <code>{{row.input}}</code><span>{{row.matches.map(pair=>pair.join(' · ')).join(' / ') || '临时码表未匹配'}}</span>
        </li></ul>
      </div>
      <footer>
        <label><input v-model="compare" type="checkbox" @change="previous=''">对比旧版码表</label>
        <button @click="clear">清空临时内容</button>
      </footer>
      <template v-if="compare">
        <textarea v-model="previous" autocomplete="off" spellcheck="false" rows="3" aria-label="旧版临时码表" placeholder="粘贴旧版编码和含义两列"/>
        <p v-if="prior.error" role="alert">{{prior.error}}</p>
        <template v-else-if="current.rows.size && prior.rows.size">
          <p>按编码逐项比较两份粘贴内容，共 {{changes.length}} 项差异。未出现的编码仅表示本次清单未收录。</p>
          <ul><li v-for="row in changes" :key="row.code">
            <code>{{row.code}}</code><b>{{row.kind}}</b><span>{{row.from||'未收录'}} → {{row.to||'未收录'}}</span>
          </li></ul>
        </template>
      </template>
    </template>
  </section>
</template>
<style scoped>
.temp{margin-top:12px;padding:12px 17px;font-size:13px;color:var(--dc-text-2);border-left:3px solid #d6a449}
.toggle,footer,li{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.toggle{font-weight:600;width:100%}
small{margin-right:auto;font-size:13px;color:var(--dc-text-2);font-weight:400}
.up{transform:rotate(180deg)}
button{font:inherit;cursor:pointer;background:none;border:0;padding:0;color:var(--dc-primary-strong)}
p,footer{margin:10px 0 0}
footer{justify-content:space-between}
.inputs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:12px;margin-top:10px}
textarea{box-sizing:border-box;padding:9px;display:block;resize:vertical;width:100%;background:white;color:var(--dc-text);font:inherit;border:1px solid var(--dc-border-strong);border-radius:7px;margin:6px 0}
ul{max-height:205px;overflow:auto;list-style:none;padding:0;margin:7px 0}
li{padding:5px 9px;background:#f6f9ff;border-top:1px solid #fff}
code{min-width:70px}
.warn,[role=alert]{color:#945200;background:#fff7e5}
</style>
