<template>
  <AccountPasswordForm v-if="currentAdmin?.mustChangePassword" @changed="changed"/>
  <OrganizationView v-else-if="currentAdmin?.scopedPilot || currentAdmin?.role==='SCOPED'"/>
  <AdminWorkbenchView v-else/>
</template>
<script setup lang="ts">
import {useRouter} from 'vue-router'
import {currentAdmin} from '../session'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'
import OrganizationView from './OrganizationView.vue'
import AdminWorkbenchView from './AdminWorkbenchView.vue'
const router=useRouter()
function changed(){currentAdmin.value=null;void router.replace('/login')}
</script>
