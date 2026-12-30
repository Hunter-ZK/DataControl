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
        <el-tabs v-else-if="areas.length>1" v-model="tab" class="management-tabs">
          <el-tab-pane v-for="area in areas" :key="area.key" :name="area.key" :label="area.title"/>
        </el-tabs>
        <div v-else class="crumbs" aria-label="当前位置">
          <span>管理中心</span><ChevronRight :size="15" />
          <b>{{ tab==='corrections' ? '资产纠错' : section || areas[0]?.title || '管理员工作台' }}</b>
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
      <CorrectionsView v-if="tab==='corrections'" :key="currentAdmin.id"/>
      <InventoryAdmin v-else-if="tab==='inventory'" :key="currentAdmin.id"/>
      <ScopedKnowledgeView v-else-if="tab==='knowledge'" @section="section=$event"/>
      <OrganizationView v-else-if="tab==='organization'" @section="section=$event"/>
      <p v-else role="status">当前账户没有可用的管理权限，请重新登录。</p>
    </template>
    <AdminWorkbenchView v-else/>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, defineAsyncComponent } from 'vue'
import { Layers3, LogOut, ChevronRight, PanelLeft, ShieldCheck } from 'lucide-vue-next'
import { ElMessage } from 'element-plus'
import { authApi } from '@/api/client'
import CorrectionsView from './CorrectionsView.vue'
import ScopedKnowledgeView from './ScopedKnowledgeView.vue'
import {useRouter} from 'vue-router'
import {currentAdmin} from '../session'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'
import OrganizationView from './OrganizationView.vue'
import AdminWorkbenchView from './AdminWorkbenchView.vue'
import '../management.css'

const InventoryAdmin=defineAsyncComponent(()=>import('../components/InventoryAdmin.vue'))
const router=useRouter(), chosen=ref(''), section=ref(''), compact=ref(false)
const scoped=computed(()=>currentAdmin.value?.scopedPilot || currentAdmin.value?.role==='SCOPED')
const areas=computed(()=>{
  const user=currentAdmin.value
  const options:{key:string;title:string}[]=[]
  if(!user || !scoped.value)return options
  if(user.role==='ADMIN' || (user.role==='SCOPED' && user.orgManage))
    options.push({key:'organization',title:'组织与权限'})
  if(user.role==='SCOPED' && user.knowledgeManage)options.push({key:'knowledge',title:'业务知识'})
  if(user.role==='SCOPED' && user.correctionManage===true)options.push({key:'corrections',title:'资产纠错'})
  if(user.role==='SCOPED' && user.inventoryManage===true)options.push({key:'inventory',title:'目录归类与快照'})
  return options
})
const tab=computed({
  get:()=>areas.value.find(area=>area.key===chosen.value)?.key ?? areas.value[0]?.key ?? '',
  set:(key:string)=>{chosen.value=key;section.value=''},
})
const name=computed(()=>currentAdmin.value?.displayName || currentAdmin.value?.username || '')
const role=computed(()=>{
  const user=currentAdmin.value
  if(user?.role==='ADMIN')return '平台管理员'
  if(tab.value==='corrections'||tab.value==='inventory')return '数据维护员'
  if(tab.value==='knowledge')return '业务知识治理'
  if(user?.orgManage)return '单位管理员'
  return '管理账户'
})
function changed(){currentAdmin.value=null;void router.replace('/login')}
async function logout(){
  try{await authApi.logout();changed()}
  catch{ElMessage.error('退出未确认，请检查连接后重试')}
}
</script>
