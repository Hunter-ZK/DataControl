<template>
  <div v-if="!user" class="opening" role="status">正在进入 DataControl…</div>
  <div v-else-if="user.mustChangePassword" class="dc-container dc-page">
    <h1 class="dc-title">修改初始密码</h1>
    <AccountPasswordForm @changed="changed"/>
  </div>
  <AppShell v-else :portal="activeSection" :dataset-open="!!request.assetId" @return-to-list="returnToList" :period="currentPeriod" :identity="user" :initial="(user.displayName || user.username || 'U').slice(0,1)"
    :desktop="desktop" :metrics-enabled="user.metricsEnabled!==false" @navigate="navigate">
    <el-dialog v-if="searchPopup" :model-value="true" @close="searchPopup=undefined" width="min(1060px,94vw)" top="6vh" destroy-on-close aria-label="全局检索">
      <div style="max-height:74vh;overflow:auto">
        <DiscoverySearch :initial="searchPopup" :metrics-enabled="user.metricsEnabled!==false" @navigate="navigate"/>
      </div>
    </el-dialog>
    <el-alert v-if="notice" :title="notice" type="info" @close="notice=''"/>
    <template v-if="page==='home'">
      <ScopedHome :key="navId" :period="request.period" :metrics-enabled="user.metricsEnabled!==false" @navigate="navigate"/>
      <div class="dc-container follow-up">
        <MyCorrections v-if="user.correctionsEnabled" reminders/>
        <details><summary>报送工作记录</summary>
          <ReportWorkspace mode="home" :initial="request" @navigate="navigate"/>
        </details>
      </div>
    </template>
    <DiscoverySearch v-else-if="page==='search' && !request.assetId && !request.tableResults" :key="navId"
      :initial="request" :metrics-enabled="user.metricsEnabled!==false" @remember="rememberList" @navigate="navigate"/>
    <ScopedCatalog :metrics-enabled="!!user.metricsEnabled" v-else-if="page==='assets' || page==='search'" :key="navId" :mode="page"
      :context="request" :initial-query="request.q" :initial-asset="request.assetId" :initial-catalog="request.catalog"
      @remember="rememberList" @detail-state="rememberTab" @leave-detail="returnFromDetail"
      @navigate="navigate" @unavailable="forget"/>
    <ScopedFavorites v-else-if="page==='favorites'" :key="navId" @navigate="navigate"/>
    <template v-else-if="page==='agent' || page==='work'">
      <div v-if="page==='work' && !access.work" class="dc-container dc-page">
        <div class="dc-card dc-empty" role="status">
          {{state==='checking'?'正在核对任务权限…':state==='error'?'权限核验暂时失败，请重试。':'当前账号未开放任务与成果。'}}
          <el-button v-if="state==='error'" link type="primary" @click="refresh()">重新核验</el-button>
          <el-button v-else-if="state==='ready'" link type="primary" @click="navigate('profile')">查看我的工作权限</el-button>
        </div>
      </div>
      <AgentPanel v-else-if="AgentPanel" :key="navId" :initial-contract="request.openContract" :initial-work="page==='work'" :initial-work-id="request.workId" @work="workTab=$event" :item-id="request.itemId" :initial-period="request.period" :as-of="request.asOf" :item-version-id="request.itemVersionId" @period="rememberPeriod"
        :metrics-enabled="user.metricsEnabled!==false" @navigate="navigate" :run-id="request.runId" :dataset-id="request.datasetId" :initial-query="request.q"/>
      <div v-else class="dc-page dc-container"><p class="dc-empty">当前环境尚未开放智能问数。</p></div>
    </template>
    <OverviewView :metrics-enabled="user.metricsEnabled!==false" v-else-if="page==='overview'" :key="navId" scoped-portal :initial-range="request.overviewRange" @navigate="navigate"
      @range="(value: NavigationRequest['overviewRange'])=>rememberList({...request,overviewRange:value})" @catalog="code=>navigate('assets',{catalog:code})"
      @asset="(id:string)=>navigate('assets',{assetId:id,detailTab:'changes'})"/>
    <template v-else-if="page==='profile'">
      <ScopedProfile @navigate="navigate" @open="id=>navigate('assets',{assetId:id})" :user="user" :desktop="desktop"/>
      <div v-if="user.correctionsEnabled" class="dc-container"><MyCorrections/></div>
    </template>
    <template v-else-if="page==='metrics'">
      <MetricLibrary v-if="user.metricsEnabled!==false" :key="navId" :initial="request"
        @period="rememberPeriod" @remember="rememberReport" @navigate="navigate" @unavailable="forget"/>
      <p v-else class="dc-empty">当前环境未开放指标库。</p>
    </template>
    <AssetReferences v-else-if="page==='definitions'||page==='standards'||page==='codes'" :mode="page"
      :key="navId" :initial="request" @remember="rememberList" @navigate="navigate"/>
    <div v-else class="dc-page dc-container reference">
      <header class="dc-page-head">
        <div>
          <span class="dc-eyebrow">{{ reference[page].section }}</span>
          <h1 class="dc-title">{{ sections[page].label }}</h1>
          <p class="dc-subtitle">{{ reference[page].hint }}</p>
        </div>
      </header>
      <ReportWorkspace :metrics-enabled="!!user.metricsEnabled" :key="navId" :mode="page" :initial="request" @navigate="navigate"
        @period="rememberPeriod" @remember="rememberReport" @asset="(id,context)=>navigate('assets',{...context,assetId:id})" @unavailable="forget"/>
    </div>
  </AppShell>
</template>

<script setup lang="ts">
import { enabledKey } from '@/api/corrections'
import MyCorrections from '@/components/MyCorrections.vue'
import { provide, computed, defineAsyncComponent, onMounted, onBeforeUnmount, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { provideCapabilities } from '@/api/portalCapabilities'
import { authApi } from '@/api/client'
import { sections, type Section, type NavigationRequest } from '@/api/portalNavigation'
import AppShell from '@/layouts/AppShell.vue'
import AccountPasswordForm from '@/components/AccountPasswordForm.vue'
import ScopedHome from '@/components/ScopedHome.vue'

const DiscoverySearch = defineAsyncComponent(()=>import('@/components/DiscoverySearch.vue'))
const OverviewView = defineAsyncComponent(()=>import('./OverviewView.vue'))
const ScopedCatalog = defineAsyncComponent(()=>import('@/components/ScopedCatalog.vue'))
const ScopedFavorites = defineAsyncComponent(()=>import('@/components/ScopedFavorites.vue'))
const ScopedProfile = defineAsyncComponent(()=>import('@/components/ScopedProfile.vue'))
const ReportWorkspace = defineAsyncComponent(()=>import('@/components/reports/ReportWorkspace.vue'))
const agentModule = Object.values(import.meta.glob<{default: Component}>('../components/ScopedAgentPanel.vue'))[0]
const AgentPanel = agentModule ? defineAsyncComponent(agentModule) : undefined
const MetricLibrary=defineAsyncComponent(()=>import('@/components/MetricLibrary.vue'))
const AssetReferences=defineAsyncComponent(()=>import('@/components/AssetReferences.vue'))
const reference = {
  reports:{section:'REPORT DIRECTORY',hint:'按统计日和专题选报表，定位行列，核对表项口径。打开表项可反查制度条款。'},
}
const {refresh,access,state}=provideCapabilities()
const workTab=ref(false)
const activeSection=computed<Section>(()=>page.value==='agent'||page.value==='work'
  ? workTab.value?'work':'agent' : page.value)
const searchPopup=ref<NavigationRequest>()
const notice=ref('')
const router=useRouter(), route=useRoute()
const user=ref<{id:number;metricsEnabled?:boolean;correctionsEnabled?:boolean;displayName?:string; username?:string;mustChangePassword:boolean}>()
provide(enabledKey,computed(()=>user.value?.correctionsEnabled===true))
const desktop = document.querySelector('meta[name="dc-desktop"]') !== null
const page = computed<Section>(()=>{
  const key=String(route.params.section || '')
  return key!=='standards' && Object.prototype.hasOwnProperty.call(sections,key) ? key as Section : 'home'
})
// Search terms, results, user questions and evidence never enter URLs or history.
// Persist identifiers only for the active session user. Re-fetch each detail after navigation.
const views = new Map<string, NavigationRequest>()
const request=ref<NavigationRequest>({})
const navId=ref('')
// Only keep the submitted statistical day across views. A historical data cut-off
// stays on its original read-only reference and never becomes an Agent binding.
const currentPeriod=ref<string>()
function rememberPeriod(day?:string) {
  if(!day || !/^\d{4}-\d{2}-\d{2}$/.test(day))return
  currentPeriod.value=day
  views.set(navId.value,{...(views.get(navId.value)||request.value),period:day})
}
const newKey=()=>crypto.getRandomValues(new Uint32Array(3)).join('-')
function rememberList(context:NavigationRequest){
  rememberPeriod(context.period)
  views.set(navId.value,{...context})
}
function rememberReport(context:NavigationRequest){
  rememberList(context)
  window.history.replaceState({...window.history.state,dcDetail:locators(context)},'')
}
function locators(v:NavigationRequest){
  if(!user.value?.id)return null
  if(v.metricId && v.period)return {owner:user.value.id,metricId:v.metricId,period:v.period}
  if(v.itemId && v.period)return {owner:user.value.id,itemId:v.itemId,period:v.period,asOf:v.asOf,
    originItemId:v.originItemId,originVersionId:v.originVersionId,originDatasetId:v.originDatasetId,datasetId:v.datasetId}
  if(!v.assetId)return null
  return {owner:user.value.id,assetId:v.assetId,detailTab:v.detailTab,fieldId:v.fieldId,
    period:v.period,asOf:v.asOf,originItemId:v.originItemId,originVersionId:v.originVersionId,
    datasetId:v.datasetId,returnTo:v.returnTo}
}
function rememberTab(tab:string,fieldId?:string){
  if(!request.value.assetId||window.history.state?.dcNav!==navId.value)return
  const next={...request.value,detailTab:tab,fieldId}
  views.set(navId.value,next)
  window.history.replaceState({...window.history.state,dcDetail:locators(next)},'')
}
function forget(){
  views.clear()
  currentPeriod.value=undefined
  window.history.replaceState({...window.history.state,dcDetail:null},'')
  request.value={}
}
function returnToList(){
  if(request.value.returnTo==='results')returnFromDetail()
  else void navigate(page.value==='search'?'search':'assets')
}
function returnFromDetail(){
  if(request.value.returnTo && String(window.history.state?.back||'').startsWith('/scoped')){
    router.back()
  }else void navigate(page.value)
}
function restoreView(){
  const state=window.history.state||{}
  const key=state.dcNav || newKey()
  if(!state.dcNav)window.history.replaceState({...state,dcNav:key},'')
  searchPopup.value=undefined
  navId.value=key
  workTab.value=page.value==='work'
  const saved=state.dcDetail
  const restore=user.value?.id && saved?.owner===user.value.id && (
    ((page.value==='assets'||page.value==='search') && typeof saved.assetId==='string' && saved.assetId.length<=40)
    || (page.value==='metrics' && typeof saved.metricId==='string' && saved.metricId.length<=40 && !!saved.period)
    || (page.value==='reports' && typeof saved.itemId==='string' && !!saved.period)
  )
  request.value=views.get(key) || (restore?{...saved}:{period:currentPeriod.value})
  currentPeriod.value=request.value.period
  document.title=(request.value.assetId?'数据集详情':sections[page.value].label)+' · DataControl'
}
async function navigate(next:Section, context:NavigationRequest={}){
  notice.value=''
  if(!context.period && currentPeriod.value)context={...context,period:currentPeriod.value}
  if(next==='work' && !(await refresh()).work){
    notice.value='当前无法使用任务与成果，已保留当前页面。'
    return
  }
  if(next==='agent'){
    const enabled=await refresh()
    if((context.asOf && !enabled.v2) || !(enabled.available || (enabled.work && !context.itemId && !context.q))){
      notice.value='当前账号的智能功能不可用，已保留当前查询。'
      return
    }
  }
  if(next==='search' && !context.tableResults && !context.assetId){
    searchPopup.value={...context}
    return
  }
  searchPopup.value=undefined
  const id=newKey()
  if(context.assetId) {
    const returnTo=request.value.assetId?'table':(page.value==='profile'||page.value==='favorites')?page.value:
      page.value==='metrics'||page.value==='standards'||page.value==='codes'||page.value==='overview'?page.value:
      request.value.originItemId||context.originItemId?'reports':page.value==='home'?'home':'results'
    context={...context,returnTo}
  }
  views.set(id,{...context})
  if(views.size>64)views.delete(views.keys().next().value!)
  await router.push({name:'scoped',params:{section:next==='home'?'':next},state:{dcNav:id,dcDetail:locators(context)},force:true})
}
watch(router.currentRoute, to=>{
  if(to.name!=='scoped')return
  restoreView()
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
  try { user.value=await authApi.me(); restoreView() }
  catch { void router.replace('/login') }
})
onBeforeUnmount(()=>window.removeEventListener('storage',onAccountChange))
</script>
<style scoped>
.opening{min-height:75vh;display:grid;place-items:center;color:var(--dc-text-2)}
.follow-up{margin-top:16px;margin-bottom:32px}
.follow-up :deep(.tickets){padding:16px 22px}
.follow-up :deep(.tickets .dc-empty){margin:0;padding:5px 0;text-align:left}
.reference :deep(.dc-card){border-radius:16px}
</style>
