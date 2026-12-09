<template>
  <div v-if="route.name!=='login'" class="admin-shell">
    <header class="admin-top"><div><b>DataControl Admin</b><span>系统管理平台</span></div><div><span>{{currentAdmin?.displayName || currentAdmin?.username}}</span><el-button @click="logout">退出登录</el-button></div></header>
    <RouterView/>
  </div>
  <RouterView v-else/>
</template>
<script setup lang="ts">
import {RouterView,useRouter,useRoute} from 'vue-router'
import {ElMessage} from 'element-plus'
import {authApi} from '@/api/client'
import {currentAdmin} from './session'
const router=useRouter(),route=useRoute()
async function logout(){try{await authApi.logout();currentAdmin.value=null;await router.replace('/login')}catch{ElMessage.error('退出未确认，请检查连接后重试')}}
</script>
<style scoped>
.admin-shell{min-height:100vh}.admin-top{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 24px;border-bottom:1px solid var(--dc-border);background:white}.admin-top>div{display:flex;align-items:center;gap:16px}.admin-top b{color:var(--dc-primary);font-size:17px}.admin-top span{font-size:13px;color:var(--dc-text-2)}
</style>
