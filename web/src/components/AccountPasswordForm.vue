<template>
  <section class="dc-card password-panel">
    <h2>修改密码</h2><p>首次登录或密码重置后必须设置新密码。修改成功后，原有登录会话将全部失效。</p>
    <el-form label-position="top" @submit.prevent="save">
      <el-form-item label="当前密码"><el-input v-model="current" type="password" autocomplete="current-password" show-password/></el-form-item>
      <el-form-item label="新密码"><el-input v-model="next" type="password" autocomplete="new-password" show-password/></el-form-item>
      <el-form-item label="确认新密码"><el-input v-model="confirm" type="password" autocomplete="new-password" show-password/></el-form-item>
      <el-alert v-if="error" :title="error" type="error" :closable="false"/>
      <el-button type="primary" native-type="submit" :loading="busy">保存并重新登录</el-button>
    </el-form>
  </section>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import {authApi} from '@/api/client'
const emit=defineEmits<{changed:[]}>()
const current=ref(''),next=ref(''),confirm=ref(''),error=ref(''),busy=ref(false)
async function save(){
  if(busy.value)return
  error.value=''
  if(next.value.length<15||next.value!==confirm.value){error.value='新密码至少15个字符，且两次输入须一致';return}
  busy.value=true
  try{await authApi.changePassword(current.value,next.value);current.value='';next.value='';confirm.value='';emit('changed')}
  catch{error.value='密码修改失败，请检查原密码及新密码要求'}
  finally{busy.value=false}
}
</script>
<style scoped>.password-panel{max-width:480px;padding:24px;margin:24px auto}.password-panel p{color:var(--dc-text-2)}.password-panel .el-button{margin-top:14px}</style>
