<template>
  <div class="shell" :class="{ 'is-collapsed': navCollapsed }">
    <aside class="sidebar">
      <RouterLink class="brand" :to="portal ? '/scoped' : '/'">
        <span class="brand-mark"><Layers3 :size="21" :stroke-width="2.2"/></span>
        <span class="brand-copy"><b>DataControl</b><small>数据资产与智能工作台</small></span>
      </RouterLink>

      <button class="collapse-nav" :aria-label="navCollapsed ? '展开侧边栏' : '折叠侧边栏'" :title="navCollapsed ? '展开导航' : '收起导航'" @click="navCollapsed=!navCollapsed"><PanelLeftClose :size="16"/></button>
      <nav v-if="portal" class="nav scoped-nav" aria-label="主导航">
        <div v-for="group in groups" :key="group.title" class="nav-group">
          <div class="nav-section">{{group.title}}</div>
          <button v-for="entry in group.items" :key="entry.key" type="button" class="nav-item"
            :title="entry.label" :aria-label="entry.label" :aria-current="portal===entry.key?'page':undefined"
            :class="{'router-link-exact-active': portal===entry.key}" @click="navigate(entry.key)">
            <AssetIcon v-if="'type' in entry" :type="entry.type" :size="21" mode="inline"/>
            <component v-else :is="entry.icon" :size="21" :stroke-width="1.9"/>
            <span>{{ entry.label }}</span>
          </button>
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

      <div class="sidebar-foot">
        <span class="status-dot" :class="{offline:serviceAvailable===false}" />
        <div><b>{{serviceAvailable===false?'服务异常':portal?'资产服务在线':'本地数据服务'}}</b>
          <small>{{serviceAvailable===false?'请检查服务日志':'DataControl'}}</small></div>
      </div>
    </aside>

    <div class="workspace">
      <header class="topbar">
        <div class="top-left">
          <button class="icon-button mobile-menu" aria-label="展开导航" @click="mobileNavOpen=true"><Menu :size="18"/></button>
          <button v-if="portal ? portal !== 'home' : route.name !== 'home'" class="icon-button" aria-label="返回" @click="back"><ArrowLeft :size="18" /></button>
          <AssetIcon :type="breadcrumbType" :size="17" mode="inline"/>
          <span class="crumb">{{ portal ? sections[portal].label : route.meta.title || '工作台' }}</span>
        </div>
        <button class="command" aria-label="打开全局资产搜索" @click="commandOpen=true">
          <Search :size="17" /><span>搜索数据集、字段、指标、标准…</span><kbd>{{ isMac ? '⌘ K' : 'Ctrl K' }}</kbd>
        </button>
        <div class="top-actions">
          <button v-if="portal && access.available" class="soft-action" @click="navigate('agent')"><Sparkles :size="17" />智能问数</button>
          <RouterLink v-else-if="!portal" to="/agent" class="soft-action"><Sparkles :size="17" />智能问数</RouterLink>
          <button v-if="portal" class="icon-button help-link" title="使用说明" aria-label="使用说明" @click="help=true"><CircleHelp :size="17"/></button>
          <a v-else class="icon-button help-link" title="使用说明" aria-label="使用说明" href="https://github.com/Hunter-ZK/DataControl/blob/main/README.md" target="_blank" rel="noopener noreferrer"><CircleHelp :size="17"/></a>
          <el-dropdown>
            <button class="avatar user-trigger" aria-label="用户菜单">{{initial || userInitial}}</button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item @click="portal ? navigate('profile') : router.push('/profile')">个人中心</el-dropdown-item>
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
        <button v-for="entry in groups.flatMap(g=>g.items)" :key="entry.key" class="nav-item" @click="navigate(entry.key)">
          <component :is="entry.icon" :size="18"/>{{entry.label}}
        </button>
      </div>
      <div v-else class="mobile-links">
        <RouterLink v-for="item in mobileLinks" :key="item.to" :to="item.to" @click="mobileNavOpen=false">
          <AssetIcon v-if="'assetType' in item && item.assetType" :type="String(item.assetType)" :size="18" mode="inline"/>
          <component :is="item.icon" v-else :size="18"/>{{item.label}}
        </RouterLink>
      </div>
    </el-drawer>
    <el-dialog v-if="portal" v-model="help" title="使用说明" width="min(520px,94vw)">
      <div class="help-rows">
        <p><b>找表与字段</b>按 {{ isMac ? '⌘ K' : 'Ctrl K' }} 搜索中文名称或物理字段名。打开资产可查看字段、直接血缘和业务规则。</p>
        <p><b>查报送口径</b>选择统计日期，打开一个表项并设为比较基准，再核对其他表项或另一统计期。</p>
        <p><b>核对取数依据</b>在表项详情中选择“交给 Data Agent”，继续核对映射或准备取数草案。</p>
        <p v-if="desktop"><b>当前使用合成数据</b>在头像菜单中切换工作身份。数据仅保存在本机，取数草案不会执行。</p>
      </div>
    </el-dialog>
    <el-dialog v-model="commandOpen" destroy-on-close title="快速查找数据资产" width="min(620px,95vw)" class="command-dialog">
      <el-input v-model="commandQuery" autofocus placeholder="数据集、指标、字段或标准名称"
        @input="loadCommandSuggestions" @keydown.enter="openCommandSearch"/>
      <div v-if="availableAssetCommands.length" class="command-asset-actions">
        <div class="command-asset-heading">当前资产 · {{ activeAssetOperations?.label }}</div>
        <button v-for="item in availableAssetCommands" :key="item.id" @click="runAssetOperation(item.id)">
          <Sparkles v-if="item.group==='问 Agent'" :size="15"/>
          <FileText v-else :size="15"/>
          <span>{{item.label}}</span><small>{{item.group}}</small>
        </button>
      </div>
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
import { ArrowLeft, BarChart3, BookOpenCheck, Boxes, CircleGauge, CircleHelp, Database, FileText, Hash, Layers3, Menu, PanelLeftClose, Search, Sparkles, UserRound } from 'lucide-vue-next'
import { assetApi, authApi, http, type ScopedDataset, type SearchSuggestion } from '@/api/client'
import AssetIcon from '@/components/AssetIcon.vue'
import AssetAgentDrawer from '@/components/AssetAgentDrawer.vue'

import { reportApi, today } from '@/api/scopedReports'
import { useCapabilities } from '@/api/portalCapabilities'
import { groups as allGroups, sections, type NavigationRequest, type Section } from '@/api/portalNavigation'

const props=defineProps<{portal?:Section; metricsEnabled?:boolean; initial?:string; desktop?: boolean}>()
const {access}=useCapabilities()
const groups=computed(()=>allGroups.map(g=>({...g,items:g.items.filter(i=>(i.key!=='metrics'||props.metricsEnabled!==false)&&(i.key!=='agent'||access.value.available||access.value.work))})))
const emit=defineEmits<{navigate:[page:Section, request?:NavigationRequest]}>()
const main=ref<HTMLElement>()
const help=ref(false)
function back(){
  if(props.portal && !String(window.history.state?.back||'').startsWith('/scoped')) navigate('home')
  else router.back()
}
function navigate(page: Section, request:NavigationRequest={}){
  mobileNavOpen.value=false
  commandOpen.value=false
  emit('navigate',page,request)
}
function switchAccount(){window.location.assign('/__demo/roles')}
const router = useRouter()
const route = useRoute()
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
    reportApi.items({q,period:today()},0,3),
    props.metricsEnabled===false?null:http.get<{data:{id:string;name:string;code:string}[]}>('/scoped/metrics',{params:{q,period:today(),limit:3}}),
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
  try{const rows=await assetApi.suggest(q,7);if(epoch===commandEpoch)commandSuggestions.value=rows}
  catch{if(epoch===commandEpoch)commandSuggestions.value=[]}
}
function chooseCommand(item:SearchSuggestion){
  commandOpen.value=false
  if(props.portal){
    if(item.assetType==='TABLE')navigate('assets',{assetId:item.assetId})
    else if(item.assetType==='METRIC')navigate('metrics',{metricId:item.assetId,period:today()})
    else navigate('reports',{itemId:item.assetId,period:today()})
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
  { to: '/catalog', label: '资产目录', icon: Database, assetType: 'TABLE' },
  { to: '/search', label: '资产检索', icon: Search },
  { to: '/code-tables', label: '标准码表', icon: Boxes, assetType: 'CODE_TABLE' },
  { to: '/word-roots', label: '词根索引', icon: Hash, assetType: 'WORD_ROOT' },
  { to: '/metrics', label: '业务指标', icon: BookOpenCheck, assetType: 'METRIC' },
  { to: '/agent', label: '智能问数', icon: Sparkles },
  { to: '/workbench/naming', label: '字段规范化命名', icon: FileText },
  { to: '/standards', label: '数据标准', icon: BookOpenCheck, assetType: 'STANDARD' },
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
  { title: '工作空间', items: [primary[0], primary[6], primary[7], primary[10]] },
  { title: '数据发现', items: [primary[2], primary[1]] },
  { title: '数据理解', items: [primary[5], primary[8], primary[3], primary[9], primary[4]] },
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
.shell{min-height:100vh;display:grid;grid-template-columns:var(--dc-sidebar) minmax(0,1fr)}.sidebar{position:sticky;top:0;height:100vh;padding:20px 14px 16px;background:linear-gradient(180deg,#f2f9fd 0%,#edf6fb 100%);border-right:1px solid #dcebf4;display:flex;flex-direction:column;z-index:20}.brand{height:52px;padding:4px 8px;display:flex;align-items:center;gap:10px}.brand-mark{width:34px;height:34px;border-radius:11px;display:grid;place-items:center;background:linear-gradient(135deg,#78c8df,#459ec9);color:#fff;font-weight:800;box-shadow:0 8px 20px rgba(68,155,198,.2)}.brand-copy{display:grid;line-height:1.15}.brand-copy b{font-size:15px}.brand-copy small{font-size:12px;letter-spacing:.13em;margin-top:4px;color:#7c9aab}.nav{margin-top:16px;display:grid;gap:4px}.nav-item{display:flex;align-items:center;gap:11px;padding:10px 12px;border-radius:10px;color:#58798c;font-size:13px;transition:.16s ease}.nav-item:hover{background:rgba(255,255,255,.72);color:#2a708f}.nav-item.router-link-exact-active{background:#fff;color:#227da7;font-weight:700;box-shadow:0 6px 18px rgba(49,117,151,.07)}.nav-divider{height:1px;background:#d7e8f1;margin:10px 8px}.sidebar-foot{margin-top:auto;padding:12px;display:flex;gap:9px;align-items:center;border-top:1px solid #d8e9f2}.status-dot{width:8px;height:8px;border-radius:50%;background:#43a87e;box-shadow:0 0 0 4px rgba(67,168,126,.1)}.sidebar-foot div{display:grid}.sidebar-foot b{font-size:11px}.sidebar-foot small{font-size:12px;color:#86a0af;margin-top:2px}.workspace{min-width:0}.topbar{position:sticky;top:0;height:var(--dc-topbar);padding:0 24px;display:flex;align-items:center;gap:18px;background:rgba(255,255,255,.86);border-bottom:1px solid var(--dc-border);backdrop-filter:blur(18px);z-index:15}.top-left{display:flex;align-items:center;gap:9px;min-width:160px}.crumb{font-size:13px;font-weight:700}.icon-button{width:32px;height:32px;border:1px solid var(--dc-border);background:#fff;border-radius:9px;color:#55798d;display:grid;place-items:center;cursor:pointer}.command{margin-left:auto;width:min(430px,38vw);height:38px;border:1px solid #d8e8f1;border-radius:11px;background:#fafdff;color:#7c92a1;display:flex;align-items:center;gap:9px;padding:0 12px;cursor:pointer}.command span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.command kbd{margin-left:auto;padding:2px 6px;border-radius:6px;background:#fff;border:1px solid #dce8ef;color:#78909e}.top-actions{display:flex;align-items:center;gap:9px}.soft-action{display:flex;align-items:center;gap:6px;font-size:12px;color:#2d7696;background:#eef8fc;padding:8px 11px;border-radius:9px}.avatar{width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:#dff1f8;color:#2d7898;font-weight:800}@media(max-width:1080px){.shell{grid-template-columns:78px minmax(0,1fr)}.sidebar{padding:18px 10px}.brand-copy,.nav-item span,.sidebar-foot div{display:none}.brand{justify-content:center;padding:0}.nav-item{justify-content:center;padding:11px}.sidebar-foot{justify-content:center}.top-left{min-width:auto}.command{width:min(420px,48vw)}}@media(max-width:820px){.shell{display:block}.sidebar{display:none}.topbar{padding:0 14px}.command{width:auto;flex:1}.top-actions .soft-action{display:none}}@media(max-width:560px){.command span,.command kbd{display:none}.command{flex:0 0 40px;padding:0;justify-content:center}.crumb{max-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
 .nav-section {font-size:12px;color:var(--dc-text-3);padding:12px 10px 3px;font-weight:700;letter-spacing:.03em;}
 .mobile-menu{display:none;}
 .status-dot.offline{background:var(--dc-danger);}
 .user-trigger{border:0;cursor:pointer;}
 .mobile-links{display:grid;gap:5px;}
 .mobile-links a{display:flex;align-items:center;gap:12px;padding:11px;border-radius:9px;color:var(--dc-text);}
 .mobile-links a.router-link-active{background:var(--dc-primary-soft);color:var(--dc-primary);}
 .command-asset-actions{border:1px solid var(--dc-border);border-radius:11px;background:var(--dc-surface-soft);margin-top:12px;padding:9px;max-height:320px;overflow:auto}.command-asset-heading{font-size:12px;font-weight:700;color:var(--dc-text-2);padding:5px 10px 9px}.command-asset-actions button{width:100%;display:flex;align-items:center;gap:10px;background:transparent;border:0;border-radius:8px;padding:10px;text-align:left;color:var(--dc-text);font-size:13px;cursor:pointer}.command-asset-actions button:hover{background:var(--dc-surface);color:var(--dc-primary)}.command-asset-actions button small{margin-left:auto;color:var(--dc-text-3)}
 .command-results{display:grid;gap:4px;max-height:340px;overflow:auto;margin-top:12px;}
 .command-results button{display:flex;align-items:center;gap:9px;padding:12px 8px;border:0;border-radius:7px;background:white;color:var(--dc-text);text-align:left;cursor:pointer;}
 .command-results button:hover{background:var(--dc-primary-soft);}
 .command-results button code{color:var(--dc-text-2);font-size:12px;}
 .command-results button small{margin-left:auto;color:var(--dc-text-3);font-size:12px;}
 @media(max-width:820px){.mobile-menu{display:grid;}}
 .shell.is-collapsed{grid-template-columns:76px minmax(0,1fr)}
 .shell.is-collapsed .sidebar{padding-left:10px;padding-right:10px}
 .shell.is-collapsed .brand-copy,.shell.is-collapsed .nav-item span,.shell.is-collapsed .sidebar-foot div,.shell.is-collapsed .nav-section{display:none}
 .shell.is-collapsed .brand,.shell.is-collapsed .nav-item,.shell.is-collapsed .sidebar-foot{justify-content:center}
 .collapse-nav{align-self:flex-end;border:1px solid var(--dc-border);border-radius:8px;background:#fff;color:var(--dc-primary);display:grid;place-items:center;width:28px;height:28px;cursor:pointer}
 .shell.is-collapsed .collapse-nav{align-self:center;transform:rotate(180deg)}
 .sidebar{background:#f8fbff;border-right-color:var(--dc-border)}
 .nav-item.router-link-exact-active{background:var(--dc-primary-soft);color:var(--dc-primary);box-shadow:none}
 .nav-item.router-link-exact-active:before{content:'';position:absolute;left:0;width:3px;height:22px;background:var(--dc-primary);border-radius:3px}
 .nav-item{position:relative}
 .command{background:#f8fbff;border-color:var(--dc-border)}
 .help-link{display:grid;flex:none}
 .soft-action{background:var(--dc-primary-soft);color:var(--dc-primary)}
 .brand-mark{background:linear-gradient(140deg,#2563eb,#60a5fa);box-shadow:0 2px 9px rgba(37,99,235,.12)}
 .topbar{background:rgba(255,255,255,.96);backdrop-filter:blur(12px)}
 @media(max-width:820px){.collapse-nav{display:none}.shell.is-collapsed{display:block}}
 
/* Atlas shell refinements: quiet canvas, clear focus, consistent icon rhythm. */
.shell{background:var(--dc-bg)}
.sidebar{background:#fff;border-right:1px solid var(--dc-border);padding:20px 12px 16px}
.brand{gap:11px;padding:0 12px;height:54px}
.brand-mark{width:37px;height:37px;border-radius:11px;background:#2563eb;box-shadow:0 5px 12px rgba(37,99,235,.14)}
.brand-copy b{color:#1b3353;font-size:16px;letter-spacing:-.025em}
.brand-copy small{font-size:12px;letter-spacing:0;margin-top:4px;color:#8b9db3}
.nav{display:block;margin-top:18px}
.nav-group{margin-bottom:12px}
.nav-section{font-size:12px;color:#94a3b7;padding:9px 13px 6px;letter-spacing:.035em;font-weight:680}
.nav-item{min-height:41px;border-radius:9px;margin:2px 0;gap:12px;color:#5a708e;padding:9px 12px;font-size:13px;font-weight:560}
.nav-item:hover{background:#f5f8fe;color:#245cce}
.nav-item.router-link-exact-active{background:#edf4ff;color:#1f59d6;box-shadow:inset 3px 0 #2563eb;font-weight:710}
.nav-item.router-link-exact-active:before{display:none}
.collapse-nav{margin:8px 0 1px;align-self:flex-end;border:0;background:transparent;color:#8ca0b9}
.collapse-nav:hover{background:#f0f5fd;color:#2563eb}
.sidebar-foot{border-top:1px solid var(--dc-border);margin:0 6px;padding:16px 6px}
.topbar{background:rgba(255,255,255,.97);height:64px;padding:0 26px;border-bottom:1px solid var(--dc-border)}
.top-left{min-width:188px;gap:10px}
.crumb{font-size:13px;color:#233954}
.command{height:38px;border-radius:9px;background:#f7f9fd;border-color:var(--dc-border);color:#7f90a9}
.command:hover{border-color:#c0d3f4;background:#fff}
.soft-action{font-size:12px;font-weight:700;border-radius:8px;padding:9px 12px}
.avatar{background:#e7f0ff;color:#235ac7}
.shell.is-collapsed .nav-section{display:none}
.shell.is-collapsed .nav-group{margin-bottom:12px}
.shell.is-collapsed .nav-item{justify-content:center}
@media(max-width:1080px){.nav-section{display:none}.nav-group{margin-bottom:13px}}
@media(max-width:820px){.top-left{min-width:0}}

/* Visual hierarchy: active navigation is a vivid anchored rail, not a pale text row. */
.shell{background:transparent}
.sidebar{background:linear-gradient(180deg,#fdfefe 0%,#f7fbff 100%);border-right:1px solid #d6e5f6;box-shadow:4px 0 26px rgba(38,83,153,.035)}
.brand{height:67px}
.brand-mark{width:46px;height:46px;border-radius:14px;background:linear-gradient(145deg,#2767eb,#4aa1fa);box-shadow:0 9px 24px rgba(37,99,235,.23)}
.brand-copy b{font-size:19px;color:#14294d}
.brand-copy small{font-size:12px;color:#8496ae}
.nav-section{font-size:12px;font-weight:790;color:#92a0b5;padding:15px 14px 7px}
.nav-item{min-height:49px;padding:12px 14px;font-size:14px;font-weight:590;border-radius:11px;gap:13px}
.nav-item:hover{background:#eaf3ff}
.nav-item.router-link-exact-active{background:linear-gradient(95deg,#e7f1ff,#f1f7ff);color:#195bd0;box-shadow:inset 4px 0 #3274ed,0 4px 13px rgba(42,93,172,.08)}
.topbar{background:rgba(255,255,255,.96);border-bottom:1px solid #d4e2f4;box-shadow:0 3px 15px rgba(30,75,153,.045)}
.command{border:1px solid #d4e1f4;background:#f1f6fe;height:42px;border-radius:11px}
.command:hover{background:white;border-color:#a7c5f5}
.soft-action{background:linear-gradient(105deg,#2767ec,#4485f2);color:white!important;border:0;border-radius:9px;padding:11px 15px;font-size:13px;box-shadow:0 6px 17px rgba(37,99,235,.17)}
.soft-action:hover{filter:brightness(1.045)}
.crumb{font-size:14px;font-weight:680}
.sidebar-foot{background:rgba(240,246,255,.67);border-radius:10px}

.nav{overflow-y:auto;scrollbar-width:thin;scrollbar-color:#d0dff4 transparent;min-height:0}.sidebar{min-height:0}.mobile-links a{font-size:14px}.command-results button{font-size:14px}.command-results code{font-size:12px}
button.nav-item{background:none;border:none;cursor:pointer;width:100%;text-align:left}
button.nav-item:hover{background:#eaf3ff}
button.nav-item.router-link-exact-active{background:linear-gradient(95deg,#e7f1ff,#f1f7ff)}
button.soft-action{cursor:pointer}
.help-rows b{display:block;margin-bottom:3px;color:var(--dc-text)}
.help-rows p{margin:0 0 16px;line-height:1.7;color:var(--dc-text-2)}
/* Keep the portal account and overview visible after adding the metric and code directories. */
.scoped-nav{margin-top:8px}
.scoped-nav .nav-group{margin-bottom:6px}
.scoped-nav .nav-section{padding:9px 13px 4px}
.scoped-nav .nav-item{min-height:clamp(36px,4.6vh,49px);padding:7px 14px}
@media(max-height:800px){
  .scoped-nav .nav-section{padding:4px 13px 2px}
  .scoped-nav .nav-item{min-height:34px;padding:5px 14px}
  .scoped-nav .nav-group{margin-bottom:4px}
}
</style>
