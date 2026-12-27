<template>
  <main class="org">
    <div class="heading"><div><h1>组织与权限管理</h1><p>组织试点模式 · 仅开放已实现范围校验的模块</p></div><el-button @click="refresh" :loading="busy">刷新</el-button></div>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <el-alert v-if="context && !context.enabled" type="warning" title="组织试点模式尚未启用" :closable="false"/>
    <template v-if="context?.enabled">
      <div class="org-tools dc-card">
        <el-select v-model="tenantId" placeholder="选择单位" @change="loadTenant" style="width:280px">
          <el-option v-for="t in context.tenants" :key="t.id" :label="t.name" :value="t.id" />
        </el-select>
        <el-button v-if="context.platform" type="primary" @click="open('tenant')">新增单位</el-button>
        <el-button v-if="context.platform && tenantId" @click="toggleTenant">{{selectedTenant?.status==='ENABLED'?'停用单位':'启用单位'}}</el-button>
      </div>
      <div v-if="detail" class="layout">
        <nav class="nav dc-card"><button v-for="t in tabs" :key="t.key" :class="{active:tab===t.key}" @click="tab=t.key">{{t.label}}</button></nav>
        <section class="content dc-card">
          <div class="heading"><h2>{{tabs.find(t=>t.key===tab)?.label}}</h2><el-button v-if="tab!=='audit' && tab!=='policy' && tab!=='contracts'" type="primary" @click="open(tab==='departments'?'department':tab==='users'?'user':tab==='roles'?'role':tab==='bindings'?'binding':'asset')">新增</el-button></div>
          <el-table v-if="tab==='departments'" :data="detail.departments" row-key="id"><el-table-column prop="name" label="部门名称"/><el-table-column prop="id" label="部门标识"/><el-table-column label="操作" width="100"><template #default="{row}"><el-button link type="primary" @click="editDepartment(row)">重命名</el-button></template></el-table-column></el-table>
          <el-table v-else-if="tab==='users'" :data="detail.users" row-key="id">
            <el-table-column prop="username" label="用户名" min-width="115"/><el-table-column prop="displayName" label="姓名" min-width="100"/>
            <el-table-column label="状态" width="100"><template #default="{row}">{{row.status==='ENABLED'?'启用':'禁用'}}</template></el-table-column>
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
          <el-table v-else-if="tab==='audit'" :data="auditRows"><el-table-column prop="createdAt" label="时间" min-width="170"/><el-table-column prop="actorId" label="操作人 ID"/><el-table-column prop="action" label="操作"/><el-table-column prop="objectId" label="对象标识"/></el-table>
          <el-table v-else :data="detail.assetScopes" row-key="datasetId">
            <el-table-column prop="datasetId" label="数据集 ID"/><el-table-column label="归属部门"><template #default="{row}">{{detail.departments.find(d=>d.id===row.departmentId)?.name}}</template></el-table-column>
          </el-table>
        </section>
      </div>
      <div v-else class="dc-card empty">请选择单位，或由平台管理员创建单位。</div>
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
</template>
<script setup lang="ts">
import {computed,onMounted,ref,watch,defineAsyncComponent} from 'vue'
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
const tabs=computed(()=>[{key:'departments',label:'部门管理'},{key:'users',label:'用户管理'},{key:'roles',label:'角色管理'},{key:'bindings',label:'授权管理'},{key:'policy',label:'Agent 权限与岗位'},...(context.value?.contracts?[{key:'contracts',label:'粒度与关联'}]:[]),{key:'audit',label:'管理审计'},...(context.value?.platform?[{key:'assets',label:'数据集归属'}]:[])])
function message(e:unknown){const d=axios.isAxiosError(e)?e.response?.data?.detail:undefined;return typeof d==='string'?d:'操作失败，请检查输入及授权'}
function clearSecret(){password.value=''}
function open(a:Action,id?:number){action.value=a;name.value='';username.value='';displayName.value='';clearSecret();code.value='';permissions.value=[];userId.value=id;roleCode.value='';departmentId.value='';datasetId.value='';dialogError.value='';dialog.value=true}
async function loadTenant(){const id=tenantId.value;detail.value=null;auditRows.value=[];error.value='';if(!id||selectedTenant.value?.status==='DISABLED')return;try{const r=await organizationApi.detail(id);if(tenantId.value===id){detail.value=r;if(tab.value==='audit')await loadAudit()}}catch(e){error.value=message(e)}}
async function refresh(){busy.value=true;error.value='';try{context.value=await organizationApi.context();if(!context.value.tenants.some(t=>t.id===tenantId.value))tenantId.value=context.value.tenants[0]?.id||'';await loadTenant()}catch(e){error.value=message(e)}finally{busy.value=false}}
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
async function loadAudit(){const id=tenantId.value;try{const rows=await organizationApi.audit(id);if(tenantId.value===id)auditRows.value=rows}catch(e){error.value=message(e)}}
watch(tab,t=>{if(t==='audit'&&detail.value)void loadAudit()})
onMounted(refresh)
</script>
<style scoped>
.org{max-width:1500px;margin:auto;padding:24px;display:grid;gap:18px}.heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.heading h1,.heading h2{margin:0}.heading p{margin:5px 0;color:var(--dc-text-2)}.org-tools{padding:14px;display:flex;gap:12px;align-items:center}.layout{display:grid;grid-template-columns:190px minmax(0,1fr);gap:16px;align-items:start}.nav,.content{padding:16px}.nav{display:grid;gap:6px}.nav button{border:0;background:transparent;text-align:left;color:var(--dc-text-2);padding:11px;border-radius:8px;cursor:pointer}.nav button.active{background:var(--dc-primary-soft);color:var(--dc-primary)}.content .heading{margin-bottom:18px}.tag{margin:3px}.empty{padding:28px}@media(max-width:800px){.layout{grid-template-columns:1fr}.nav{display:flex;flex-wrap:wrap}}
</style>
