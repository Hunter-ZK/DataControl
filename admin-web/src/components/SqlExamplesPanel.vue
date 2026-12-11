<template>
  <section class="examples">
    <header><div><h2>SQL 案例管理</h2><p>仅维护人工构造或经批准的参考 SQL。审核时自动识别物理来源表；不执行 SQL。</p></div><button :disabled="busy" class="primary" @click="newItem">新建案例</button></header>
    <div class="filters"><input v-model="query" placeholder="案例标题或编码" @keydown.enter="search"/><button :disabled="busy" @click="search">查询</button></div>
    <p v-if="error" class="error" role="alert">{{error}}</p>
    <div class="layout">
      <aside class="panel"><header><b>SQL 案例</b><small>{{total}} 条</small></header><p v-if="!items.length">暂无案例</p>
        <button v-for="item in items" :key="item.sqlCode" class="item" :class="{selected:current?.sqlCode===item.sqlCode}" :disabled="busy" @click="choose(item)"><b>{{item.title}}</b><small>{{item.sqlCode}} · v{{item.version}} · {{labels[item.reviewStatus] || item.reviewStatus}}</small></button>
        <div class="filters"><button :disabled="busy||offset===0" @click="page(-1)">上一页</button><button :disabled="busy||offset+50>=total" @click="page(1)">下一页</button></div>
      </aside>
      <section class="panel editor">
        <header><b>{{current?'案例详情 · v'+current.version:'新建案例'}}</b><small>{{current?labels[current.reviewStatus]:'待保存'}}</small></header>
        <fieldset :disabled="busy">
          <div class="fields">
            <label>案例编码（必填，英文大写/数字/下划线）<input v-model="code" :disabled="!!current" maxlength="64" placeholder="SQL_DEMO_001"/></label>
            <label>方言<select v-model="form.dialect"><option v-for="d in dialects" :key="d">{{d}}</option></select></label>
            <label class="wide">标题（必填，2–200字符）<input v-model="form.title" maxlength="200"/></label>
            <label class="wide">适用问题（必填，至少4字符）<textarea v-model="form.question" maxlength="1000" rows="2" placeholder="例如：查询指定月份各地区人民币贷款余额"/></label>
            <div class="wide source-picker"><b>已登记元数据表（选择后填入 SQL 编辑区）</b><div class="filters"><input v-model="sourceQuery" placeholder="输入表名或中文名称" @keydown.enter.prevent="findSources(0)"/><button type="button" @click="findSources(0)">查询来源表</button></div><div v-for="s in sources" :key="s.tableName" class="filters"><span>{{s.bizName}} · {{s.tableName}}</span><button type="button" @click="appendSource(s.tableName)">填入表名</button></div><div v-if="sources.length||sourceOffset" class="filters"><button type="button" :disabled="sourceOffset===0" @click="findSources(sourceOffset-50)">上一页</button><button type="button" :disabled="sources.length<50" @click="findSources(sourceOffset+50)">下一页</button></div></div>
            <label class="wide">SQL 内容（单条 SELECT，使用登记的完整表名）<textarea v-model="form.sql_text" class="sql" rows="10" maxlength="20000" spellcheck="false"/></label>
            <label class="wide">说明及适用范围<textarea v-model="form.description" maxlength="4000" rows="3"/></label>
            <label class="wide">关联指标编码（选填，逗号分隔）<input v-model="metricText"/></label>
          </div>
        </fieldset>
        <div v-if="checked && checked.signature===JSON.stringify(payload())" class="notice">来源检查通过：{{checked.tables.join('、')}}（仅静态检查，未执行 SQL）</div>
        <div v-if="current?.tables.length" class="notice">分析关联来源：{{current.tables.join('、')}}</div>
        <div v-if="current?.reviewNote" class="notice">审核记录：{{current.reviewNote}}</div>
        <label v-if="current && ['PENDING','APPROVED'].includes(current.reviewStatus)">审核说明<textarea v-model="note" rows="2" placeholder="至少10个字符，确认字段、统计口径、适用范围"/></label>
        <div class="filters">
          <button :disabled="busy" @click="checkSources">检查 SQL 来源</button><button :disabled="busy" class="primary" @click="save">{{current?'保存新版本（重新审核）':'保存待审核案例'}}</button>
          <template v-if="current?.reviewStatus==='PENDING'"><button :disabled="busy||dirty||note.trim().length<10" @click="review('APPROVE')">审核通过</button><button :disabled="busy||dirty||note.trim().length<10" @click="review('REJECT')">审核驳回</button></template>
          <button v-if="current?.reviewStatus==='APPROVED'" :disabled="busy||dirty||note.trim().length<10" @click="review('INVALIDATE')">标记失效</button>
        </div>
        <p class="notice">审核通过仅允许作为参考。SQL、关联元数据变化后不再向 Agent 提供旧审核案例；修改保存会重置审核。当前不保存 SQL 内容的历史版本快照。</p>
      </section>
    </div>
  </section>
</template>
<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { sqlExampleError } from '@/api/sqlExampleError'
import { sqlExampleApi, type SqlExample, type SqlExampleInput } from '@/api/client'
const labels:Record<string,string>={PENDING:'待审核',APPROVED:'已审核',REJECTED:'已驳回',INVALIDATED:'已失效'}
const dialects=['maxcompute','hive','spark','postgres','mysql','duckdb']
const blank=():SqlExampleInput=>({title:'',question:'',sql_text:'',dialect:'maxcompute',description:'',metric_codes:[]})
const form=reactive(blank()), current=ref<SqlExample|null>(null), items=ref<SqlExample[]>([])
const query=ref(''),code=ref(''),metricText=ref(''),note=ref(''),error=ref(''),busy=ref(false),total=ref(0),offset=ref(0),saved=ref('')
const payload=()=>({...form,metric_codes:[...new Set(metricText.value.split(/[,，;\s]+/).filter(Boolean))]})
const sources=ref<{tableName:string;bizName:string}[]>([]),sourceQuery=ref(''),sourceOffset=ref(0),checked=ref<{signature:string;tables:string[]}|null>(null)
function findSources(o:number){void run(async()=>{sourceOffset.value=Math.max(0,o);sources.value=await sqlExampleApi.sources(sourceQuery.value.trim(),sourceOffset.value)})}
function appendSource(name:string){form.sql_text=form.sql_text.trim()?form.sql_text+' '+name:'SELECT * FROM '+name}
function validateForm(requireCode:boolean){
  if(requireCode&&!/^[A-Z][A-Z0-9_]{1,63}$/.test(code.value.trim()))throw Error('案例编码必填：2–64字符，以大写字母开头，只允许大写字母、数字和下划线。')
  if(form.title.trim().length<2)throw Error('标题至少2字符。')
  if(form.question.trim().length<4)throw Error('适用问题至少4字符，请填写案例解决的业务问题。')
  if(form.sql_text.trim().length<8)throw Error('SQL 内容至少8字符。')
  if(payload().metric_codes.length>20)throw Error('关联指标最多20个。')
}
function checkSources(){void run(async()=>{validateForm(false);const data=payload();const r=await sqlExampleApi.check(data);checked.value={signature:JSON.stringify(data),tables:r.tables}})}
const dirty=computed(()=>JSON.stringify(payload())!==saved.value)
function discard(){return !dirty.value||window.confirm('当前内容未保存，确认放弃修改？')}
async function run(fn:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';try{await fn()}catch(e){error.value=sqlExampleError(e)}finally{busy.value=false}}
function show(v:SqlExample){current.value=v;code.value=v.sqlCode;Object.assign(form,{title:v.title,question:v.question,sql_text:v.sqlText,dialect:v.dialect,description:v.description,metric_codes:v.metricCodes});metricText.value=v.metricCodes.join(',');note.value='';saved.value=JSON.stringify(payload())}
function choose(v:SqlExample){if(discard())show(v)}
function newItem(){if(saved.value&&!discard())return;current.value=null;code.value='';metricText.value='';note.value='';Object.assign(form,blank());saved.value=JSON.stringify(payload())}
async function load(){const result=await sqlExampleApi.list(query.value,offset.value);items.value=result.items;total.value=result.total}
function search(){offset.value=0;void run(load)}
function page(d:number){offset.value=Math.max(0,offset.value+d*50);void run(load)}
function save(){void run(async()=>{validateForm(!current.value);const data=payload();const v=current.value?await sqlExampleApi.save(current.value.sqlCode,{...data,expected_version:current.value.version,expected_row_revision:current.value.rowRevision}):await sqlExampleApi.create({...data,sql_code:code.value.trim()});show(v);await load()})}
function review(decision:'APPROVE'|'REJECT'|'INVALIDATE'){const v=current.value;if(!v||dirty.value)return;void run(async()=>{show(await sqlExampleApi.review(v.sqlCode,v.version,decision,note.value.trim(),v.rowRevision));await load()})}
onMounted(()=>{newItem();void run(load)})
</script>
<style scoped>
.source-picker{display:grid;gap:8px;padding:12px;border:1px solid #d9e5f6;border-radius:8px;background:#f7faff;font-size:12px}.source-picker span{overflow-wrap:anywhere;flex:1}

.examples{display:grid;gap:14px;color:#385274}.examples header,.filters{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}.examples h2,.examples p{margin:0}.examples h2{font-size:18px;color:#203d66}.examples header p,.examples small{font-size:12px;color:#7488a4}.examples button,.examples input,.examples textarea,.examples select{font:inherit;font-size:12px;border:1px solid #d8e4f4;border-radius:8px;padding:9px;background:white;color:#385274;box-sizing:border-box}.examples button{cursor:pointer}.examples button:disabled{opacity:.5}.examples button.primary{background:#2e70d8;color:white;border-color:#2e70d8}.filters input{flex:1;min-width:160px}.layout{display:grid;grid-template-columns:minmax(220px,300px) minmax(0,1fr);gap:14px;align-items:start}.panel{border:1px solid #d9e5f6;border-radius:12px;background:white;display:grid;gap:10px;padding:14px;min-width:0}.examples .item{display:grid;gap:5px;text-align:left}.examples .selected{background:#edf5ff;color:#245fbd}.editor fieldset{border:0;padding:0;margin:0;min-width:0}.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.wide{grid-column:1/-1}.editor label{display:grid;gap:5px;font-size:12px;font-weight:650}.sql{font:12px/1.6 Consolas,monospace!important}.notice,.error{font-size:12px;background:#f4f8fd;padding:10px!important;border-radius:8px}.error{background:#fff5f5;color:#a34545}@media(max-width:900px){.layout{grid-template-columns:1fr}}
</style>
