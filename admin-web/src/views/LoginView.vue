<template>
  <main class="login">
    <section class="dc-card panel">
      <div class="brand"><span><Layers3 :size="22"/></span>DataControl</div>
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
import {Layers3} from 'lucide-vue-next'
import {ref} from 'vue'
import {useRouter} from 'vue-router'
import {authApi} from '@/api/client'
import { loginErrorMessage } from '@/api/loginError'
const username=ref(''),password=ref(''),error=ref(''),busy=ref(false)
const router=useRouter()
async function submit(){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await authApi.login(username.value,password.value);password.value='';await router.replace('/')}
  catch(e){error.value=loginErrorMessage(e)}
  finally{busy.value=false}
}
</script>
<style scoped>
.login{min-height:100dvh;display:grid;place-items:center;padding:20px;background:linear-gradient(155deg,#ecf4ff,#f7fafd)}
.panel{width:min(430px,100%);padding:clamp(24px,5vw,38px);border-radius:16px;box-shadow:0 18px 60px #143b740d}
.brand{display:flex;align-items:center;gap:10px;margin-bottom:24px;font-size:21px;font-weight:700;letter-spacing:-.5px}
.brand span{background:linear-gradient(145deg,#2155ec,#3a98ff);display:grid;place-items:center;width:38px;height:38px;border-radius:11px;color:white}
.panel :deep(.el-input__wrapper),.submit {min-height:42px;border-radius:9px}
.panel form{margin-top:28px}.submit{width:100%;margin-top:20px}
</style>
