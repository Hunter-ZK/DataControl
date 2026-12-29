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
    <div class="follow">
      <PortalAttention class="dc-card" @navigate="(page,context)=>emit('navigate',page,context)"/>
      <section class="dc-card grants saved">
        <h2>我的收藏 <el-button link type="primary" @click="emit('navigate','favorites')">查看全部收藏</el-button></h2>
        <p v-if="saveError">收藏暂时不可用。</p><p v-else-if="!saved">正在核验收藏…</p>
        <p v-else-if="!saved.length">暂未收藏可见数据集。</p>
        <article v-for="item in saved" :key="item.assetId"><el-button link type="primary" @click="emit('open',item.assetId)">{{item.bizName}} · {{item.tableName}}</el-button></article>
      </section>
    </div>
  </section>
</template>
<script setup lang="ts">
import {computed,onMounted,onBeforeUnmount,ref} from 'vue'
import type {ScopedDataset} from '@/api/client'
import type {NavigationRequest,Section} from '@/api/portalNavigation'
import {usePageRecheck} from '@/composables/usePageRecheck'
import PortalAttention from './PortalAttention.vue'
import {Building2,UserRound,Users} from 'lucide-vue-next'
import {authApi,scopedAssetApi} from '@/api/client'
defineProps<{user:{displayName?:string;username?:string};desktop:boolean}>()
const emit=defineEmits<{open:[id:string];navigate:[page:Section,context?:NavigationRequest]}>()
const saved=ref<ScopedDataset[]>(), saveError=ref(false)
const scope=ref<Awaited<ReturnType<typeof scopedAssetApi.permissions>>>()
const error=ref(false)
const labels:Record<string,string>={'asset:read':'查看资产','agent:use':'智能指引','knowledge:author':'知识编制','knowledge:review':'审核知识','knowledge:publish':'发布知识',
  'sql:test':'合成数据测试','asset:maintain':'维护资产','audit:read':'查看审计记录','org:manage':'管理组织','user:manage':'管理用户','role:manage':'管理角色'}
const groups=computed(()=>{
  const result:Record<string,string[]>=Object.create(null)
  for(const grant of scope.value?.grants||[]){
    if(!grant.implemented)continue
    const key=grant.departmentId||'all'
    ;(result[key]??=[]).push(labels[grant.permission]||grant.permission)
  }
  return result
})
let revision=0
async function refresh(){
  const current=++revision
  scope.value=saved.value=undefined
  error.value=saveError.value=false
  const [grants,favorites]=await Promise.allSettled([scopedAssetApi.permissions(),scopedAssetApi.favorites()])
  if(current!==revision)return
  if(grants.status==='fulfilled')scope.value=grants.value
  else error.value=true
  if(favorites.status==='fulfilled')saved.value=favorites.value.slice(0,3)
  else saveError.value=true
}
onMounted(refresh)
usePageRecheck(refresh)
onBeforeUnmount(()=>{++revision})
async function logout(){
  try{await authApi.logout()}catch{window.alert('退出未确认，请重试。');return}
  localStorage.removeItem('datacontrol_token')
  localStorage.removeItem('datacontrol_user')
  location.replace('/login')
}
</script>
<style scoped>
.follow{display:grid;gap:20px;grid-template-columns:repeat(auto-fit,minmax(min(350px,100%),1fr));margin-top:18px}
.saved{overflow-wrap:anywhere;min-width:0}
.saved h2{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
.saved :deep(button){white-space:normal;text-align:left}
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
