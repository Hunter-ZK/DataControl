<template>
  <div class="management-layout">
    <nav class="manage-rail" aria-label="组织与权限导航">
      <template v-for="item in tabs" :key="item.key">
        <div v-if="item.group" class="group">{{ item.group }}</div>
        <button type="button" :aria-current="tab===item.key?'page':undefined" :class="{active:tab===item.key}"
          :title="item.label" :aria-label="item.label" :disabled="!detail" @click="tab=item.key">
          <component :is="item.icon" :size="19"/><span>{{item.label}}</span>
        </button>
      </template>
    </nav>
    <main class="org manage-main">
      <div class="heading page-title">
        <div><h1>组织与权限管理</h1><p>按单位维护人员、部门与授权范围，查看管理操作记录。</p></div>
        <div class="org-tools">
          <template v-if="context?.enabled">
            <el-select v-model="tenantId" aria-label="选择单位" placeholder="选择单位" :disabled="busy" @change="loadTenant">
              <el-option v-for="t in context.tenants" :key="t.id" :label="t.name" :value="t.id" />
            </el-select>
            <el-button v-if="context.platform" type="primary" @click="open('tenant')">新增单位</el-button>
            <el-button v-if="context.platform && tenantId" @click="toggleTenant">{{selectedTenant?.status==='ENABLED'?'停用单位':'启用单位'}}</el-button>
          </template>
          <el-button :loading="busy" @click="refresh"><RefreshCw :size="15"/>刷新</el-button>
        </div>
      </div>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <el-alert v-if="context && !context.enabled" type="warning" title="组织试点模式尚未启用" :closable="false"/>
    <template v-if="context?.enabled">
      <template v-if="detail">
        <div v-if="tab==='departments'" class="unit-overview" aria-label="单位概览">
          <button v-for="item in overview" :key="item.key" type="button" class="dc-card stat" @click="tab=item.key">
            <span class="stat-icon"><component :is="item.icon" :size="22"/></span>
            <span><small>{{item.label}}</small><b>{{item.count}}</b></span>
            <ChevronRight :size="16"/>
          </button>
        </div>
        <section class="content dc-card">
          <div class="heading section-heading">
            <div><h2>{{active?.label}}</h2><p>{{active?.hint}}</p></div>
            <el-button v-if="active?.create" type="primary" @click="open(active.create)"><Plus :size="16"/>{{titles[active.create]}}</el-button>
          </div>
          <el-table v-if="tab==='departments'" :data="departments" row-key="id" empty-text="暂无部门，可新增部门后分配用户">
            <el-table-column label="部门名称" min-width="145"><template #default="{row}"><b class="department"><Building2 :size="16"/>{{row.name}}</b></template></el-table-column>
            <el-table-column prop="id" label="部门标识" min-width="140"/>
            <el-table-column prop="users" label="已授权用户" min-width="110"/>
            <el-table-column prop="roles" label="已分配角色" min-width="110"/>
            <el-table-column label="操作" width="100"><template #default="{row}"><el-button link type="primary" @click="editDepartment(row)">重命名</el-button></template></el-table-column>
          </el-table>
          <el-table v-else-if="tab==='users'" :data="detail.users" row-key="id">
            <el-table-column prop="username" label="用户名" min-width="115"/><el-table-column prop="displayName" label="姓名" min-width="100"/>
            <el-table-column label="状态" width="100"><template #default="{row}"><el-tag :type="row.status==='ENABLED'?'success':'info'">{{row.status==='ENABLED'?'启用':'禁用'}}</el-tag></template></el-table-column>
            <el-table-column label="密码" width="110"><template #default="{row}">{{row.mustChangePassword?'待修改':'已设置'}}</template></el-table-column>
            <el-table-column label="操作" min-width="280"><template #default="{row}">
              <el-button link type="primary" @click="editUser(row)">编辑</el-button><el-button link type="primary" @click="open('reset',row.id)">重置密码</el-button>
              <el-button link type="primary" @click="userAction(row.id,'revoke')">撤销会话</el-button>
              <el-button link type="danger" @click="userAction(row.id,row.status==='ENABLED'?'DISABLED':'ENABLED')">{{row.status==='ENABLED'?'禁用':'启用'}}</el-button>
            </template></el-table-column>
          </el-table>
          <el-table v-else-if="tab==='roles'" :data="detail.roles" row-key="code">
            <el-table-column prop="code" label="角色编号" min-width="125"/><el-table-column prop="name" label="角色名称" min-width="110"/><el-table-column label="类型" width="85"><template #default="{row}">{{row.kind==='BUILTIN'?'内置':'自定义'}}</template></el-table-column><el-table-column label="权限" min-width="220"><template #default="{row}"><el-tag v-for="p in row.permissions" :key="p" size="small" class="tag">{{p}}</el-tag></template></el-table-column><el-table-column label="操作" width="140"><template #default="{row}"><template v-if="row.kind==='CUSTOM'"><el-button link type="primary" @click="editRole(row)">编辑</el-button><el-button link type="danger" @click="deleteRole(row.code)">删除</el-button></template></template></el-table-column>
          </el-table>
          <el-table v-else-if="tab==='bindings'" :data="detail.bindings" row-key="id">
            <el-table-column label="用户"><template #default="{row}">{{detail.users.find(u=>u.id===row.userId)?.username||row.userId}}</template></el-table-column>
            <el-table-column prop="roleCode" label="角色"/><el-table-column label="部门"><template #default="{row}">{{detail.departments.find(d=>d.id===row.departmentId)?.name || '单位级'}}</template></el-table-column>
            <el-table-column label="操作" width="100"><template #default="{row}"><el-button link type="danger" @click="unbind(row.id)">撤销</el-button></template></el-table-column>
          </el-table>
          <ContractManager v-else-if="tab==='contracts' && context.contracts" :key="detail.id" :unit="detail"/>
          <AgentPolicyPanel v-else-if="tab==='policy'" :key="detail.id" :unit="detail"/>
          <template v-else-if="tab==='audit'">
            <div class="audit-tools">
              <el-input v-model="auditQuery" :prefix-icon="Search" aria-label="搜索审计记录" placeholder="搜索操作人、时间或对象标识" clearable/>
              <el-select v-model="auditAction" clearable aria-label="操作类型" placeholder="全部操作类型">
                <el-option v-for="actionName in auditActions" :key="actionName" :label="actionName" :value="actionName"/>
              </el-select>
              <span role="status" v-if="!auditBusy">已显示 {{events.length}} / {{auditRows.length}} 条</span>
            </div>
            <el-table :data="events" row-key="id" v-loading="auditBusy" :empty-text="auditRows.length?'没有匹配项，请调整筛选条件':'暂无管理审计记录'">
              <el-table-column label="时间" min-width="175"><template #default="{row}"><time :datetime="row.createdAt" :title="row.createdAt">{{row.createdAt.replace('T',' ').slice(0,19)}}</time></template></el-table-column>
              <el-table-column label="操作人" min-width="130"><template #default="{row}">{{row.actor}} <span class="dc-tech">ID {{row.actorId}}</span></template></el-table-column>
              <el-table-column prop="action" label="操作" min-width="175"/>
              <el-table-column prop="objectId" label="对象标识" min-width="170"/>
            </el-table>
          </template>
          <el-table v-else :data="detail.assetScopes" row-key="datasetId">
            <el-table-column prop="datasetId" label="数据集 ID"/><el-table-column label="归属部门"><template #default="{row}">{{detail.departments.find(d=>d.id===row.departmentId)?.name}}</template></el-table-column>
          </el-table>
        </section>
      </template>
      <div v-else-if="busy||detailBusy" class="dc-card empty" role="status">正在核对单位与管理范围…</div>
      <div v-else-if="!error" class="dc-card empty">{{selectedTenant?.status==='DISABLED'?'此单位已停用，请先启用单位或选择其他单位。':'请选择单位，或由平台管理员创建单位。'}}</div>
    </template>
    <el-dialog v-model="dialog" :title="titles[action]" width="min(520px,95vw)" :close-on-click-modal="false" @closed="clearSecret">
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item v-if="['tenant','department','role','departmentEdit','roleEdit'].includes(action)" label="名称"><el-input v-model="name"/></el-form-item>
        <el-form-item v-if="action==='user'" label="用户名"><el-input v-model="username"/></el-form-item><el-form-item v-if="action==='user'||action==='userEdit'" label="姓名"><el-input v-model="displayName"/></el-form-item>
        <el-form-item v-if="['user','reset'].includes(action)" label="临时密码（至少15字符）"><el-input v-model="password" type="password" show-password autocomplete="new-password"/></el-form-item>
        <template v-if="action==='role'||action==='roleEdit'"><el-form-item label="角色编号"><el-input v-model="code" :disabled="action==='roleEdit'" placeholder="CUSTOM_READ"/></el-form-item><el-form-item label="功能权限"><el-checkbox-group v-model="permissions"><el-checkbox v-for="p in context?.customPermissions||[]" :key="p" :value="p">{{p}}</el-checkbox></el-checkbox-group></el-form-item></template>
        <template v-if="action==='binding'"><el-form-item label="用户"><el-select v-model="userId"><el-option v-for="u in detail?.users||[]" :key="u.id" :label="u.username" :value="u.id"/></el-select></el-form-item><el-form-item label="角色"><el-select v-model="roleCode"><el-option v-for="r in (detail?.roles||[]).filter(x=>context?.platform||x.code!=='UNIT_ADMIN')" :key="r.code" :label="r.name" :value="r.code"/></el-select></el-form-item></template>
        <el-form-item v-if="action==='asset'" label="已有合成数据集 ID"><el-input v-model="datasetId"/></el-form-item>
        <el-form-item v-if="action==='asset'||(action==='binding'&&roleCode!=='UNIT_ADMIN')" label="部门"><el-select v-model="departmentId"><el-option v-for="d in detail?.departments||[]" :key="d.id" :label="d.name" :value="d.id"/></el-select></el-form-item>
        <el-alert v-if="dialogError" :title="dialogError" type="error" :closable="false"/>
        <el-button type="primary" native-type="submit" :loading="busy">确认</el-button>
      </el-form>
    </el-dialog>
  </main>
  </div>
</template>
<script setup lang="ts">
import {computed,onMounted,ref,watch,defineAsyncComponent,type Component} from 'vue'
import { Building2, Users, ScanFace, KeyRound, ShieldCheck, Network, ClipboardList, Database, Search, ChevronRight, RefreshCw, Plus } from 'lucide-vue-next'
import { auditEvents, departmentSummary } from '../management'
import {ElMessage,ElMessageBox} from 'element-plus'
import axios from 'axios'
import AgentPolicyPanel from '../components/AgentPolicyPanel.vue'
import {organizationApi,type OrganizationContext,type OrganizationDetail,type OrganizationAudit} from '@/api/client'
const ContractManager=defineAsyncComponent(()=>import('../components/ContractManager.vue'))
type Action='tenant'|'department'|'user'|'role'|'binding'|'asset'|'reset'|'departmentEdit'|'userEdit'|'roleEdit'
const titles:Record<Action,string>={tenant:'新增单位',department:'新增部门',user:'新增用户',role:'新增自定义角色',binding:'分配角色与部门范围',asset:'分配数据集归属',reset:'重置密码',departmentEdit:'编辑部门',userEdit:'编辑用户',roleEdit:'编辑自定义角色'}
const context=ref<OrganizationContext|null>(null),detail=ref<OrganizationDetail|null>(null),tenantId=ref(''),tab=ref('departments'),busy=ref(false),error=ref(''),dialog=ref(false),dialogError=ref(''),action=ref<Action>('tenant')
const name=ref(''),username=ref(''),displayName=ref(''),password=ref(''),code=ref(''),permissions=ref<string[]>([]),userId=ref<number>(),roleCode=ref(''),departmentId=ref(''),datasetId=ref('')
const selectedTenant=computed(()=>context.value?.tenants.find(t=>t.id===tenantId.value))
const auditRows=ref<OrganizationAudit[]>([])
const emit=defineEmits<{section:[label:string]}>()
type Item={key:string;label:string;icon:Component;hint:string;group?:string;create?:Action}
const tabs=computed<Item[]>(()=>[
  {group:'组织管理',key:'departments',label:'部门管理',icon:Building2,create:'department',hint:'查看部门及其直接授权的用户和角色。单位级授权不计入部门。'},
  {key:'users',label:'用户管理',icon:Users,create:'user',hint:'维护账户、登录状态和会话。重置密码后，用户需重新登录。'},
  {key:'roles',label:'角色管理',icon:ScanFace,create:'role',hint:'核对每个角色的功能权限。仅自定义角色可编辑或删除。'},
  {key:'bindings',label:'授权管理',icon:KeyRound,create:'binding',hint:'为用户分配角色和部门。撤销授权会同时结束该用户的会话。'},
  {group:'权限与治理',key:'policy',label:'Agent 权限与岗位',icon:ShieldCheck,hint:'仅限元数据。岗位指令只调整回答重点，无法扩大访问范围。'},
  ...(context.value?.contracts?[{key:'contracts',label:'粒度与关联',icon:Network,hint:'核对每行的含义、业务键与关联条件。提交后由其他管理员独立复核。'}]:[]),
  ...(context.value?.platform?[{key:'assets',label:'数据集归属',icon:Database,create:'asset' as const,hint:'按数据集标识维护归属部门。'}]:[]),
  {group:'安全审计',key:'audit',label:'管理审计',icon:ClipboardList,hint:'仅在当前单位最近 100 条管理记录中筛选。'},
])
const active=computed(()=>tabs.value.find(t=>t.key===tab.value))
watch(active,row=>emit('section',row?.label||'组织与权限'),{immediate:true})
const departments=computed(()=>detail.value?departmentSummary(detail.value):[])
const overview=computed(()=>[
  {key:'departments',label:'部门',count:departments.value.length,icon:Building2},
  {key:'users',label:'用户账户',count:detail.value?.users.length,icon:Users},
  {key:'roles',label:'角色',count:detail.value?.roles.length,icon:ScanFace},
  {key:'bindings',label:'授权记录',count:detail.value?.bindings.length,icon:KeyRound},
])
const auditQuery=ref(''), auditAction=ref(''), auditBusy=ref(false), detailBusy=ref(false)
const events=computed(()=>auditEvents(auditRows.value,detail.value?.users||[],auditQuery.value,auditAction.value))
const auditActions=computed(()=>[...new Set(auditRows.value.map(row=>row.action))])
function message(e:unknown){const d=axios.isAxiosError(e)?e.response?.data?.detail:undefined;return typeof d==='string'?d:'操作失败，请检查输入及授权'}
function clearSecret(){password.value=''}
function open(a:Action,id?:number){action.value=a;name.value='';username.value='';displayName.value='';clearSecret();code.value='';permissions.value=[];userId.value=id;roleCode.value='';departmentId.value='';datasetId.value='';dialogError.value='';dialog.value=true}
let detailRequest=0, auditRequest=0
function resetAudit(){
  ++auditRequest
  auditBusy.value=false
  auditRows.value=[]
  auditQuery.value=auditAction.value=''
}
async function loadTenant(){
  const id=tenantId.value, request=++detailRequest
  detail.value=null
  resetAudit()
  error.value=''
  detailBusy.value=false
  if(!id||selectedTenant.value?.status==='DISABLED')return
  detailBusy.value=true
  try{
    const result=await organizationApi.detail(id)
    if(request!==detailRequest || tenantId.value!==id)return
    detail.value=result
    if(tab.value==='audit')await loadAudit()
  }catch(e){if(request===detailRequest)error.value=message(e)}
  finally{if(request===detailRequest)detailBusy.value=false}
}
async function refresh(){
  ++detailRequest
  resetAudit()
  busy.value=true
  error.value=''
  detail.value=null
  try{
    context.value=await organizationApi.context()
    if(!context.value.enabled)return
    if(!active.value)tab.value='departments'
    if(!context.value.tenants.some(t=>t.id===tenantId.value))tenantId.value=context.value.tenants[0]?.id||''
    await loadTenant()
  }catch(e){context.value=null;error.value=message(e)}
  finally{busy.value=false}
}
async function save(){if(busy.value)return;busy.value=true;dialogError.value='';try{
  const id=tenantId.value
  if(action.value==='tenant'){const r=await organizationApi.createTenant(name.value);tenantId.value=r.id}
  else if(action.value==='department')await organizationApi.createDepartment(id,name.value)
  else if(action.value==='departmentEdit')await organizationApi.renameDepartment(id,departmentId.value,name.value)
  else if(action.value==='userEdit'&&userId.value!=null)await organizationApi.editUser(id,userId.value,displayName.value)
  else if(action.value==='roleEdit')await organizationApi.updateRole(id,code.value,{name:name.value,permissions:permissions.value})
  else if(action.value==='user')await organizationApi.createUser(id,{username:username.value,displayName:displayName.value,password:password.value})
  else if(action.value==='role')await organizationApi.createRole(id,{name:name.value,code:code.value,permissions:permissions.value})
  else if(action.value==='binding'){if(userId.value==null)throw Error('请选择用户');await organizationApi.bind(id,{userId:userId.value,roleCode:roleCode.value,departmentId:roleCode.value==='UNIT_ADMIN'?null:departmentId.value})}
  else if(action.value==='asset')await organizationApi.assign(id,{datasetId:datasetId.value,departmentId:departmentId.value})
  else if(action.value==='reset'&&userId.value!=null)await organizationApi.resetPassword(id,userId.value,password.value)
  clearSecret();dialog.value=false;await refresh();ElMessage.success('操作成功')
}catch(e){dialogError.value=message(e)}finally{busy.value=false}}
async function userAction(id:number,op:string){try{await ElMessageBox.confirm('确认执行账户操作？相关会话将失效。','账户管理')}catch{return}try{if(op==='revoke')await organizationApi.revoke(tenantId.value,id);else await organizationApi.setStatus(tenantId.value,id,op);await refresh()}catch(e){error.value=message(e)}}
async function unbind(id:string){try{await ElMessageBox.confirm('撤销授权并撤销该用户会话？','授权管理')}catch{return}try{await organizationApi.unbind(tenantId.value,id);await refresh()}catch(e){error.value=message(e)}}
function editDepartment(row:{id:string;name:string}){open('departmentEdit');departmentId.value=row.id;name.value=row.name}
function editUser(row:{id:number;displayName:string}){open('userEdit',row.id);displayName.value=row.displayName}
function editRole(row:{code:string;name:string;permissions:string[]}){open('roleEdit');code.value=row.code;name.value=row.name;permissions.value=[...row.permissions]}
async function deleteRole(code:string){try{await ElMessageBox.confirm('删除未绑定的自定义角色？','角色管理')}catch{return}try{await organizationApi.deleteRole(tenantId.value,code);await refresh()}catch(e){error.value=message(e)}}
async function toggleTenant(){if(!selectedTenant.value)return;const status=selectedTenant.value.status==='ENABLED'?'DISABLED':'ENABLED';try{await ElMessageBox.confirm('确认变更单位状态？该单位已有会话将失效。','单位管理')}catch{return}try{await organizationApi.tenantStatus(tenantId.value,status);await refresh()}catch(e){error.value=message(e)}}
async function loadAudit(){
  const id=tenantId.value, request=++auditRequest
  auditBusy.value=true
  error.value=''
  try{
    const rows=await organizationApi.audit(id)
    if(request===auditRequest && tenantId.value===id)auditRows.value=rows
  }catch(e){if(request===auditRequest)error.value=message(e)}
  finally{if(request===auditRequest)auditBusy.value=false}
}
watch(tab,t=>{
  resetAudit()
  error.value=''
  if(t==='audit'&&detail.value)void loadAudit()
})
onMounted(refresh)
</script>
<style scoped>
.org { display: grid; gap: 18px; grid-template-columns: minmax(0, 1fr) }
.heading, .org-tools, .audit-tools, .department { display:flex; align-items:center; gap:10px; flex-wrap:wrap }
.heading { justify-content:space-between; gap:14px }
.heading h1, .heading h2, .heading p { margin:0 }
.heading h1 { font-size:24px; letter-spacing:-.4px }
.heading h2 { font-size:19px }
.heading p { color:var(--dc-text-2); font-size:14px; margin-top:3px }
.org-tools .el-select { width:min(254px,100%) }
.org-tools .el-button { margin:0 }
.heading .el-button svg { margin-right:6px }
.unit-overview { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:15px }
.stat { display:flex; align-items:center; gap:14px; padding:18px; text-align:left; color:inherit; cursor:pointer }
.stat:hover { border-color:#94b6ef; box-shadow:0 4px 14px #1032580d }
.stat small { display:block; font-size:13px; color:var(--dc-text-2) }
.stat b { display:block; margin-top:3px; font-size:25px; font-variant-numeric:tabular-nums; line-height:1.2 }
.stat-icon { display:grid; place-items:center; width:44px; height:44px; flex:none; border-radius:12px; background:#eaf2ff; color:#215ee3 }
.stat:nth-child(2) .stat-icon { color:#0b8872; background:#e4f7f1 }
.stat:nth-child(3) .stat-icon { color:#7852d1; background:#f1ebff }
.stat:nth-child(4) .stat-icon { color:#b86b10; background:#fff3e4 }
.stat>svg { color:#8fa4bf; margin-left:auto }
.content { min-width:0; padding:clamp(18px,1.5vw,26px) }
.section-heading { margin-bottom:18px }
.department { font-weight:600; flex-wrap:nowrap }
.department svg { color:#4870b2; flex:none }
.tag { margin:3px; max-width:100% }
.empty { padding:28px }
.audit-tools { margin-bottom:16px }
.audit-tools .el-input { width:min(330px,100%) }
.audit-tools .el-select { width:min(260px,100%) }
.audit-tools span { font-size:13px; color:var(--dc-text-2); margin-left:auto }
@media(max-width:1120px) { .stat { padding:13px; gap:10px } .stat>svg { display:none } }
@media(max-width:780px) { .unit-overview { grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px } .org { gap:12px } .content { padding:14px } .stat-icon { width:34px; height:34px } .stat b { font-size:21px } .heading h1 { font-size:21px } }
</style>
