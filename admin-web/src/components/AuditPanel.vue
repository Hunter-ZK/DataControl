<template>
  <section class="audit-panel dc-card">
    <div class="head"><div><h2>操作审计</h2><p>读取当前开发实例的真实审计事件，不展示密码、令牌或原始调试数据。</p></div><el-button :loading="loading" @click="load">刷新记录</el-button></div>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <el-table :data="events" v-loading="loading" empty-text="暂无审计记录">
      <el-table-column label="时间" prop="createdAt" min-width="175"/>
      <el-table-column label="用户 ID" prop="userId" width="90"/>
      <el-table-column label="操作" prop="action" min-width="160"/>
      <el-table-column label="对象类型" prop="targetType" min-width="110"/>
      <el-table-column label="对象标识" prop="targetId" min-width="120" show-overflow-tooltip/>
    </el-table>
    <p>展示最近100条记录。单位及部门范围审计须在多租户授权验收后启用。</p>
  </section>
</template>
<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {adminApi,type AdminAuditEvent} from '@/api/client'
const events=ref<AdminAuditEvent[]>([]),loading=ref(false),error=ref('')
async function load(){loading.value=true;error.value='';try{events.value=await adminApi.audit()}catch{events.value=[];error.value='无法读取审计记录，请核对授权或服务状态'}finally{loading.value=false}}
onMounted(load)
</script>
<style scoped>
.audit-panel{padding:20px}.head{display:flex;align-items:flex-start;justify-content:space-between;gap:14px}.head h2{font-size:19px;margin:0}.audit-panel p{font-size:13px;color:var(--dc-text-3);margin:7px 0 16px}
</style>
