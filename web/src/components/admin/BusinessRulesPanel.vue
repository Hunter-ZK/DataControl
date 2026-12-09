<template>
  <section class="rule-panel">
    <header class="section-head"><div><h2>业务规则管理</h2><p>维护统计口径与业务约束。发布新版本前，旧发布版本保持有效。</p></div><button :disabled="busy" class="primary" @click="startNew">新建规则</button></header>
    <div class="filters"><input v-model="keyword" placeholder="规则编码、名称或内容" @keydown.enter="search"/><select v-model="filter" @change="search"><option value="">全部最新版本状态</option><option v-for="(label,key) in statuses" :key="key" :value="key">{{label}}</option></select><button :disabled="busy" @click="search">查询</button></div>
    <p v-if="error" role="alert" class="error">{{error}}</p>
    <div class="rule-layout">
      <aside class="panel">
        <header class="list-head"><b>规则列表</b><small>{{total}} 条</small></header>
        <p v-if="!items.length" class="empty">暂无符合条件的规则</p>
        <button v-for="item in items" :key="item.id" class="rule-row" :class="{selected:current?.ruleCode===item.ruleCode}" :disabled="busy" @click="open(item.ruleCode)">
          <span><b>{{item.ruleName}}</b><small>{{statuses[item.status] || item.status}}</small></span><code>{{item.ruleCode}} · v{{item.version}}</code>
        </button>
        <div class="pager"><button :disabled="busy||offset===0" @click="page(-1)">上一页</button><small>{{total ? offset+1 : 0}} – {{Math.min(offset+50,total)}} / {{total}}</small><button :disabled="busy||offset+50>=total" @click="page(1)">下一页</button></div>
      </aside>
      <section class="panel editor">
        <header class="section-head"><div><h3>{{current ? current.ruleName : '新建业务规则'}}</h3><p v-if="current">{{current.ruleCode}} · v{{current.version}} · {{statuses[current.status]}}</p></div><span v-if="current && current.version!==latestVersion" class="status">历史版本 · 只读</span></header>
        <fieldset :disabled="busy || !editable">
          <div class="form">
            <label>规则编码<input v-model="code" :disabled="!!current" placeholder="RULE_DEMO_001"/></label>
            <label>规则类型<select v-model="form.rule_type"><option v-if="!kinds[form.rule_type]" :value="form.rule_type">{{form.rule_type}}</option><option v-for="(label,key) in kinds" :key="key" :value="key">{{label}}</option></select></label>
            <label class="wide">规则名称<input v-model="form.rule_name"/></label>
            <label class="wide">规则内容<textarea v-model="form.content" rows="5"/></label>
            <label>检索关键词<input v-model="form.keywords" placeholder="贷款余额、统计期"/></label>
            <label>责任部门<input v-model="form.owner_dept"/></label>
            <label class="wide">适用范围<input v-model="form.scope_desc"/></label>
            <label class="wide">来源依据<input v-model="form.source_ref"/></label>
          </div>
          <div class="links">
            <b>关联元数据资产</b><small>选择现有资产，不填写业务明细。</small>
            <div class="filters"><input v-model="assetQuery" placeholder="表、字段、指标、码表等" @keydown.enter.prevent="findAssets"/><button @click="findAssets">检索资产</button></div>
            <div v-if="assetResults.length" class="asset-results"><button v-for="item in assetResults" :key="item.assetType+item.assetId" @click="addLink(item)"><b>{{item.title}}</b><small>{{item.assetType}} · {{item.technicalName}}</small></button></div>
            <div class="chips"><span v-for="(link,i) in form.links" :key="link.asset_type+link.asset_id">{{link.asset_type}} · {{link.asset_id}} <button v-if="editable" :aria-label="'移除关联 '+link.asset_id" @click="form.links.splice(i,1)">×</button></span></div>
          </div>
        </fieldset>
        <label v-if="current?.status==='PENDING_REVIEW' && current.version===latestVersion">审核说明<textarea v-model="note" rows="3" placeholder="至少10个字符，说明核验依据"/></label>
        <p v-if="current?.reviewNote" class="notice">审核记录：{{current.reviewNote}}</p>
        <div class="actions">
          <button v-if="editable" :disabled="busy" class="primary" @click="save">保存草稿</button>
          <button v-if="current?.status==='DRAFT' && current.version===latestVersion" :disabled="busy || dirty" @click="transition('submit')">提交审核</button>
          <template v-if="current?.status==='PENDING_REVIEW' && current.version===latestVersion"><button :disabled="busy||note.trim().length<10" class="primary" @click="transition('approve')">审核通过</button><button :disabled="busy||note.trim().length<10" @click="transition('reject')">审核驳回</button></template>
          <button v-if="current?.status==='APPROVED' && current.version===latestVersion" :disabled="busy" class="primary" @click="transition('publish')">正式发布</button>
          <button v-if="current && current.version===latestVersion && ['PUBLISHED','REJECTED','SUPERSEDED'].includes(current.status)" :disabled="busy" @click="transition('draft')">创建新版本</button>
        </div>
        <p v-if="dirty && current" class="notice">内容尚未保存，保存后才能送审。</p>
        <div v-if="versions.length" class="history"><b>版本记录</b><button v-for="v in versions" :key="v.id" :class="{selected:current?.id===v.id}" :disabled="busy" @click="chooseVersion(v)">v{{v.version}} · {{statuses[v.status]}} <small>{{v.publishedAt || ''}}</small></button></div>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import axios from 'axios'
import { assetApi, businessRuleApi, type BusinessRule, type RuleInput, type SearchItem } from '@/api/client'

const statuses: Record<string,string> = {DRAFT:'草稿',PENDING_REVIEW:'待审核',APPROVED:'审核通过',REJECTED:'审核驳回',PUBLISHED:'已发布',SUPERSEDED:'已替代'}
const kinds: Record<string,string> = {GENERAL:'通用规则',DEFINITION:'业务定义',FILTER:'过滤条件',TIME:'时间规则',AGGREGATION:'汇总规则',DIMENSION:'维度规则',CLASSIFICATION:'分类规则',JOIN:'关联说明',DATA_QUALITY:'质量规则'}
const blank = ():RuleInput => ({rule_name:'',rule_type:'GENERAL',content:'',keywords:'',scope_desc:'',source_ref:'',owner_dept:'',links:[]})
const form = reactive<RuleInput>(blank())
const items=ref<BusinessRule[]>([]), versions=ref<BusinessRule[]>([]), current=ref<BusinessRule|null>(null)
const latestVersion=ref(0), total=ref(0), offset=ref(0)
const keyword=ref(''), filter=ref(''), code=ref(''), note=ref(''), error=ref(''), busy=ref(false)
const assetQuery=ref(''), assetResults=ref<SearchItem[]>([])
const saved=ref('')
const editable=computed(()=>!current.value || (current.value.status==='DRAFT' && current.value.version===latestVersion.value))
const dirty=computed(()=>JSON.stringify(form)!==saved.value)
function message(e:unknown) {
  if(axios.isAxiosError(e) && typeof e.response?.data?.detail==='string')return e.response.data.detail
  return e instanceof Error?e.message:'请求失败'
}
async function run(fn:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';try{await fn()}catch(e){error.value=message(e)}finally{busy.value=false}}
async function load(){const r=await businessRuleApi.list({keyword:keyword.value||undefined,status:filter.value||undefined,offset:offset.value,limit:50});items.value=r.items;total.value=r.total}
function search(){offset.value=0;void run(load)}
function page(delta:number){offset.value=Math.max(0,offset.value+delta*50);void run(load)}
function show(v:BusinessRule){current.value=v;code.value=v.ruleCode;note.value='';assetResults.value=[];Object.assign(form,{rule_name:v.ruleName,rule_type:v.ruleType,content:v.content,keywords:v.keywords,scope_desc:v.scope,source_ref:v.sourceRef||'',owner_dept:v.ownerDept||'',links:v.links.map(x=>({asset_type:x.assetType,asset_id:x.assetId}))});saved.value=JSON.stringify(form)}
async function refresh(code:string){const r=await businessRuleApi.detail(code);versions.value=r.versions;latestVersion.value=r.latestVersion;const v=r.versions[0];if(v)show(v)}
function mayDiscard(){return !dirty.value || window.confirm("当前草稿尚未保存，确认放弃修改？")}
function open(code:string){if(mayDiscard())void run(()=>refresh(code))}
function chooseVersion(v:BusinessRule){if(mayDiscard())show(v)}
function startNew(){if(saved.value && !mayDiscard())return;current.value=null;versions.value=[];latestVersion.value=0;code.value='';note.value='';assetResults.value=[];Object.assign(form,blank());saved.value=JSON.stringify(form)}
function findAssets(){if(!assetQuery.value.trim())return;void run(async()=>{assetResults.value=(await assetApi.search(assetQuery.value,{mode:'smart',limit:10})).items.filter(x=>['TABLE','COLUMN','METRIC','CODE_TABLE','STANDARD','WORD_ROOT','STAT_SYSTEM'].includes(x.assetType))})}
function addLink(item:SearchItem){if(!editable.value)return;if(form.links.length>=20){error.value='单个版本最多关联20个资产';return}if(!form.links.some(x=>x.asset_type===item.assetType&&x.asset_id===item.assetId))form.links.push({asset_type:item.assetType,asset_id:item.assetId})}
function save(){void run(async()=>{const body={...form};const v=current.value?await businessRuleApi.save(current.value.ruleCode,{...body,expected_version:current.value.version,expected_row_revision:current.value.rowRevision}):await businessRuleApi.create({...body,rule_code:code.value.trim()});await refresh(v.ruleCode);await load()})}
function transition(action:'submit'|'approve'|'reject'|'publish'|'draft'){const v=current.value;if(!v)return;void run(async()=>{if(action==='submit')await businessRuleApi.submit(v.ruleCode,v.version,v.rowRevision);else if(action==='publish')await businessRuleApi.publish(v.ruleCode,v.version,v.rowRevision);else if(action==='draft')await businessRuleApi.draft(v.ruleCode);else await businessRuleApi.review(v.ruleCode,v.version,action==='approve'?'APPROVE':'REJECT',note.value.trim(),v.rowRevision);await refresh(v.ruleCode);await load()})}
onMounted(()=>{startNew();void run(load)})
</script>

<style scoped>
.rule-panel{display:grid;gap:14px;color:#385274}.section-head,.list-head{display:flex;justify-content:space-between;align-items:center;gap:12px}.section-head h2,.section-head h3{margin:0;color:#203d66;font-size:17px}.section-head p,.links small{margin:5px 0 0;color:#7488a4;font-size:12px}.filters,.actions,.pager,.chips{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.filters input{flex:1;min-width:160px}.rule-panel button,.rule-panel input,.rule-panel select,.rule-panel textarea{border:1px solid #d8e4f4;background:white;color:#385274;border-radius:8px;font:inherit;font-size:12px;padding:9px 10px;box-sizing:border-box}.rule-panel button{cursor:pointer;font-weight:650}.rule-panel button:disabled{opacity:.5;cursor:default}.rule-panel button.primary{background:#2e70d8;border-color:#2c6bd0;color:white}.rule-layout{display:grid;grid-template-columns:minmax(230px,300px) minmax(0,1fr);gap:14px;align-items:start}.panel{border:1px solid #d9e5f6;border-radius:13px;background:white;overflow:hidden;min-width:0}.list-head,.pager{padding:12px}.rule-panel .rule-row{display:grid;gap:7px;width:100%;text-align:left;border:0;border-top:1px solid #edf2fa;border-radius:0;padding:13px}.rule-row span{display:flex;justify-content:space-between;gap:8px}.rule-row small,.rule-row code,.status,.history small{font-size:11px;color:#7488a4}.rule-panel .selected{background:#edf5ff;color:#245fbd}.editor{display:grid;gap:14px;padding:16px}.editor fieldset{border:0;padding:0;margin:0;min-width:0;display:grid;gap:12px}.form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.form .wide{grid-column:1/-1}.editor label{display:grid;gap:5px;font-size:12px;font-weight:650}.editor textarea{resize:vertical;line-height:1.6}.links,.history{display:grid;gap:8px;padding:12px;border:1px solid #e2eaf6;border-radius:8px;background:#f9fbff;font-size:12px}.asset-results{display:grid;gap:5px;max-height:200px;overflow:auto}.asset-results button{text-align:left;display:grid;gap:3px}.chips span{border:1px solid #d8e4f4;background:white;border-radius:6px;padding:4px 7px;font-size:11px}.chips button{border:0;padding:2px 4px}.history button{text-align:left}.empty,.notice,.error{font-size:12px;padding:10px;margin:0}.notice{background:#f4f8fd}.error{color:#a34545;background:#fff5f5}.pager{justify-content:space-between}@media(max-width:900px){.rule-layout{grid-template-columns:1fr}.form{grid-template-columns:1fr}}
</style>
