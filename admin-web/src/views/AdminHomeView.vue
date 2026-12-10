<template>
  <AccountPasswordForm v-if="currentAdmin?.mustChangePassword" @changed="changed"/>
  <template v-else-if="currentAdmin?.scopedPilot || currentAdmin?.role==='SCOPED'">
    <el-tabs v-if="currentAdmin?.role==='SCOPED' && currentAdmin.orgManage && currentAdmin.knowledgeManage" v-model="tab" class="management-tabs">
      <el-tab-pane name="organization" label="组织与权限"><OrganizationView v-if="tab==='organization'"/></el-tab-pane>
      <el-tab-pane name="knowledge" label="业务知识"><ScopedKnowledgeView v-if="tab==='knowledge'"/></el-tab-pane>
    </el-tabs>
    <ScopedKnowledgeView v-else-if="currentAdmin?.role==='SCOPED' && currentAdmin.knowledgeManage && !currentAdmin.orgManage"/>
    <OrganizationView v-else/>
  </template>
  <AdminWorkbenchView v-else/>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import ScopedKnowledgeView from './ScopedKnowledgeView.vue'
import {useRouter} from 'vue-router'
import {currentAdmin} from '../session'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'
import OrganizationView from './OrganizationView.vue'
import AdminWorkbenchView from './AdminWorkbenchView.vue'
const router=useRouter(),tab=ref('organization')
function changed(){currentAdmin.value=null;void router.replace('/login')}
</script>

<style scoped>.management-tabs{padding:0 24px}</style>
