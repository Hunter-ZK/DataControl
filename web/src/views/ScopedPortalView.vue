<template>
  <main class="dc-container dc-page">
    <header class="dc-page-head"><div><span class="dc-eyebrow">DATA ASSET PORTAL</span><h1 class="dc-title">部门授权数据资产</h1><p class="dc-subtitle">仅显示当前身份获准访问的数据集与字段。组织试点暂不开放旧版全局搜索及 Agent。</p></div><el-button @click="logout">退出登录</el-button></header>
    <AccountPasswordForm v-if="mustChange" @changed="changed"/>
    <template v-else>
      <el-alert v-if="error" :title="error" type="error" :closable="false"/>
      <div class="dc-card content">
        <details><summary>我的有效权限</summary><p>以下为当前账户的有效授权；标记“尚未开放”的能力不会被执行。</p><el-table :data="grants"><el-table-column prop="departmentId" label="部门 ID"/><el-table-column prop="permission" label="权限"/><el-table-column label="运行状态"><template #default="{row}">{{row.implemented?'已开放':'尚未开放'}}</template></el-table-column></el-table></details>
        <el-input v-model="q" placeholder="检索授权数据集" @keyup.enter="search"><template #append><el-button @click="search">检索</el-button></template></el-input>
        <el-table :data="rows" v-loading="busy" empty-text="没有授权数据集" @row-click="selectRow">
          <el-table-column prop="bizName" label="业务名称"/><el-table-column prop="tableName" label="表名"/><el-table-column prop="layerCode" label="分层"/>
        </el-table>
        <el-button :disabled="offset===0" @click="page(-50)">上一页</el-button><el-button :disabled="rows.length<50" @click="page(50)">下一页</el-button>
      </div>
      <section v-if="detail" class="dc-card content"><h2>{{detail.bizName}}</h2><p>{{detail.tableName}}</p><p>{{detail.description}}</p><el-table :data="detail.columns"><el-table-column prop="columnName" label="字段"/><el-table-column prop="cnName" label="中文名称"/><el-table-column prop="dataType" label="类型"/><el-table-column prop="description" label="描述"/></el-table><h3>直接关联表（仅授权范围）</h3><p>最多展示 50 条直接血缘；不包含未授权资产或跨越未授权资产的路径。</p><el-table :data="lineage" empty-text="暂无可见直接关联"><el-table-column prop="sourceName" label="来源表"/><el-table-column prop="targetName" label="目标表"/><el-table-column prop="evidence" label="证据状态"/></el-table><h3>已发布业务规则</h3><p>最多展示50条当前发布规则；未发布版本不可见。</p><el-empty v-if="!published.length" description="暂无已发布规则"/><details v-for="rule in published" :key="rule.code"><summary>{{rule.name}} · v{{rule.version}}</summary><p style="white-space:pre-wrap;overflow-wrap:anywhere">{{rule.content}}</p></details></section>
    </template>
  </main>
</template>
<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {useRouter} from 'vue-router'
import {authApi,scopedAssetApi,type ScopedDataset,type ScopedDatasetDetail,type ScopedLineage,scopedKnowledgeApi,type ScopedPublishedRule} from '@/api/client'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'
const router=useRouter(),q=ref(''),offset=ref(0),rows=ref<ScopedDataset[]>([]),detail=ref<ScopedDatasetDetail|null>(null),busy=ref(false),error=ref(''),mustChange=ref(false)
const grants=ref<{departmentId:string|null;permission:string;implemented:boolean}[]>([])
const lineage=ref<ScopedLineage[]>([]),published=ref<ScopedPublishedRule[]>([])
let requestId=0,detailRequestId=0
async function load(){const id=++requestId;++detailRequestId;busy.value=true;error.value='';detail.value=null;lineage.value=[];published.value=[];try{const result=await scopedAssetApi.list(q.value,offset.value);if(id===requestId)rows.value=result}catch{if(id===requestId){rows.value=[];error.value='无法读取授权资产，请确认组织试点和账户权限'}}finally{if(id===requestId)busy.value=false}}
function search(){offset.value=0;void load()}
function page(delta:number){offset.value=Math.max(0,offset.value+delta);void load()}
async function selectRow(row:ScopedDataset){const id=++detailRequestId;detail.value=null;lineage.value=[];published.value=[];error.value='';try{const [asset,edges,knowledge]=await Promise.all([scopedAssetApi.detail(row.assetId),scopedAssetApi.lineage(row.assetId),scopedKnowledgeApi.published(row.assetId)]);if(id===detailRequestId){detail.value=asset;lineage.value=edges;published.value=knowledge}}catch{if(id===detailRequestId)error.value='无权读取该资产或资产已失效'}}
function changed(){++requestId;++detailRequestId;rows.value=[];detail.value=null;lineage.value=[];published.value=[];localStorage.removeItem('datacontrol_token');localStorage.removeItem('datacontrol_user');void router.replace('/login')}
async function logout(){try{await authApi.logout();changed()}catch{error.value='退出未确认，请检查连接'}}
onMounted(async()=>{try{const user=await authApi.me();mustChange.value=!!user.mustChangePassword;if(!mustChange.value){grants.value=(await scopedAssetApi.permissions()).grants;await load()}}catch{void router.replace('/login')}})
</script>
<style scoped>.content{padding:20px;margin:16px 0}.content .el-table{margin:15px 0}</style>
