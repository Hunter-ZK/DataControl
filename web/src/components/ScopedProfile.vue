<template>
  <section class="dc-container dc-page">
    <header class="dc-page-head"><div><span class="dc-eyebrow">MY WORKSPACE</span><h1 class="dc-title">个人中心</h1></div></header>
    <div class="profile-grid">
      <section class="dc-card identity">
        <span class="portrait"><UserRound :size="30"/></span>
        <h2>{{user.displayName||user.username}}</h2>
        <small>{{user.username}}</small>
        <a v-if="desktop" class="switch" href="/__demo/roles"><Users :size="16"/>切换身份</a>
        <el-button @click="logout">退出登录</el-button>
      </section>
      <section class="dc-card grants">
        <h2>我的工作权限</h2>
        <p v-if="error" role="alert">暂时无法读取工作权限。</p>
        <p v-else-if="!scope">正在读取权限…</p>
        <template v-else>
          <p>机构 {{scope.tenantId}} · 按部门展示当前获准使用的功能</p>
          <article v-for="(permissions,key) in groups" :key="key">
            <div><Building2 :size="18"/><b>{{key==='all'?'机构范围':(scope.departmentNames?.[key] || '部门 '+key)}}</b></div>
            <span v-for="name in permissions" :key="name" class="dc-chip">{{name}}</span>
          </article>
          <p v-if="!Object.keys(groups).length">当前账号尚未分配可用功能。</p>
        </template>
      </section>
    </div>
    <section class="dc-card grants saved"><h2>我的收藏</h2>
      <p v-if="saveError">收藏暂时不可用。</p><p v-else-if="!saved.length">暂未收藏可见数据集。</p>
      <article v-for="item in saved" :key="item.assetId"><el-button link type="primary" @click="emit('open',item.assetId)">{{item.bizName}} · {{item.tableName}}</el-button></article>
    </section>
  </section>
</template>
<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import type {ScopedDataset} from '@/api/client'
const emit=defineEmits<{open:[id:string]}>()
const saved=ref<ScopedDataset[]>([]), saveError=ref(false)
onMounted(async()=>{try{saved.value=await scopedAssetApi.favorites()}catch{saveError.value=true}})
import {Building2,UserRound,Users} from 'lucide-vue-next'
import {authApi,scopedAssetApi} from '@/api/client'
defineProps<{user:{displayName?:string;username?:string};desktop:boolean}>()
const scope=ref<Awaited<ReturnType<typeof scopedAssetApi.permissions>>>()
const error=ref(false)
const labels:Record<string,string>={'asset:read':'查看资产','agent:use':'智能指引','knowledge:author':'知识编制','knowledge:review':'审核知识','knowledge:publish':'发布知识'}
const groups=computed(()=>{
  const result:Record<string,string[]>=Object.create(null)
  for(const grant of scope.value?.grants||[]){
    if(!grant.implemented)continue
    const key=grant.departmentId||'all'
    ;(result[key]??=[]).push(labels[grant.permission]||grant.permission)
  }
  return result
})
onMounted(async()=>{try{scope.value=await scopedAssetApi.permissions()}catch{error.value=true}})
async function logout(){
  try{await authApi.logout()}catch{window.alert('退出未确认，请重试。');return}
  localStorage.removeItem('datacontrol_token')
  localStorage.removeItem('datacontrol_user')
  location.replace('/login')
}
</script>
<style scoped>
.saved{margin-top:18px;overflow-wrap:anywhere}
.profile-grid{display:grid;grid-template-columns:minmax(240px,1fr) 3fr;gap:20px}
.identity,.grants{padding:30px;border-radius:18px}
.identity{text-align:center;display:flex;flex-direction:column;align-items:center;gap:10px}
.portrait{border-radius:20px;color:var(--dc-primary);background:#edf4ff;padding:18px;display:flex}
h2{font-size:18px;margin:4px 0}
p,small{color:var(--dc-text-2)}
.switch,article,article div{display:flex;align-items:center;gap:10px}
.switch{color:var(--dc-primary);margin:14px}
article{border-top:1px solid var(--dc-border);padding:20px 0;flex-wrap:wrap}
article div{min-width:115px}
@media(max-width:760px){.profile-grid{grid-template-columns:1fr}}
</style>
