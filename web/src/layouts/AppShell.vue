<template>
  <div class="shell" :class="{ 'is-collapsed': navCollapsed }">
    <aside class="sidebar">
      <RouterLink class="brand" :to="portal ? '/scoped' : '/'">
        <span class="brand-mark"><Layers3 :size="21" :stroke-width="2.2"/></span>
        <span class="brand-copy"><b>DataControl</b><small>数据资产工作台</small></span>
      </RouterLink>

      <nav v-if="portal" class="nav scoped-nav" aria-label="主导航">
        <div v-for="group in groups" :key="group.title" class="nav-group">
          <div class="nav-section">{{group.title}}</div>
          <template v-for="entry in group.items" :key="entry.key">
            <span v-if="locked(entry.key)" class="nav-item unavailable" aria-disabled="true"
              tabindex="0" :title="entry.label+' · '+lockHint" :aria-label="entry.label+' · '+lockHint">
              <component :is="entry.icon" :size="19"/><span>{{entry.label}}</span><LockKeyhole :size="14"/>
              <small>{{lockText}}</small>
            </span>
            <button v-else type="button" class="nav-item" :role="entry.key==='work'?'link':undefined"
              :title="entry.label" :aria-label="entry.label" :aria-current="portal===entry.key?'page':undefined"
              :class="{'router-link-exact-active': portal===entry.key}" @click="navigate(entry.key)">
              <component :is="entry.icon" :size="20" :stroke-width="1.85"/>
              <span>{{ entry.label }}</span>
            </button>
          </template>
        </div>
      </nav>
      <nav v-else class="nav" aria-label="主导航">
        <div v-for="group in navGroups" :key="group.title" class="nav-group">
          <div class="nav-section">{{ group.title }}</div>
          <RouterLink v-for="item in group.items" :key="item.to" :to="item.to"
            class="nav-item" :title="item.label">
            <AssetIcon v-if="'assetType' in item && item.assetType" :type="String(item.assetType)" :size="21" mode="inline"/>
            <component :is="item.icon" v-else :size="21" :stroke-width="1.9"/>
            <span>{{ item.label }}</span>
          </RouterLink>
        </div>
      </nav>

      <div v-if="portal && !access.available && !access.work" class="access-note">
        <div><LockKeyhole :size="14"/>{{lockText}}</div>
        <span>{{lockHint}}</span>
        <button v-if="state==='error'" @click="refresh()">重新核验</button>
        <button v-else-if="state==='ready'" @click="navigate('profile')">查看我的权限</button>
      </div>
      <div class="sidebar-foot">
        <span class="status-dot" :class="{offline:serviceAvailable===false}" />
        <div><b>{{serviceAvailable===false?'服务异常':portal?'资产服务在线':'本地数据服务'}}</b>
          <small>{{serviceAvailable===false?'请检查服务日志':desktop?'本机合成环境':'DataControl'}}</small></div>
      </div>
    </aside>

    <div class="workspace">
      <header class="topbar">
        <div class="top-left">
          <button class="collapse-nav" :aria-label="navCollapsed ? '展开侧边栏' : '折叠侧边栏'" :title="navCollapsed ? '展开导航' : '收起导航'" @click="navCollapsed=!navCollapsed"><PanelLeftClose :size="19"/></button>
          <button class="icon-button mobile-menu" aria-label="展开导航" @click="mobileNavOpen=true"><Menu :size="18"/></button>
          <button v-if="portal ? portal !== 'home' : route.name !== 'home'" class="icon-button" aria-label="返回" @click="back"><ArrowLeft :size="18" /></button>
          <nav v-if="portal && (portal==='assets'||portal==='search')" aria-label="面包屑" class="portal-path">
            <button @click="navigate('home')">首页</button><ChevronRight :size="14"/>
            <template v-if="datasetOpen">
              <button @click="emit('returnToList')">{{sections[portal].label}}</button><ChevronRight :size="14"/>
              <span class="crumb" aria-current="page">数据集详情</span>
            </template>
            <span v-else class="crumb" aria-current="page">{{sections[portal].label}}</span>
          </nav>
          <nav v-else-if="!portal && (route.name==='catalog'||route.name==='dataset')" aria-label="面包屑" class="portal-path">
            <RouterLink to="/">首页</RouterLink><ChevronRight :size="14"/>
            <template v-if="route.name==='dataset'">
              <RouterLink :to="catalogPath">数据集目录</RouterLink><ChevronRight :size="14"/>
            </template>
            <span class="crumb" aria-current="page">{{route.meta.title}}</span>
          </nav>
          <template v-else>
            <template v-if="portal">
              <span class="section-name">{{sectionName}}</span><ChevronRight class="crumb-arrow" :size="15"/>
            </template>
            <AssetIcon v-else :type="breadcrumbType" :size="17" mode="inline"/>
            <span class="crumb">{{ portal ? sections[portal].label : route.meta.title || '工作台' }}</span>
          </template>
        </div>
        <button v-if="portal!=='home'" class="command" aria-label="打开全局资产搜索" @click="commandOpen=true">
          <Search :size="17" /><span>搜索数据集、字段、指标、码表…</span><kbd>{{ isMac ? '⌘ K' : 'Ctrl K' }}</kbd>
        </button>
        <div class="top-actions" :class="{'home-actions':portal==='home'}">
          <button v-if="portal && access.available" class="soft-action" @click="navigate('agent')"><Sparkles :size="17" />智能问数</button>
          <RouterLink v-else-if="!portal" to="/agent" class="soft-action"><Sparkles :size="17" />智能问数</RouterLink>
          <button v-if="portal" class="icon-button inbox-trigger" title="工作提醒" aria-label="工作提醒" @click="inbox=true"><Bell :size="18"/></button>
          <button v-if="portal" class="icon-button help-link" title="使用说明" aria-label="使用说明" @click="help=true"><CircleHelp :size="17"/></button>
          <a v-else class="icon-button help-link" title="使用说明" aria-label="使用说明" href="https://github.com/Hunter-ZK/DataControl/blob/main/README.md" target="_blank" rel="noopener noreferrer"><CircleHelp :size="17"/></a>
          <el-dropdown>
            <button class="user-trigger" aria-label="用户菜单" :title="identityTitle">
              <span class="avatar">{{initial || userInitial}}</span>
              <span v-if="portal" class="identity"><b v-if="department">{{department}}</b><span>{{displayRole}}</span></span>
              <ChevronDown v-if="portal" :size="15"/>
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-if="portal" disabled>{{identityTitle}}</el-dropdown-item>
                <template v-if="portal">
                  <el-dropdown-item v-for="key in accountItems" :key="key" @click="navigate(key)">{{sections[key].label}}</el-dropdown-item>
                </template>
                <el-dropdown-item v-else @click="router.push('/profile')">个人中心</el-dropdown-item>
                <el-dropdown-item v-if="portal && desktop" @click="switchAccount">切换身份</el-dropdown-item>
                <el-dropdown-item @click="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>
      <main ref="main"><slot><RouterView /></slot></main>
      <AssetAgentDrawer v-if="!portal"/>
    </div>
    <el-drawer v-model="mobileNavOpen" title="DataControl 导航" direction="ltr" size="min(300px,85vw)">
      <div v-if="portal" class="mobile-links">
        <button v-for="entry in groups.flatMap(g=>g.items)" :key="entry.key" class="nav-item" :disabled="locked(entry.key)" @click="navigate(entry.key)">
          <component :is="entry.icon" :size="18"/>{{entry.label}}<small v-if="locked(entry.key)">{{lockText}}</small>
        </button>
      </div>
      <div v-else class="mobile-links">
        <RouterLink v-for="item in mobileLinks" :key="item.to" :to="item.to" @click="mobileNavOpen=false">
          <AssetIcon v-if="'assetType' in item && item.assetType" :type="String(item.assetType)" :size="18" mode="inline"/>
          <component :is="item.icon" v-else :size="18"/>{{item.label}}
        </RouterLink>
      </div>
    </el-drawer>
    <el-dialog v-if="portal" v-model="inbox" destroy-on-close title="工作提醒" width="min(470px,94vw)">
      <PortalAttention v-if="inbox" @navigate="navigate"/>
    </el-dialog>
    <el-dialog v-if="portal" v-model="help" title="使用说明" width="min(520px,94vw)">
      <div class="help-rows">
        <p><b>全局检索</b>输入关键词后按回车，可同时核对表和字段、指标、报表项、码表和制度。只想按业务及数仓分层浏览，可直接进入数据集目录。</p>
        <p><b>找表与字段</b>按 {{ isMac ? '⌘ K' : 'Ctrl K' }} 搜索中文名称或物理字段名。打开资产可查看字段、直接血缘和业务规则。</p>
        <p><b>查报送口径</b>选择统计日期，打开一个表项并设为比较基准，再核对其他表项或另一统计期。</p>
        <p v-if="!access.available || !access.work"><b>带锁的功能</b>{{lockHint}} 可在个人中心查看当前账号的工作权限。</p>
        <p v-if="access.available"><b>核对取数依据</b>在表项详情中选择“交给 Data Agent”，继续核对映射或准备取数草案。</p>
        <p v-if="desktop"><b>当前使用合成数据</b>在头像菜单中切换工作身份。数据仅保存在本机，取数草案不会执行。</p>
      </div>
    </el-dialog>
    <el-dialog v-model="commandOpen" destroy-on-close title="快速查找数据资产" width="min(620px,95vw)" class="command-dialog">
      <el-input v-model="commandQuery" autofocus :maxlength="portal?128:undefined" placeholder="数据集、指标、字段或码表名称"
        @input="loadCommandSuggestions" @keydown.enter="openCommandSearch"/>
      <div v-if="availableAssetCommands.length" class="command-asset-actions">
        <div class="command-asset-heading">当前资产 · {{ activeAssetOperations?.label }}</div>
        <button v-for="item in availableAssetCommands" :key="item.id" @click="runAssetOperation(item.id)">
          <Sparkles v-if="item.group==='问 Agent'" :size="15"/>
          <FileText v-else :size="15"/>
          <span>{{item.label}}</span><small>{{item.group}}</small>
        </button>
      </div>
      <p v-if="portal && period" class="command-period">统计日 {{period}} · 按当期适用口径检索</p>
      <div class="command-results">
        <button v-for="item in commandSuggestions" :key="item.assetType+item.assetId"
          @click="chooseCommand(item)"><AssetIcon :type="item.assetType" :size="16" mode="inline"/><b>{{item.title}}</b><code>{{item.technicalName}}</code><small>{{item.assetType}}</small></button>
        <button v-if="commandQuery.trim()" @click="openCommandSearch">查看完整检索结果：{{commandQuery}}</button>
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { activeAssetOperations } from '@/composables/assetOperations'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { Bell, ChevronDown, ChevronRight, LockKeyhole, ArrowLeft, BarChart3, BookOpenCheck, Boxes, CircleGauge, CircleHelp, Database, FileText, Hash, Layers3, Menu, PanelLeftClose, Search, Sparkles, UserRound } from 'lucide-vue-next'
import { assetApi, authApi, scopedAssetApi, http, type ScopedDataset, type SearchSuggestion } from '@/api/client'
import AssetIcon from '@/components/AssetIcon.vue'
import AssetAgentDrawer from '@/components/AssetAgentDrawer.vue'

import { reportApi, today } from '@/api/scopedReports'
import PortalAttention from '@/components/PortalAttention.vue'
import { usePageRecheck } from '@/composables/usePageRecheck'
import { useCapabilities } from '@/api/portalCapabilities'
import { accountItems, groups as allGroups, sections, type NavigationRequest, type Section } from '@/api/portalNavigation'

const props=defineProps<{datasetOpen?:boolean;portal?:Section; period?:string; metricsEnabled?:boolean; initial?:string; desktop?: boolean;identity?:{username?:string;displayName?:string}}>()
const {access,state,refresh}=useCapabilities()
const groups=computed(()=>allGroups.map(g=>({...g,items:g.items.filter(i=>i.key!=='metrics'||props.metricsEnabled!==false)})))
const sectionName=computed(()=>props.portal==='search'?'数据资产':allGroups.find(g=>g.items.some(i=>i.key===props.portal))?.title || '工作空间')
const locked=(key:Section)=>key==='agent'?!(access.value.available||access.value.work):key==='work'?!access.value.work:false
const lockText=computed(()=>state.value==='checking'?'核验中':state.value==='error'?'待核验':'未开放')
const lockHint=computed(()=>state.value==='checking'?'正在核对当前工作权限。':state.value==='error'?'暂时无法确认权限。':'带锁功能未对当前账号开放。')
const inbox=ref(false)
const department=ref('')
// Use the same label as the local role picker, never as an authorization decision.
const displayRole=computed(()=>props.desktop && props.identity?.username==='reader'?'报送员':props.identity?.displayName||props.identity?.username||'个人中心')
const identityTitle=computed(()=>[department.value,displayRole.value,props.identity?.username].filter(Boolean).join(' · '))
let departmentEpoch=0
async function loadDepartment(){
  if(!props.portal)return
  const id=++departmentEpoch
  try {
    const info=await scopedAssetApi.permissions()
    const names=Object.values(info.departmentNames||{})
    if(id===departmentEpoch)department.value=names.length>1?names.length+' 个授权部门':names[0]||''
  } catch {if(id===departmentEpoch)department.value=''}
}
onMounted(loadDepartment)
usePageRecheck(loadDepartment)
onBeforeUnmount(()=>{++departmentEpoch})
const emit=defineEmits<{returnToList:[];navigate:[page:Section, request?:NavigationRequest]}>()
const main=ref<HTMLElement>()
const help=ref(false)
function back(){
  if(props.portal && !String(window.history.state?.back||'').startsWith('/scoped')) navigate('home')
  else router.back()
}
function navigate(page: Section, request:NavigationRequest={}){
  inbox.value=false
  mobileNavOpen.value=false
  commandOpen.value=false
  emit('navigate',page,request)
}
function switchAccount(){window.location.assign('/__demo/roles')}
const router = useRouter()
const route = useRoute()
const catalogPath=computed(()=>{
  const previous=String(window.history.state?.back||'')
  return route.name==='dataset' && /^\/catalog(?:\?|$)/.test(previous)?previous:'/catalog'
})
const mobileNavOpen=ref(false)
const navCollapsed=ref(false)
const isMac=typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)
const breadcrumbType=computed(():string => ({
  catalog:'TABLE',dataset:'TABLE',field:'COLUMN',search:'TABLE',
  codeTables:'CODE_TABLE',codeTable:'CODE_TABLE',standards:'STANDARD',standard:'STANDARD',
  wordRoots:'WORD_ROOT',wordRoot:'WORD_ROOT',metrics:'METRIC',metric:'METRIC',
  statSystems:'STAT_SYSTEM',statSystem:'STAT_SYSTEM',
} as Record<string,string>)[String(route.name)]||'CATALOG')
const commandOpen=ref(false)
const commandQuery=ref('')
const commandSuggestions=ref<SearchSuggestion[]>([])
const availableAssetCommands=computed(()=>activeAssetOperations.value?.path===route.fullPath
  && !!activeAssetOperations.value.scoped===!!props.portal
  ? activeAssetOperations.value.actions.filter(item=>item.label.toLowerCase().includes(commandQuery.value.trim().toLowerCase()))
  : [])
function runAssetOperation(id:string) {
  const current=activeAssetOperations.value
  commandOpen.value=false
  commandQuery.value=''
  if(current?.path===route.fullPath && !!current.scoped===!!props.portal &&
      current.actions.some(action=>action.id===id))current.execute(id)
}
const serviceAvailable=ref<boolean|null>(null)
let commandEpoch=0
let lookupTimer:ReturnType<typeof setTimeout>|undefined
watch(()=>props.period,()=>{if(commandOpen.value && props.portal)void loadCommandSuggestions()})
watch(commandOpen, open=>{
  if(!open && props.portal){
    ++commandEpoch
    clearTimeout(lookupTimer)
    commandSuggestions.value=[]
    commandQuery.value=''
  }
})
watch(()=>route.fullPath,()=>{
  if(props.portal){main.value?.scrollTo(0,0);window.scrollTo(0,0)}
})
async function scopedSuggestions(q:string,epoch:number){
  const [data,items,metrics] = await Promise.allSettled([
    http.get<{data:ScopedDataset[]}>('/scoped/datasets',{params:{q,limit:5}}),
    reportApi.items({q,period:props.period || today()},0,3),
    props.metricsEnabled===false?null:http.get<{data:{id:string;name:string;code:string}[]}>('/scoped/metrics',{params:{q,period:props.period || today(),limit:3}}),
  ])
  if(epoch!==commandEpoch)return
  const tables = data.status==='fulfilled' ? data.value.data.data.map(t=>({
    assetId:t.assetId,assetType:'TABLE',title:t.bizName,technicalName:t.tableName
  })) : []
  const reports = items.status==='fulfilled' ? items.value.data.map(t=>({
    assetId:t.itemId,assetType:'REPORT',title:t.name,technicalName:t.reportCode+' · '+t.itemCode
  })) : []
  const indicators=metrics.status==='fulfilled'&&metrics.value?metrics.value.data.data.map(m=>({
    assetId:m.id,assetType:'METRIC',title:m.name,technicalName:m.code
  })):[]
  commandSuggestions.value=[...tables,...indicators,...reports]
}
const userInitial=computed(()=>{
  try {const u=JSON.parse(localStorage.getItem('datacontrol_user')||'{}') as {displayName?:string;username?:string};
    return (u.displayName||u.username||'U').slice(0,1).toUpperCase()}catch{return 'U'}
})
async function loadCommandSuggestions(){
  const q=commandQuery.value.trim(),epoch=++commandEpoch
  if(!q){commandSuggestions.value=[];return}
  if(props.portal){
    clearTimeout(lookupTimer)
    commandSuggestions.value=[]
    if(q.length<=128)lookupTimer=setTimeout(()=>void scopedSuggestions(q,epoch),180)
    return
  }
  try{const rows=await assetApi.suggest(q,7);if(epoch===commandEpoch)commandSuggestions.value=rows.filter(x=>x.assetType!=='STANDARD')}
  catch{if(epoch===commandEpoch)commandSuggestions.value=[]}
}
function chooseCommand(item:SearchSuggestion){
  commandOpen.value=false
  if(props.portal){
    if(item.assetType==='TABLE')navigate('assets',{assetId:item.assetId,period:props.period})
    else if(item.assetType==='METRIC')navigate('metrics',{metricId:item.assetId,period:props.period || today()})
    else navigate('reports',{itemId:item.assetId,period:props.period || today()})
    return
  }
  const code=item.technicalName||item.assetId
  const names:Record<string,string>={TABLE:'dataset',COLUMN:'field',METRIC:'metric',CODE_TABLE:'codeTable',STANDARD:'standard',WORD_ROOT:'wordRoot',STAT_SYSTEM:'statSystem'}
  const key:Record<string,string>={TABLE:'id',COLUMN:'id',METRIC:'code',CODE_TABLE:'no',STANDARD:'no',WORD_ROOT:'root',STAT_SYSTEM:'code'}
  const name=names[item.assetType]
  if(!name){router.push({name:'search',query:{q:code}});return}
  router.push({name,params:{[key[item.assetType]]:item.assetType==='TABLE'||item.assetType==='COLUMN'?item.assetId:code}})
}
function openCommandSearch(){
  if(props.portal)return navigate('search',{q:commandQuery.value.trim().slice(0,128)})
  commandOpen.value=false;router.push({name:'search',query:{q:commandQuery.value.trim()}})}
async function logout(){try{await authApi.logout()}catch{window.alert('服务端退出未确认，请检查连接后重试。');return}localStorage.removeItem('datacontrol_token');localStorage.removeItem('datacontrol_user');router.push({name:'login'})}

const primary = [
  { to: '/', label: '首页', icon: CircleGauge },
  { to: '/catalog', label: '数据集目录', icon: Database, assetType: 'TABLE' },
  { to: '/search', label: '资产检索', icon: Search },
  { to: '/code-tables', label: '标准码表', icon: Boxes, assetType: 'CODE_TABLE' },
  { to: '/word-roots', label: '词根索引', icon: Hash, assetType: 'WORD_ROOT' },
  { to: '/metrics', label: '业务指标', icon: BookOpenCheck, assetType: 'METRIC' },
  { to: '/agent', label: '智能问数', icon: Sparkles },
  { to: '/workbench/naming', label: '字段规范化命名', icon: FileText },
  { to: '/stat-systems', label: '统计制度', icon: FileText, assetType: 'STAT_SYSTEM' },
  { to: '/workbench/sql-test', label: 'SQL 合成测试', icon: FileText },
]
const secondary = [
  { to: '/overview', label: '数据概览', icon: BarChart3 },
  { to: '/profile', label: '个人中心', icon: UserRound },
]
const mobileLinks = computed(() => [
  ...primary,
  ...secondary,
])
const navGroups = computed(() => [
  { title: '工作空间', items: [primary[0], primary[6], primary[7], primary[9]] },
  { title: '数据发现', items: [primary[2], primary[1]] },
  { title: '数据理解', items: [primary[5], primary[3], primary[8], primary[4]] },
  { title: '其他', items: secondary },
])

function shortcut(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault(); commandOpen.value=true
  }
}
onMounted(async() => {
  window.addEventListener('keydown', shortcut)
  try { const response=await fetch('/health');serviceAvailable.value=response.ok } catch {serviceAvailable.value=false}
})
onBeforeUnmount(() => {clearTimeout(lookupTimer); window.removeEventListener('keydown', shortcut)})
</script>

<style scoped>
.shell{min-height:100vh;display:grid;grid-template-columns:var(--dc-sidebar) minmax(0,1fr);background:var(--dc-bg)}
.sidebar{position:sticky;top:0;height:100dvh;padding:0 13px 8px;background:#fff;border-right:1px solid var(--dc-border);display:flex;flex-direction:column;z-index:20;min-height:0}
.brand{display:flex;align-items:center;gap:10px;min-height:84px;padding-left:9px}
.brand-mark,.avatar,.icon-button,.collapse-nav{display:grid;place-items:center;flex:none}
.brand-mark{width:39px;height:39px;border-radius:12px;background:linear-gradient(135deg,#164cea,#429dff);box-shadow:0 4px 11px #0f66ff26;color:white}
.brand-copy,.sidebar-foot div{display:grid;gap:5px;line-height:1.2}
.brand-copy b{font-size:18px;letter-spacing:-.6px}
.brand-copy small,.sidebar-foot small{color:var(--dc-text-2);font-size:12px}
.nav{overflow-y:auto;scrollbar-width:thin;scrollbar-color:#d0dff4 transparent;min-height:0;flex:1;padding:0 1px 10px}
.nav-group+.nav-group{margin-top:clamp(5px,.9vh,12px)}
.nav-section{color:#647993;font-size:13px;font-weight:600;padding:8px 13px 5px}
.nav-item{display:flex;align-items:center;gap:12px;font-size:15px;color:#385574;min-height:clamp(36px,4.25vh,46px);padding:6px 13px;border-radius:9px;width:100%;background:transparent;border:0;text-align:left;cursor:pointer;margin:2px 0}
.nav-item svg{color:#587698;flex:none}
.nav-item:not(:disabled):not(.unavailable):hover,.icon-button:hover,.collapse-nav:hover,.user-trigger:hover,.command:hover{color:var(--dc-primary);background:#f2f6ff}
.nav-item.router-link-exact-active{background:linear-gradient(100deg,#e7efff,#f1f6ff);color:var(--dc-primary);box-shadow:inset 3px 0 var(--dc-primary);font-weight:650}
.nav-item.router-link-exact-active svg{color:inherit}
.nav-item.unavailable,.nav-item:disabled{color:#6b7f97;cursor:help;gap:9px}
.unavailable svg:last-of-type{margin-left:auto}
.unavailable small{display:none}
.access-note{display:grid;gap:5px;padding:11px 12px;margin:6px 0 12px;font-size:12px;color:var(--dc-text-2);background:#f4f7fc;border-radius:10px}
.access-note div{display:flex;align-items:center;gap:6px;font-weight:650}
.access-note button{cursor:pointer;padding:0;text-align:left;color:var(--dc-primary);background:none;border:0}
.sidebar-foot{display:flex;align-items:center;gap:12px;border-top:1px solid var(--dc-border);margin:0 5px;padding:14px 9px}
.sidebar-foot b{font-size:13px;font-weight:600}
.status-dot{width:8px;height:8px;border-radius:50%;background:#18a47c;box-shadow:0 0 0 4px #16a37b16}
.status-dot.offline{background:var(--dc-danger)}
.workspace{min-width:0}
.topbar,.top-left,.top-actions,.command,.soft-action,.user-trigger,.identity{display:flex;align-items:center;gap:10px}
.topbar{position:sticky;top:0;height:var(--dc-topbar);padding:0 24px;gap:18px;background:rgba(255,255,255,.97);border-bottom:1px solid var(--dc-border);backdrop-filter:blur(12px);z-index:15}
.top-left,.top-actions{flex:none}
.top-left{gap:12px;font-size:14px;color:var(--dc-text-2)}
.crumb{color:var(--dc-text);font-weight:650}
.crumb-arrow{color:#88a0bc}
.section-name{border-left:1px solid var(--dc-border);padding-left:17px}
.icon-button,.collapse-nav,.user-trigger{border:0;cursor:pointer;background:none;color:#4b6689;border-radius:8px;padding:0}
.icon-button,.collapse-nav{width:32px;height:32px}
.mobile-menu{display:none}
.command{margin-left:auto;width:min(420px,32vw);min-width:40px;height:38px;border:1px solid var(--dc-border);background:#f7f9fd;border-radius:9px;color:#647996;padding:0 12px;cursor:pointer;font-size:14px}
.command span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.command kbd{margin-left:auto;padding:2px 6px;border-radius:5px;background:white;border:1px solid var(--dc-border);white-space:nowrap;font-size:12px}
.home-actions{margin-left:auto}
.soft-action{border:1px solid var(--dc-border);background:#fff;color:#264c79;border-radius:9px;font-size:14px;font-weight:550;gap:7px;cursor:pointer;padding:7px 12px}
.soft-action:hover{border-color:#9ab8f8;color:var(--dc-primary)}
.top-actions{gap:6px}
.user-trigger{padding:3px 5px;gap:8px;font-size:14px}
.avatar{width:34px;height:34px;border-radius:50%;background:#e6efff;color:#225ac8;font-size:15px;font-weight:650}
.identity b{color:var(--dc-text);font-weight:650}
.identity>*{max-width:11em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mobile-links{display:grid;gap:5px}
.mobile-links a{display:flex;align-items:center;gap:12px;padding:11px;border-radius:9px;color:var(--dc-text)}
.help-rows b{display:block;margin-bottom:3px;color:var(--dc-text)}
.help-rows p{margin:0 0 16px;line-height:1.7;color:var(--dc-text-2)}
.shell.is-collapsed{grid-template-columns:76px minmax(0,1fr)}
.is-collapsed .brand-copy,.is-collapsed .nav-item span,.is-collapsed .sidebar-foot div,.is-collapsed .nav-section,.is-collapsed .access-note{display:none}
.is-collapsed .brand,.is-collapsed .nav-item,.is-collapsed .sidebar-foot{justify-content:center;padding-left:0;padding-right:0}
.is-collapsed .collapse-nav{transform:rotate(180deg)}
.is-collapsed .unavailable svg:last-of-type{display:none}
.sidebar:has(.access-note) .nav-item{min-height:clamp(33px,3.9vh,46px)}
@media(max-height:1000px){.sidebar:has(.access-note) .nav-item{min-height:34px;padding-block:5px}.sidebar:has(.access-note) .nav-section{padding-block:4px}.access-note{padding:8px 10px;margin-bottom:6px}.access-note div{display:none}}
@media(max-height:940px){.nav-item{min-height:36px;padding-block:5px}.nav-group+.nav-group{margin-top:4px}.nav-section{padding-block:4px}.brand{min-height:72px}.sidebar-foot{padding:10px 9px}.access-note{padding:7px 10px;gap:2px}.access-note div{display:none}}
@media(max-height:850px){.sidebar:has(.access-note) .nav-item{min-height:32px;padding-block:4px}.sidebar:has(.access-note) .sidebar-foot{display:none}.nav-item{min-height:32px;padding-block:4px}.sidebar-foot small{display:none}.nav-group+.nav-group{margin-top:0}.sidebar-foot{padding-block:8px}}
@media(max-width:1080px){.shell{grid-template-columns:76px minmax(0,1fr)}.brand-copy,.sidebar .nav-item span,.sidebar-foot div,.nav-section,.access-note,.collapse-nav,.unavailable svg:last-of-type{display:none}.brand,.sidebar .nav-item,.sidebar-foot{justify-content:center;padding-left:0;padding-right:0}.section-name{border:0;padding:0}.topbar{gap:10px;padding:0 14px}.top-actions .soft-action{display:none}.top-left{gap:8px}}
@media(max-width:820px){.shell,.shell.is-collapsed{display:block}.sidebar,.section-name,.crumb-arrow,.command kbd{display:none}.mobile-menu{display:grid}.command{flex:1}.top-actions{margin-left:auto}.identity b{display:none}.identity>*{max-width:8em}}
@media(max-width:620px){.topbar{padding:0 9px;gap:5px}.top-left,.top-actions{gap:2px}.command span,.help-link,.user-trigger>svg{display:none}.command{flex:0 0 32px;min-width:32px;border:0;background:none;padding:0;justify-content:center}.identity>*{max-width:5em;font-size:13px}.avatar{width:28px;height:28px;font-size:13px}.user-trigger{gap:5px}.crumb{margin-left:3px}.mobile-links .nav-item{justify-content:flex-start}}
@media(max-width:370px){.identity{display:none}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
.command-asset-actions{border:1px solid var(--dc-border);border-radius:11px;background:var(--dc-surface-soft);margin-top:12px;padding:9px;max-height:320px;overflow:auto}.command-asset-heading{font-size:12px;font-weight:700;color:var(--dc-text-2);padding:5px 10px 9px}.command-asset-actions button{width:100%;display:flex;align-items:center;gap:10px;background:transparent;border:0;border-radius:8px;padding:10px;text-align:left;color:var(--dc-text);font-size:13px;cursor:pointer}.command-asset-actions button:hover{background:var(--dc-surface);color:var(--dc-primary)}.command-asset-actions button small{margin-left:auto;color:var(--dc-text-3)}
 .command-results{display:grid;gap:4px;max-height:340px;overflow:auto;margin-top:12px;}
 .command-results button{display:flex;align-items:center;gap:9px;padding:12px 8px;border:0;border-radius:7px;background:white;color:var(--dc-text);text-align:left;cursor:pointer;}
 .command-results button:hover{background:var(--dc-primary-soft);}
 .command-results button code{color:var(--dc-text-2);font-size:12px;}
 .command-results button small{margin-left:auto;color:var(--dc-text-3);font-size:12px;}
.portal-path{display:flex;align-items:center;gap:8px;color:#8597ad;white-space:nowrap}
.portal-path :is(button,a){font:inherit;font-size:14px;color:#486182;cursor:pointer;padding:6px 0;border:0;background:none}
.portal-path :is(button,a):hover{text-decoration:underline;color:var(--dc-primary)}
@media(max-width:680px){.portal-path :is(button,a):first-child,.portal-path svg:nth-child(2){display:none}}
@media(max-width:520px){.portal-path:has(:is(button,a):nth-child(3)) :is(.crumb,svg){display:none}}
</style>
