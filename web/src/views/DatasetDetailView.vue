<template>
  <div class="dc-page" :class="{authorized:!!scoped}"><div class="dc-container">
    <button class="dc-back" @click="scoped ? emit('back') : router.back()"><ArrowLeft :size="16"/>{{scoped?(backLabel||'返回检索结果'):'返回资产列表'}}</button>
    <slot name="context"/>
    <section v-if="data" class="detail-head dc-card">
      <div class="head-main">
        <div class="heading-copy">
          <div class="head-tags">
            <h1>{{data.tableName}}</h1>
            <span v-if="data.layerCode" class="dc-chip" :data-layer="data.layerCode">{{data.layerCode}}</span>
            <span v-if="data.status" class="status" :class="{online:data.status==='ONLINE'}">
              <CircleCheck v-if="data.status==='ONLINE'" :size="13"/><Clock3 v-else :size="13"/>{{data.status==='ONLINE'?'在用':data.status}}
            </span>
          </div>
          <div class="tech-row">
            <span>{{data.bizName}}</span>
            <CorrectionForm v-if="scoped && !readOnly" :name="scoped.tableName" :target="{kind:'table',targetId:scoped.assetId}"/>
          </div>
        </div>
      </div>
      <AssetOperationBar kind="TABLE" :scoped="!!scoped" :read-only="readOnly" :validate="validate" @operation="operation" :asset="data" :columns="exportColumns" :columns-complete="columnsComplete"/>
    </section>

    <section v-if="data" class="meta-strip dc-card" aria-label="数据集概要">
      <div><span><FolderKanban :size="13"/>主业务分类</span><b>{{data.catalogName||data.catalogCode||'待补充'}}</b></div>
      <div><span><Building2 :size="13"/>指导处室</span><b>{{inventory.office||'待补充'}}</b></div>
      <div><span><RefreshCw :size="13"/>更新频率</span><b>{{data.updateFreq||'待补充'}}</b>
        <small v-if="inventory.updateMode">更新方式 {{inventory.updateMode}}</small></div>
      <div><span><Clock3 :size="13"/>最后更新时间</span><b :title="fullTime(data.dataUpdatedAt)">{{shortDate(data.dataUpdatedAt)}}</b>
        <small v-if="changes[0]?.changeDate">元数据变更 {{shortDate(changes[0].changeDate)}}</small></div>
      <div><span><UserCheck :size="13"/>维护责任人</span><b>{{[data.bizOwner,data.techOwner].filter(Boolean).join(' / ')||'待补充'}}</b></div>
    </section>
    <div v-if="data" class="detail-layout wide">
      <section class="dc-card detail-main">
        <nav ref="tabs" class="dataset-tabs" aria-label="数据集详情页签" role="tablist">
          <i class="active-line" aria-hidden="true" :style="underline"/>
          <button v-for="([id,title],index) in panes" :key="id" :id="'asset-tab-'+id" role="tab" type="button"
            :aria-controls="'asset-panel-'+id" :aria-selected="id===tab" :tabindex="id===tab?0:-1"
            @click="tab=id" @keydown="moveTab($event,index)">
            <component :is="paneIcons[id]" :size="16" aria-hidden="true"/>{{ title }}
            <span v-if="id==='columns' && scoped" class="field-count" aria-hidden="true">{{columns.length}}</span>
            <span v-if="id==='changes' && changes.length" class="field-count" aria-hidden="true">{{changes.length}}{{scoped?.changesTruncated?'+':''}}</span>
          </button>
        </nav>
          <div id="asset-panel-overview" role="tabpanel" aria-labelledby="asset-tab-overview" v-show="tab==='overview'"><div class="section-block">
            <div class="inventory-layout">
              <div class="meaning">
                <h2><BookOpen :size="17"/>数据集定义 <small v-if="inventory.status">盘点状态 · {{inventory.status}}</small></h2>
                <section class="definition"><h3>用途与业务说明</h3><p>{{data.bizDefinition||'待补充'}}</p>
                  <p v-if="inventory.business && inventory.business!==data.bizName">主业务名称　{{inventory.business}}</p></section>
                <div class="meaning-pair">
                  <section class="scope-note">
                    <h3><ClipboardList :size="15"/>统计口径</h3><p>{{data.statCaliber||'尚未登记统计口径'}}</p>
                  </section>
                  <section class="usage-note">
                    <h3><AlertTriangle :size="15"/>使用说明与限制</h3><p>{{data.usageNotes||'尚未登记使用说明'}}</p>
                  </section>
                </div>
                <details v-if="scoped && missing.length" class="pending"><summary>盘点待补充 · {{missing.length}} 项</summary>
              <p>{{missing.join('、')}}</p></details>
              </div>
              <DatasetInventory :row="data" :columns="columns" :interactive="!!scoped" @inspect="showColumn"/>
            </div>
            <slot v-if="tab==='overview'" name="actions"/>
          </div></div>
          <div id="asset-panel-columns" role="tabpanel" aria-labelledby="asset-tab-columns" v-show="tab==='columns'">
            <div v-if="scoped" class="field-uses" role="group" aria-label="按业务用途筛选">
              <button :aria-pressed="!usage" @click="usage=''">全部字段 <span>{{columns.length}}</span></button>
              <button v-for="g in groups" :key="g.key" :data-kind="g.key" :aria-pressed="usage===g.key" @click="usage=usage===g.key?'':g.key"><i aria-hidden="true"/>{{g.label}} <span>{{g.count}}</span></button>
              <span class="visible-count" aria-live="polite">显示 <b>{{filteredColumns.length}}</b> / {{columns.length}} 列</span>
            </div>
            <p v-if="scoped && (usage || profileWarning)" class="usage-tip" :data-kind="profileWarning?'unknown':usage">
              <Info :size="14"/>{{usageHint}}
            </p>
            <div class="table-actions">
              <el-input v-model="columnKeyword" clearable placeholder="搜索字段英文名、中文名、业务定义或码表编号" aria-label="搜索字段" :prefix-icon="Search"/>
              <select v-if="scoped" v-model="columnType" aria-label="字段类型">
                <option value="">全部数据类型</option>
                <option v-for="type in columnTypes" :key="type" :value="type">{{type}}</option>
              </select>
              <b v-if="!scoped" aria-live="polite">{{hasFieldFilter ? filteredColumns.length+' / ' : ''}}{{columns.length}} 个字段</b>
              <button v-if="scoped && hasFieldFilter" class="clear-fields" @click="clearFieldFilters">清除筛选</button>
            </div>
            <div class="dc-table-wrap">
              <table class="dc-table">
                <thead><tr><th>序号</th><th>字段名</th><th>中文名</th><th>类型</th><th v-if="scoped">分类</th><th>字段定义</th></tr></thead>
                <tbody>
                  <tr v-for="c in filteredColumns" :key="c.assetId" @click="scoped && showColumn(c)" :class="{marked:scoped && (c.assetId===focusField || c.assetId===column?.assetId)}">
                    <td>{{c.ordinalNo}}</td>
                    <td><button v-if="scoped" class="field-link field-key" @click.stop="showColumn(c)"><code class="dc-tech">{{c.columnName}}</code></button>
                      <KeyRound v-if="scoped && c.isPrimaryKey" class="pk" :size="13" role="img" aria-label="主键"/>
                      <RouterLink v-if="!scoped" class="field-link" :to="'/fields/'+c.assetId">{{c.columnName}}</RouterLink></td>
                    <td><button v-if="scoped" class="field-link" @click.stop="showColumn(c)">{{c.cnName||'—'}}</button>
                      <RouterLink v-else class="field-link" :to="'/fields/'+c.assetId">{{c.cnName||'—'}}</RouterLink></td>
                    <td><span class="data-type">{{c.dataType}}</span></td>
                    <td v-if="scoped"><div class="usage-labels"><small :data-kind="fieldKind(c)">{{kindLabel(c)}}</small>
                    </div></td>
                    <td class="field-definition"><div><div>
                      <p>{{c.bizDefinition||c.description||'未登记定义'}}</p>
                      <template v-if="scoped"><small v-for="hint in hints(c)" :key="String(hint)">{{hint}}</small></template>
                    </div><ChevronRight v-if="scoped" :size="16"/></div></td>
                  </tr>
                  <tr v-if="!filteredColumns.length"><td :colspan="scoped?6:5" class="dc-empty">{{columns.length?'没有匹配字段，请调整关键词。':'当前授权范围内暂无字段。'}}</td></tr>
                </tbody>
              </table>
            </div>
          </div>
          <div id="asset-panel-relations" role="tabpanel" aria-labelledby="asset-tab-relations" v-show="tab==='relations'"><slot v-if="scoped" name="relations" :open-field="openField" :focus-field="focusField" :set-focus="setFocus"/><DatasetRelationPanel v-else :dataset-id="data.assetId" /></div>
          <div id="asset-panel-sql" role="tabpanel" aria-labelledby="asset-tab-sql" v-show="tab==='sql'">
          <ScopedSqlTemplates v-if="scoped" :period="period" :row="scoped" :read-only="readOnly" :validate="validate">
            <template #associations="{day}">
              <AssetContracts v-if="!readOnly && tab==='sql'" :asset-id="scoped.assetId" :period="day"
                @plan="value=>emit('navigate','agent',{openContract:true,datasetId:scoped?.assetId,period:value})"/>
            </template>
          </ScopedSqlTemplates>
          <div v-else-if="sqlRows.length" class="sql-list"><article v-for="x in sqlRows" :key="x.sqlCode"><div><span class="dc-chip">{{x.dialect}}</span><h3>{{x.title}}</h3><p>{{x.question}}</p></div><pre>{{x.sqlText}}</pre></article></div><div v-else class="dc-empty">暂无常用 SQL。</div></div>
          <div id="asset-panel-changes" role="tabpanel" aria-labelledby="asset-tab-changes" v-show="tab==='changes'">
            <header class="panel-title"><h2>元数据变更记录</h2><span>记录元数据登记与口径修订时间，数据更新时间请查看调度与运行。</span></header>
            <p v-if="scoped?.changesTruncated" class="dc-muted">当前列出最近 50 条变更。</p>
            <ol class="timeline" v-if="changes.length">
              <li v-for="x in changes" :key="x.id">
                <header><b><History :size="12"/>{{x.changeType}}</b><time>{{fullTime(x.changeDate)}}</time>
                  <small v-if="x.changedBy"><UserRound :size="13"/>{{x.changedBy}}</small>
                </header>
                <p>{{x.content}}</p>
              </li>
            </ol>
            <div v-else class="dc-empty">暂无元数据变更记录</div>
          </div>
          <div id="asset-panel-schedule" role="tabpanel" aria-labelledby="asset-tab-schedule" v-show="tab==='schedule'">
            <header class="panel-title"><h2>调度与运行说明</h2></header>
            <dl class="schedule-grid">
              <div><dt>调度节点标识</dt><dd><code>{{data.scheduleNode||'—'}}</code></dd></div>
              <div><dt>最近数据更新</dt><dd><Clock3 :size="14"/>{{fullTime(data.dataUpdatedAt)}}</dd></div>
              <div class="schedule-plan"><dt>批次与调度策略</dt><dd>{{data.scheduleDesc||'未登记调度策略说明。'}}</dd></div>
            </dl>
          </div>
      </section>
    </div>
    <ScopedTableAssistant v-if="scoped && consulting && access.available && !readOnly" :row="scoped" :field="askField" :period="period"
      @navigate="(page,context)=>emit('navigate',page,context)" @close="consulting=false" @run="(id,day)=>emit('run',id,day)" @unavailable="consulting=false;validate?.()"/>
    <el-drawer v-if="scoped" v-model="columnOpen" :with-header="false" class="dictionary-sheet"
      modal-class="dictionary-backdrop" :size="'min(568px,100vw)'" append-to-body title="字段详情" destroy-on-close>
      <FieldDetailDrawer v-if="column" :key="column.assetId" :row="scoped" :column="column" :validate="validate"
        :read-only="readOnly" @close="columnOpen=false" @operation="operation" @jump="emit('openDataset',$event)">
        <slot name="fieldMetrics" :field="column"/>
      </FieldDetailDrawer>
    </el-drawer>
    <el-dialog v-if="scoped" v-model="naming" title="检查本表字段命名" width="min(650px,94vw)">
      <p>核对小写英文、数字与下划线组合，以及重名和中文名缺失。仅检查当前字段，不修改字典。</p>
      <p v-for="c in columns" :key="c.assetId"><code>{{c.columnName}}</code>　{{namingResult(c)}}</p>
    </el-dialog>
    <div v-if="!data" class="dc-empty">正在加载数据集详情…</div>
  </div></div>
</template>

<script setup lang="ts">
import CorrectionForm from '@/components/CorrectionForm.vue'
import { computed, nextTick, ref, watch, onBeforeUnmount } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import DatasetInventory from '@/components/DatasetInventory.vue'
import { ArrowLeft, FolderKanban, Building2, RefreshCw, UserCheck, BookOpen, ClipboardList, CircleCheck, Clock3, Search, KeyRound, Info, Columns3, GitFork, FileCode2, History, Timer, ChevronRight, UserRound, AlertTriangle } from 'lucide-vue-next'
import AssetOperationBar from '@/components/AssetOperationBar.vue'
import FieldDetailDrawer from '@/components/FieldDetailDrawer.vue'
import DatasetRelationPanel from '@/components/DatasetRelationPanel.vue'
import { activityApi, assetApi } from '@/api/client'
import { useCapabilities } from '@/api/portalCapabilities'
import ScopedTableAssistant from '@/components/ScopedTableAssistant.vue'
import type { NavigationRequest } from '@/api/portalNavigation'
import AssetContracts from '@/components/AssetContracts.vue'
import { fieldKind, kindHints, kindLabels, fieldGroups, usageLabels } from '@/utils/fieldUsage'
import ScopedSqlTemplates from '@/components/ScopedSqlTemplates.vue'
import type { ScopedDatasetDetail,ScopedColumn } from '@/api/client'
const {access,refresh}=useCapabilities()
// Render explicit panels. The tab library's vnode traversal can invoke an
// unmounted functional icon without Vue's slot context and blank the detail.
const panes=[["overview","基本信息"],["columns","字段信息"],["relations","关系与血缘"],["sql","常用 SQL"],["changes","变更记录"],["schedule","调度与运行"]] as const
const paneIcons = {overview:BookOpen, columns:Columns3, relations:GitFork, sql:FileCode2, changes:History, schedule:Timer}
function validTab(value:unknown){return panes.find(([id])=>id===value)?.[0]||'overview'}
function moveTab(event:KeyboardEvent,index:number){
  const delta=event.key==='ArrowLeft'?-1:event.key==='ArrowRight'?1:0
  if(!delta && event.key!=='End' && event.key!=='Home')return
  event.preventDefault()
  const target=event.key==='Home'?0:event.key==='End'?panes.length-1:(index+delta+panes.length)%panes.length
  tab.value=panes[target][0]
  void nextTick(()=>document.getElementById('asset-tab-'+tab.value)?.focus())
}
const consulting=ref(false),askField=ref<ScopedColumn>()
const props=defineProps<{period?:string;scoped?:ScopedDatasetDetail;readOnly?:boolean;validate?:()=>Promise<boolean>;initialField?:string;initialTab?:string;backLabel?:string}>()
const inventory=computed(()=>props.scoped?.queryProfile?.inventory||{})
const missing=computed(()=>{
  const row=props.scoped
  if(!row)return []
  const absent=Object.entries({'指导处室':inventory.value.office,'主业务名称':inventory.value.business,
    '数据集定义':row.bizDefinition,'更新频率':data.value?.updateFreq,'盘点批次':inventory.value.batch,
    '基准日期':inventory.value.asOf,'盘点状态':inventory.value.status}).filter(([,v])=>!v).map(([label])=>label)
  if(inventory.value.shared==null)absent.push('是否公共表')
  const n=row.columns.filter(field=>!field.cnName?.trim()||!field.bizDefinition?.trim()&&!field.description?.trim()).length
  return n?[...absent,n+' 个字段缺中文名或定义']:absent
})
const emit=defineEmits<{openDataset:[id:string];navigate:[page:'agent'|'work',context:NavigationRequest];expandLineage:[];back:[];run:[id:string,period:string];find:[term:string];state:[tab:string,fieldId?:string]}>()
const column=ref<ScopedColumn>(),columnOpen=ref(false),naming=ref(false)
const focusField=ref<string>()
function setFocus(id?:string){
  focusField.value=id && props.scoped?.columns.some(c=>c.assetId===id) ? id : undefined
}
function showColumn(c:ScopedColumn){column.value=c;columnOpen.value=true}
function openField(id:string){
  const found=props.scoped?.columns.find(c=>c.assetId===id)
  if(found)showColumn(found)
}
async function operation(op:string){
  const field=columnOpen.value?column.value:undefined
  if(op==='sql'&&!props.readOnly)tab.value='sql'
  else if(op==='naming')naming.value=true
  else if(op==='lineage'){
    setFocus(field?.assetId)
    columnOpen.value=false
    tab.value='relations'
    await nextTick()
    if(!field)emit('expandLineage')
  }
  else if(op==='parent')columnOpen.value=false
  else if(op==='sameName'&&field)emit('find',field.columnName)
  else if(op==='ask'||op==='explain'){
    if(!(await refresh()).available)return
    askField.value=field
    consulting.value=true
  }
}
function namingResult(c:ScopedColumn){
  const labels=[]
  if(!/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/.test(c.columnName))labels.push('建议使用小写英文和下划线，首位用字母')
  if(!c.cnName?.trim())labels.push('缺中文名称')
  if(columns.value.filter(x=>x.columnName.toLowerCase()===c.columnName.toLowerCase()).length>1)labels.push('大小写归一后重名')
  return labels.join(' · ')||'通过'
}
const route=useRoute(); const router=useRouter(); const data=ref<any|null>(null); const columns=ref<any[]>([]); const sqlRows=ref<any[]>([]); const changes=ref<any[]>([]); const tab=ref<string>(validTab(props.scoped?props.initialTab:route.query.tab)); const columnKeyword=ref('')
const columnsLoaded=ref(false)
const exportColumns=ref<any[]>([])
const exportError=ref('')
const columnsComplete=computed(()=>columnsLoaded.value && !exportError.value && exportColumns.value.length>0)
// These filters apply to the authorized field list only. They never change
// the column inventory used for export, validation or lineage.
const usage=ref('')
const groups=computed(()=>fieldGroups(columns.value))
const kindLabel=(c:ScopedColumn)=>kindLabels[fieldKind(c)]
const profileWarning=computed(()=>['stale','withdrawn','missing'].includes(props.scoped?.queryProfile?.state||''))
const usageHint=computed(()=>{
  const state=props.scoped?.queryProfile?.state
  if(state==='stale'||state==='withdrawn')return '字段定义已变更或撤回，请重新核准。'
  if(state==='missing')return '未核准业务用途和分区规则，请由维护人员在粒度定义中登记并送审。'
  if(usage.value && usage.value!=='period')return kindHints[usage.value as keyof typeof kindHints]
  return (state==='demo'?'合成字典 · ':state==='approved'?'已核准 v'+props.scoped?.queryProfile?.version+' · ':'')+
    '统计日期表示数据归属的业务日期，分区限定读取范围。两者可以是同一列。'
})
const columnType=ref('')
const columnTypes=computed(()=>[...new Set(columns.value.map(c=>c.dataType as string).filter(Boolean))].sort())
const hasFieldFilter=computed(()=>!!(columnKeyword.value.trim() || usage.value || columnType.value))
function clearFieldFilters(){
  columnKeyword.value=columnType.value=usage.value=''
}
const filteredColumns=computed(()=>{
  const keyword=columnKeyword.value.trim().toLowerCase()
  return columns.value.filter(c=>{
    if(usage.value && fieldKind(c)!==usage.value)return false
    if(columnType.value && c.dataType!==columnType.value)return false
    return !keyword || [c.columnName,c.cnName,c.bizDefinition||c.description,c.dataType,c.codeTableNo,c.unit,c.businessRole,kindLabel(c)]
      .join(' ').toLowerCase().includes(keyword)
  })
})
const tabs=ref<HTMLElement>()
const underline=ref<Record<string,string>>({})
function alignTab(){
  const el=tabs.value?.querySelector<HTMLElement>('[aria-selected=true]')
  if(!el || !tabs.value)return
  underline.value={transform:'translateX('+el.offsetLeft+'px)',width:el.offsetWidth+'px'}
  const strip=tabs.value
  if(el.offsetLeft<strip.scrollLeft)strip.scrollLeft=el.offsetLeft
  else if(el.offsetLeft+el.offsetWidth>strip.scrollLeft+strip.clientWidth)
    strip.scrollLeft=el.offsetLeft+el.offsetWidth-strip.clientWidth
}
let observer:ResizeObserver|undefined
watch(tabs,nav=>{
  observer?.disconnect()
  if(!nav)return
  alignTab()
  if(typeof ResizeObserver!=='undefined'){
    observer=new ResizeObserver(alignTab)
    observer.observe(nav)
    nav.querySelectorAll('button').forEach(el=>observer!.observe(el))
  }
},{flush:'post'})
watch(tab,alignTab,{flush:'post'})
onBeforeUnmount(()=>observer?.disconnect())
function hints(c:ScopedColumn){
  const info=c.fieldInfo
  return [
    c.dimensions?.length && '关联 '+c.dimensions[0].table.toLowerCase(),
    c.codeValues?.length && '码值 '+c.codeValues.length.toLocaleString(),
    info?.partitionValues?.length && '已登记 '+info.partitionValues.length+' 期',
    info?.aggregation==='weighted'?'加权平均':info?.additive,
    ...usageLabels(c)
  ].filter(Boolean)
}
function fullTime(v?:string){return v?String(v).replace('T',' ').slice(0,19):'—'}
function shortDate(v?:string){return v?String(v).slice(0,10):'—'}
watch([tab,columnOpen,column,focusField],()=>{
  // Inspecting another field in the drawer should not change the active trace.
  if(props.scoped)emit('state',tab.value,tab.value==='relations' ? focusField.value : columnOpen.value ? column.value?.assetId : undefined)
})
watch(()=>route.params.id,async(value)=>{
  if(props.scoped){
    const row=props.scoped
    const definition=row.bizDefinition||row.description
    // Synthetic descriptions contain the same generated scope and grain already shown below.
    data.value={...row,bizDefinition:definition?.startsWith('【合成元数据】') && row.statCaliber && definition.includes(row.statCaliber)
      ? definition.split(row.statCaliber)[0] : definition}
    columns.value=exportColumns.value=row.columns
    columnsLoaded.value=true
    changes.value=row.changes||[]
    if(tab.value==='relations')setFocus(props.initialField)
    else if(props.initialField){tab.value='columns';openField(props.initialField)}
    return
  }
  const id=String(value)
  data.value=null;columns.value=[];columnsLoaded.value=false;exportColumns.value=[];exportError.value='';sqlRows.value=[];changes.value=[];columnKeyword.value=''
  const result=await assetApi.table(id)
  if(String(route.params.id)!==id)return
  data.value=result
  await Promise.allSettled([
    assetApi.completeColumns(id).then(result=>{if(String(route.params.id)===id && result.complete && result.total===result.items.length){
      columns.value=result.items;exportColumns.value=result.items;columnsLoaded.value=true
    }}).catch(()=>{if(String(route.params.id)===id)exportError.value='完整字段信息不可用，请检查接口后重试。'}),
    assetApi.commonSql(id).then((v:any)=>{if(String(route.params.id)===id)sqlRows.value=v}),
    assetApi.changes(id).then((v:any)=>{if(String(route.params.id)===id)changes.value=v}),
    activityApi.recordView(id),
  ])
},{immediate:true})
watch(()=>route.query.tab,(value)=>{if(!props.scoped)tab.value=validTab(value)})
</script>

<style scoped>
.dc-container{--line:#e2e8f0;--ink-deep:#0f172a;--muted:#64748b;--blue:#2563eb;overflow-wrap:anywhere;color:var(--ink-deep)}
.dc-card{border-color:var(--line);box-shadow:none}
button{background:none;color:inherit;border:0;cursor:pointer;padding:0}
.detail-head,.head-tags,.tech-row,.status,.dataset-tabs button,.field-uses,.field-uses button,.usage-labels,.usage-labels small,.table-actions,.timeline header,.timeline b,.timeline small,.panel-title,.schedule-grid dd,.inventory-layout :is(h2,h3){display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.detail-head{justify-content:space-between;align-items:flex-start;gap:16px;padding:20px 24px 16px;border-radius:12px 12px 0 0;border-bottom:0;
 background:radial-gradient(#94a3b813 1px,transparent 1px) 0 0/16px 16px,linear-gradient(90deg,#f8faff,#fff 75%)}
.head-main,.detail-main,.heading-copy{min-width:0}
.head-tags{gap:10px}
.head-tags h1{margin:0;font:700 22px/1.3 var(--dc-mono);letter-spacing:-.015em}
.tech-row{margin-top:6px;font-size:14px;color:#475569}
.status{gap:4px;background:#fffbeb;color:#92400e;padding:2px 7px;font-size:11.5px;border-radius:5px}
.status.online{color:#047857;background:#ecfdf5}
.meta-strip{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));border-radius:0 0 12px 12px;padding:15px 4px 17px}
.meta-strip>div{display:flex;flex-flow:column nowrap;gap:4px;padding-inline:20px;min-width:0;border-left:1px solid var(--line)}
.meta-strip>div:first-child{border:none}
.meta-strip span{display:flex;align-items:center;gap:5px}
.meta-strip span,.meta-strip small{font-size:11.5px;color:var(--muted)}
.meta-strip b{font-size:13px;font-weight:600}
.detail-layout{margin-top:16px}
.detail-main{container-type:inline-size;padding:0 22px 22px}
.dataset-tabs{display:flex;position:relative;gap:clamp(16px,2.2vw,32px);border-bottom:1px solid var(--line);margin-bottom:20px;overflow-x:auto;scrollbar-width:thin}
.dataset-tabs button{flex:none;gap:7px;font-size:13.5px;font-weight:500;white-space:nowrap;flex-wrap:nowrap;color:#475569;padding:14px 0}
.dataset-tabs button:focus-visible{outline-offset:-2px}
.dataset-tabs button:hover,.dataset-tabs [aria-selected=true]{color:var(--blue)}
.dataset-tabs [aria-selected=true]{font-weight:600}
.active-line{position:absolute;bottom:0;left:0;height:2px;background:var(--blue);transition:transform .25s cubic-bezier(.22,1,.36,1),width .25s cubic-bezier(.22,1,.36,1)}
.field-count{padding:1px 6px;font-size:11px;border-radius:5px;background:#f1f5f9}
[aria-selected=true] .field-count{background:#eff6ff}
@media(prefers-reduced-motion:no-preference){
  .detail-main>[role=tabpanel]{animation:settle .21s cubic-bezier(.22,1,.36,1)}
  @keyframes settle{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}
}
@media(prefers-reduced-motion:reduce){.active-line{transition:none}}
.inventory-layout{display:grid;grid-template-columns:minmax(0,7fr) minmax(0,5fr);gap:20px;align-items:start;padding-bottom:16px;font-size:13px}
.inventory-layout :is(h2,h3),.panel-title h2{margin:0;font-weight:600}
.inventory-layout h2{font-size:15px}
.inventory-layout h2 small{margin-left:auto;font-size:11.5px;font-weight:500;color:#92400e;background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:2px 10px}
.inventory-layout svg{color:var(--blue)}
.inventory-layout section{padding:16px;border:1px solid var(--line);background:#f8fafcaa;border-radius:12px}
.inventory-layout h3{font-size:12.5px;color:#1e293b}
.inventory-layout p{margin:9px 0 0;white-space:pre-line;line-height:1.8;color:#334155}
.meaning .definition{margin:14px 0;padding:20px;border-color:#bfdbfe;background:radial-gradient(#94a3b825 1px,transparent 1px) 0 0/16px 16px,linear-gradient(140deg,#f7faff,white,#f2f7ff)}
.definition h3{border-left:3px solid var(--blue);padding-left:9px;color:#1d4ed8}
.definition p{font-size:14px}
.meaning-pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.meaning .usage-note{border-color:#fde68a;background:repeating-linear-gradient(-45deg,#f59e0b09 0 6px,transparent 6px 12px),#fffbeb80}
.usage-note h3,.usage-note svg{color:#92400e}
.pending{color:var(--muted)}
.pending{margin-top:15px;font-size:12.5px;border:1px dashed var(--line);border-radius:8px;padding:10px 12px}
summary{cursor:pointer}
.field-uses,.table-actions,.usage-tip{margin:0 0 14px}
.field-uses button,.table-actions select,.clear-fields{border:1px solid var(--line);border-radius:6px;font-size:12.5px;padding:5px 10px;gap:6px;color:#475569;background:white}
.field-uses button:hover{background:#f8fafc}
.field-uses button:first-child[aria-pressed=true]{background:#eff6ff;color:#1d4ed8;border-color:#bfdbfe;font-weight:600}
.field-uses button[data-kind][aria-pressed=true],.usage-labels small,.usage-tip{border:1px solid var(--stroke);background:var(--wash);color:var(--ink);font-weight:600}
.field-uses button i,.usage-labels small:before{content:'';width:6px;height:6px;border-radius:50%;background:var(--dot)}
.field-uses button span{font-size:11px;opacity:.8}
.visible-count{margin-left:auto;color:var(--muted);font-size:12px;font-variant-numeric:tabular-nums}
.visible-count b{color:var(--ink-deep)}
.usage-tip{display:flex;align-items:center;gap:7px;font-size:12.5px;font-weight:400;line-height:1.65;border-radius:8px;padding:8px 12px}
.usage-tip svg{flex:none}
.table-actions :deep(.el-input){flex:1;min-width:min(100%,240px);font-size:12.5px}
.table-actions :deep(.el-input__wrapper){background:#f8fafc90;min-height:34px;border-radius:8px;box-shadow:0 0 0 1px var(--line) inset!important}
.table-actions :deep(.el-input__wrapper.is-focus){box-shadow:0 0 0 1px #3b82f6 inset!important}
.table-actions select{min-height:34px;max-width:100%;border-radius:8px}
.clear-fields{color:var(--blue)}
.dc-table-wrap{max-height:65vh;scrollbar-width:thin;border-color:var(--line)}
.dc-table{min-width:850px;table-layout:fixed}
.dc-table th,.dc-table td{padding:10px 12px;color:#475569;border-color:#f1f5f9;font-size:12.5px}
.dc-table th{position:sticky;top:0;background:#f8fafc;z-index:1;font-size:12px;font-weight:600;box-shadow:0 1px var(--line)}
.dc-table th:first-child,.dc-table td:first-child:not([colspan]){width:52px;padding-inline:9px;text-align:right;font-variant-numeric:tabular-nums}
.dc-table th:nth-child(2){width:184px}.dc-table th:nth-child(3){width:140px}.dc-table th:nth-child(4){width:126px}
.authorized .dc-table th:nth-child(5){width:86px}
.dc-table td:first-child:not([colspan]){color:#8090a6;font-size:12px}
.dc-table tbody tr:nth-child(even){background:#f8fafc88}
.authorized tbody tr:has(.field-link){cursor:pointer}
.authorized .dc-table tbody tr:is(:hover,:focus-within) td{background:#eff6ff99}
.authorized .dc-table tbody tr.marked td{background:#eff6ff}
.marked td:first-child{box-shadow:inset 3px 0 var(--blue)}
.field-link,.field-link code{text-align:left;font-weight:500;color:#0f172a;overflow-wrap:anywhere;font-size:13px}
.field-link code,.data-type,.schedule-grid code{font-family:var(--dc-mono)}
tr:hover .field-link code,.field-link:hover{color:#1d4ed8}
.pk{margin-left:5px;vertical-align:middle;color:#b45309;font-size:12px}
.data-type{font-size:11.5px;color:#64748b}
.usage-labels small{gap:4px;padding:2px 6px;font-size:11px;font-weight:500;border-radius:4px;white-space:nowrap;flex-wrap:nowrap}
.field-definition>div{display:flex;align-items:center;justify-content:space-between;gap:8px}
.field-definition svg{color:#cbd5e1;flex:none}
tr:hover .field-definition svg{color:var(--blue)}
.field-definition p{line-height:1.5;margin:0}
.authorized .field-definition p{display:-webkit-box;overflow:hidden;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.field-definition small{display:inline-block;font-size:10.5px;background:#f1f5f9;color:#52647b;border-radius:4px;padding:1px 6px;margin:4px 5px 0 0}
.panel-title{justify-content:space-between;padding-bottom:10px;border-bottom:1px solid var(--line);margin-bottom:16px;color:var(--muted);font-size:12px}
.panel-title h2{font-size:14.5px;color:var(--ink-deep)}
.timeline{margin:0 0 0 10px;padding:4px 0 4px 20px;border-left:1px solid var(--line);list-style:none}
.timeline li,.schedule-grid>div{position:relative;border-radius:8px;border:1px solid var(--line);background:#f8fafc99;padding:12px 16px}
.timeline li+li{margin-top:16px}
.timeline li:before{content:'';position:absolute;left:-26px;top:6px;width:10px;height:10px;box-sizing:border-box;background:#2563eb;border:2px solid white;border-radius:50%}
.timeline b{padding:2px 8px;border:1px solid var(--line);background:white;color:#334155;border-radius:4px;font-size:11.5px;gap:4px}
.timeline time,.timeline small{font-variant-numeric:tabular-nums;font-size:12px;color:var(--muted)}
.timeline p{margin:6px 0 0;font-size:13px;white-space:pre-wrap;line-height:1.65;color:#334155}
.schedule-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:0}
.schedule-grid>div{padding:16px;border-radius:12px}
.schedule-grid dt{color:var(--muted);font-size:11.5px}
.schedule-grid dd{margin:6px 0 0;font-size:13.5px;font-weight:600;font-variant-numeric:tabular-nums}
.schedule-grid .schedule-plan{grid-column:1/-1;background:#f7faff;border-color:#dbeafe}
.schedule-plan dt{color:#1d4ed8}.schedule-plan dd{font-weight:400;white-space:pre-line}
.sql-list article{border:1px solid var(--line);padding:16px;border-radius:10px}
.sql-list pre{background:#020617;color:#f1f5f9;padding:16px;white-space:pre-wrap;overflow-wrap:anywhere}
@container(max-width:900px){.inventory-layout{grid-template-columns:minmax(0,1fr)}}
@container(max-width:690px){
 .dataset-tabs{display:grid;grid-template-columns:repeat(3,1fr);gap:0}
 .dataset-tabs button{justify-content:center;font-size:12.5px;gap:3px;padding:10px 0;border-bottom:2px solid transparent}
 .dataset-tabs button[aria-selected=true]{border-color:var(--blue)}
 .active-line,.dataset-tabs svg{display:none}
 .schedule-grid,.meaning-pair{grid-template-columns:1fr}
}
@container(max-width:390px){.field-count{display:none}.dataset-tabs{grid-template-columns:repeat(2,1fr)}}
@media(max-width:940px){.meta-strip{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.meta-strip>div{border:none;padding-inline:12px}}
@media(max-width:650px){.detail-head{padding:14px}.detail-main{padding:0 12px 16px}.head-tags h1{font-size:19px}.visible-count{margin-left:0}}
</style>
