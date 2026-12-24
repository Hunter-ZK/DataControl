<template>
  <div v-if="!user" class="opening" role="status">正在进入 DataControl…</div>
  <div v-else-if="user.mustChangePassword" class="dc-container dc-page">
    <h1 class="dc-title">修改初始密码</h1>
    <AccountPasswordForm @changed="changed"/>
  </div>
  <AppShell v-else :portal="page" :initial="(user.displayName || user.username || 'U').slice(0,1)"
    :desktop="desktop" @navigate="navigate">
    <el-alert v-if="notice" :title="notice" type="info" @close="notice=''"/>
    <template v-if="page==='home'">
      <ScopedHome @navigate="navigate"/>
      <div class="dc-container follow-up">
        <ReportWorkspace mode="home" :initial="{}" @navigate="navigate"/>
      </div>
    </template>
    <ScopedCatalog v-else-if="page==='assets' || page==='search'" :key="navId" :mode="page"
      :context="request" :initial-query="request.q" :initial-asset="request.assetId" :initial-catalog="request.catalog"
      @asset="rememberAsset" @navigate="navigate" @unavailable="forget"/>
    <template v-else-if="page==='agent'">
      <AgentPanel v-if="AgentPanel" :key="navId" :item-id="request.itemId" :as-of="request.period"
        :run-id="request.runId" :dataset-id="request.datasetId" :context="request" :initial-query="request.q"/>
      <div v-else class="dc-page dc-container"><p class="dc-empty">当前环境尚未开放智能问数。</p></div>
    </template>
    <OverviewView v-else-if="page==='overview'" scoped-portal @catalog="code=>navigate('assets',{catalog:code})"/>
    <ScopedProfile v-else-if="page==='profile'" @open="id=>navigate('assets',{assetId:id})" :user="user" :desktop="desktop"/>
    <div v-else class="dc-page dc-container reference">
      <header class="dc-page-head">
        <div>
          <span class="dc-eyebrow">{{ reference[page].section }}</span>
          <h1 class="dc-title">{{ sections[page].label }}</h1>
          <p class="dc-subtitle">{{ reference[page].hint }}</p>
        </div>
        <button v-if="access.available && !request.asOf" class="guide" @click="navigate('agent',{q:request.q})"><Sparkles :size="16"/>智能指引<ArrowUpRight :size="16"/></button>
      </header>
      <ReportWorkspace :key="navId" :mode="page" :initial="request" @navigate="navigate"
        @asset="(id,context)=>navigate('assets',{...context,assetId:id})" @unavailable="forget"/>
    </div>
  </AppShell>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onBeforeUnmount, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowUpRight, Sparkles } from 'lucide-vue-next'
import { provideCapabilities } from '@/api/portalCapabilities'
import { authApi } from '@/api/client'
import { sections, type Section, type NavigationRequest } from '@/api/portalNavigation'
import AppShell from '@/layouts/AppShell.vue'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'
import ScopedHome from '@/components/ScopedHome.vue'

const OverviewView = defineAsyncComponent(()=>import('./OverviewView.vue'))
const ScopedCatalog = defineAsyncComponent(()=>import('@/components/ScopedCatalog.vue'))
const ScopedProfile = defineAsyncComponent(()=>import('@/components/ScopedProfile.vue'))
const ReportWorkspace = defineAsyncComponent(()=>import('@/components/reports/ReportWorkspace.vue'))
const agentModule = Object.values(import.meta.glob<{default: Component}>('../components/ScopedAgentPanel.vue'))[0]
const AgentPanel = agentModule ? defineAsyncComponent(agentModule) : undefined
const reference = {
  reports:{section:'REPORT DIRECTORY',hint:'按统计日期查看报送表项，核对来源字段与历史版本。'},
  definitions:{section:'METRICS & POLICIES',hint:'对照指标定义、业务口径与适用的制度条款。'},
  standards:{section:'DATA STANDARDS',hint:'从报送字段查看标准、码表、计量单位与处理规则。'},
}
const {access,refresh}=provideCapabilities()
const notice=ref('')
const router=useRouter(), route=useRoute()
const user=ref<{id:number;displayName?:string; username?:string;mustChangePassword:boolean}>()
const desktop = document.querySelector('meta[name="dc-desktop"]') !== null
const page = computed<Section>(()=>{
  const key=String(route.params.section || '')
  return Object.prototype.hasOwnProperty.call(sections,key) ? key as Section : 'home'
})
// Only the navigation key is placed in history. Do not put questions or evidence in URLs.
const views = new Map<number, NavigationRequest>()
const request=ref<NavigationRequest>({})
let serial=0
const navId=ref(0)
function forget(){
  views.clear()
  request.value={}
}
function rememberAsset(assetId:string) {
  if(navId.value)views.set(navId.value,{...request.value,assetId})
}
async function navigate(next:Section, context:NavigationRequest={}){
  notice.value=''
  if(next==='agent'){
    const enabled=await refresh()
    if(context.asOf || !(enabled.available || (enabled.work && !context.itemId && !context.q))){
      notice.value='当前账号的智能功能不可用，已保留当前查询。'
      return
    }
  }
  const id=++serial
  views.set(id,{...context})
  if(views.size>64)views.delete(views.keys().next().value!)
  await router.push({name:'scoped',params:{section:next==='home'?'':next},state:{dcNav:id},force:true})
}
watch(router.currentRoute, to=>{
  if(to.name!=='scoped')return
  const key=window.history.state?.dcNav
  navId.value=Number(key)||0
  request.value=views.get(key) || {}
  document.title=sections[page.value].label+' · DataControl'
},{immediate:true})
function changed(){
  forget()
  localStorage.removeItem('datacontrol_token')
  localStorage.removeItem('datacontrol_user')
  void router.replace('/login')
}
function onAccountChange(e:StorageEvent){
  if(e.key==='datacontrol_user' || e.key===null) {
    user.value=undefined
    forget()
    location.reload()
  }
}
onMounted(async()=>{
  window.addEventListener('storage',onAccountChange)
  try { user.value=await authApi.me() }
  catch { void router.replace('/login') }
})
onBeforeUnmount(()=>window.removeEventListener('storage',onAccountChange))
</script>
<style scoped>
.opening{min-height:75vh;display:grid;place-items:center;color:var(--dc-text-2)}
.follow-up{padding-bottom:36px}
.guide{background:#fff;border:1px solid var(--dc-border);color:var(--dc-primary-strong);display:flex;align-items:center;gap:7px;border-radius:10px;padding:10px 14px;white-space:nowrap;cursor:pointer;font-weight:650}
.guide:hover{background:var(--dc-primary-soft)}
.reference :deep(.dc-card){border-radius:16px}
</style>
