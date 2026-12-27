<template>
  <div v-if="currentAdmin" class="admin-shell" :class="{ 'has-rail': scoped && !currentAdmin.mustChangePassword, 'rail-compact': compact }">
    <header class="admin-top">
      <div class="admin-brand">
        <span><Layers3 :size="23" /></span>
        <div><b>DataControl</b><small>业务治理管理端</small></div>
      </div>
      <div class="admin-bar">
        <button v-if="scoped && !currentAdmin.mustChangePassword" type="button" class="rail-toggle"
          :aria-label="compact?'展开侧边栏':'收起侧边栏'" :aria-expanded="!compact" @click="compact=!compact">
          <PanelLeft :size="18" />
        </button>
        <div v-if="currentAdmin.mustChangePassword" class="crumbs">账户安全</div>
        <el-tabs v-else-if="dual" v-model="tab" class="management-tabs">
          <el-tab-pane name="organization" label="组织与权限"/>
          <el-tab-pane name="knowledge" label="业务知识"/>
        </el-tabs>
        <div v-else class="crumbs" aria-label="当前位置">
          <span>管理中心</span><ChevronRight :size="15" />
          <b>{{ section || (knowledge ? '业务知识治理' : scoped ? '组织与权限' : '管理员工作台') }}</b>
        </div>
        <div class="account">
          <span class="surface"><ShieldCheck :size="15"/>管理端</span>
          <span class="initial" aria-hidden="true">{{ name.slice(0,1) }}</span>
          <div class="identity">
            <b>{{ name }}</b>
            <small>{{ role }}<template v-if="name!==currentAdmin.username"> · {{ currentAdmin.username }}</template></small>
          </div>
          <button class="signout" type="button" aria-label="退出登录" title="退出登录" @click="logout"><LogOut :size="16"/><span>退出登录</span></button>
        </div>
      </div>
    </header>
    <AccountPasswordForm v-if="currentAdmin.mustChangePassword" @changed="changed"/>
    <template v-else-if="scoped">
      <ScopedKnowledgeView v-if="knowledge" @section="section=$event"/>
      <OrganizationView v-else @section="section=$event"/>
    </template>
    <AdminWorkbenchView v-else/>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { Layers3, LogOut, ChevronRight, PanelLeft, ShieldCheck } from 'lucide-vue-next'
import { ElMessage } from 'element-plus'
import { authApi } from '@/api/client'
import ScopedKnowledgeView from './ScopedKnowledgeView.vue'
import {useRouter} from 'vue-router'
import {currentAdmin} from '../session'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'
import OrganizationView from './OrganizationView.vue'
import AdminWorkbenchView from './AdminWorkbenchView.vue'
import '../management.css'

const router=useRouter(), tab=ref('organization'), section=ref(''), compact=ref(false)
const scoped=computed(()=>currentAdmin.value?.scopedPilot || currentAdmin.value?.role==='SCOPED')
const dual=computed(()=>currentAdmin.value?.role==='SCOPED' && currentAdmin.value.orgManage && currentAdmin.value.knowledgeManage)
const knowledge=computed(()=>currentAdmin.value?.role==='SCOPED' && currentAdmin.value.knowledgeManage && (!currentAdmin.value.orgManage || tab.value==='knowledge'))
const name=computed(()=>currentAdmin.value?.displayName || currentAdmin.value?.username || '')
const role=computed(()=>{
  const user=currentAdmin.value
  if(user?.role==='ADMIN')return '平台管理员'
  if(knowledge.value)return '业务知识治理'
  if(user?.orgManage)return '单位管理员'
  return '管理账户'
})
function changed(){currentAdmin.value=null;void router.replace('/login')}
async function logout(){
  try{await authApi.logout();changed()}
  catch{ElMessage.error('退出未确认，请检查连接后重试')}
}
</script>
