<template>
  <main class="login">
    <section class="dc-card panel">
      <span class="dc-eyebrow">DATACONTROL ADMIN</span>
      <h1 class="dc-title">系统管理平台</h1>
      <p class="dc-subtitle">管理员独立登录 · 使用现有授权账户</p>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名"><el-input v-model="username" autocomplete="username"/></el-form-item>
        <el-form-item label="密码"><el-input v-model="password" type="password" autocomplete="current-password" show-password/></el-form-item>
        <el-alert v-if="error" :title="error" type="error" :closable="false"/>
        <el-button class="submit" type="primary" native-type="submit" :loading="busy">登录管理端</el-button>
      </el-form>
    </section>
  </main>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import {useRouter} from 'vue-router'
import {authApi} from '@/api/client'
import axios from 'axios'
const username=ref(''),password=ref(''),error=ref(''),busy=ref(false)
const router=useRouter()
async function submit(){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await authApi.login(username.value,password.value);password.value='';await router.replace('/')}
  catch(e){error.value=axios.isAxiosError(e)&&e.response?.status===403?'当前账户没有管理端权限':axios.isAxiosError(e)&&e.response?.status===429?'登录过于频繁，请稍后重试':'登录失败，请核对账号或服务状态'}
  finally{busy.value=false}
}
</script>
<style scoped>
.login{min-height:100vh;display:grid;place-items:center;padding:24px}.panel{width:min(420px,100%);padding:32px}.panel form{margin-top:28px}.submit{width:100%;margin-top:20px}
</style>
