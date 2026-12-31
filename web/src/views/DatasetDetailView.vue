<template>
  <div class="dc-page" :class="{authorized:!!scoped}"><div class="dc-container">
    <button class="dc-back" @click="scoped ? emit('back') : router.back()"><ArrowLeft :size="16"/>{{scoped?(backLabel||'返回检索结果'):'返回资产列表'}}</button>
    <slot name="context"/>
    <section v-if="data" class="detail-head dc-card">
      <div class="head-main">
        <AssetIcon type="TABLE" :size="22"/>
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
      <div><span>主业务分类</span><b>{{data.catalogName||data.catalogCode||'待补充'}}</b></div>
      <div><span>指导处室</span><b>{{inventory.office||'待补充'}}</b></div>
      <div><span>更新频率</span><b>{{data.updateFreq||'待补充'}}</b></div>
      <div><span>最后更新时间</span><b>{{formatTime(data.dataUpdatedAt)}}</b></div>
      <div><span>维护责任人</span><b>{{data.techOwner||'待补充'}}</b></div>
    </section>
    <div v-if="data" class="detail-layout wide">
      <section class="dc-card detail-main">
        <nav class="dataset-tabs" aria-label="数据集详情页签" role="tablist">
          <button v-for="([id,title],index) in panes" :key="id" :id="'asset-tab-'+id" role="tab" type="button"
            :aria-controls="'asset-panel-'+id" :aria-selected="id===tab" :tabindex="id===tab?0:-1"
            @click="tab=id" @keydown="moveTab($event,index)">
            <component :is="paneIcons[id]" :size="16" aria-hidden="true"/>{{ title }}
            <span v-if="id==='columns' && scoped" class="field-count" aria-hidden="true">{{columns.length}}</span>
          </button>
        </nav>
          <div id="asset-panel-overview" role="tabpanel" aria-labelledby="asset-tab-overview" v-show="tab==='overview'"><div class="section-block">
            <div class="inventory-layout">
              <div class="meaning">
                <h2><BookOpen :size="17"/>数据集定义</h2>
                <p>{{data.bizDefinition||'待补充'}}</p>
                <section v-if="data.statCaliber" class="scope-note">
                  <h3>统计口径</h3><p>{{data.statCaliber}}</p>
                </section>
                <section v-if="data.usageNotes">
                  <h3>使用说明</h3><p>{{data.usageNotes}}</p>
                </section>
              </div>
              <div class="inventory-groups">
                <section v-for="group in facts" :key="group.title">
                  <h3><component :is="group.icon" :size="16"/>{{group.title}}</h3>
                  <dl><template v-for="(value,key) in group.items" :key="key">
                    <dt>{{key}}</dt><dd :class="{missing:!value}">{{value||'待补充'}}</dd>
                  </template></dl>
                </section>
              </div>
            </div>
            <details v-if="scoped && missing.length" class="pending"><summary>盘点待补充 · {{missing.length}} 项</summary>
              <p>{{missing.join('、')}}</p></details>
            <slot v-if="tab==='overview'" name="actions"/>
          </div></div>
          <div id="asset-panel-columns" role="tabpanel" aria-labelledby="asset-tab-columns" v-show="tab==='columns'">
            <div v-if="scoped" class="field-uses" role="group" aria-label="按业务用途筛选">
              <button :aria-pressed="!usage" @click="usage=''">全部用途</button>
              <button v-for="g in groups" :key="g.key" :data-kind="g.key" :aria-pressed="usage===g.key" @click="usage=usage===g.key?'':g.key"><i aria-hidden="true"/>{{g.label}} <span>{{g.count}}</span></button>
            </div>
            <div class="table-actions">
              <el-input v-model="columnKeyword" clearable placeholder="搜索字段名、中文名或定义" aria-label="搜索字段" :prefix-icon="Search"/>
              <select v-if="scoped" v-model="columnType" aria-label="字段类型">
                <option value="">全部类型</option>
                <option v-for="type in columnTypes" :key="type" :value="type">{{type}}</option>
              </select>
              <b aria-live="polite">{{hasFieldFilter ? filteredColumns.length+' / ' : ''}}{{columns.length}} 个字段</b>
              <button v-if="scoped && hasFieldFilter" class="clear-fields" @click="clearFieldFilters">清除筛选</button>
            </div>
            <p v-if="scoped" class="usage-tip"><Info :size="14"/>{{usageHint}}</p>
            <div class="dc-table-wrap">
              <table class="dc-table">
                <thead><tr><th>序号</th><th>字段名</th><th>中文名</th><th>类型</th><th v-if="scoped">分类</th><th>字段定义</th></tr></thead>
                <tbody>
                  <tr v-for="c in filteredColumns" :key="c.assetId" :class="{marked:scoped && (c.assetId===focusField || c.assetId===column?.assetId)}">
                    <td>{{c.ordinalNo}}</td>
                    <td><button v-if="scoped" class="field-link field-key" @click="showColumn(c)"><code class="dc-tech">{{c.columnName}}</code></button>
                      <KeyRound v-if="scoped && c.isPrimaryKey" class="pk" :size="13" role="img" aria-label="主键"/>
                      <RouterLink v-if="!scoped" class="field-link" :to="'/fields/'+c.assetId">{{c.columnName}}</RouterLink></td>
                    <td><button v-if="scoped" class="field-link" @click="showColumn(c)">{{c.cnName||'—'}}</button>
                      <RouterLink v-else class="field-link" :to="'/fields/'+c.assetId">{{c.cnName||'—'}}</RouterLink></td>
                    <td><span class="data-type">{{c.dataType}}</span></td>
                    <td v-if="scoped"><div class="usage-labels"><small :data-kind="fieldKind(c)">{{kindLabel(c)}}</small>
                      <small v-for="tag in usageLabels(c)" :key="String(tag)">{{tag}}</small></div></td>
                    <td class="field-definition">{{c.bizDefinition||c.description||'—'}}</td>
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
            <p v-if="scoped?.changesTruncated" class="dc-muted">当前列出最近 50 条变更。</p>
            <div class="timeline" v-if="changes.length">
              <article v-for="x in changes" :key="x.id">
                <time>{{formatTime(x.changeDate)}}</time>
                <div>
                  <header><b>{{x.changeType}}</b><small><UserRound :size="13"/>{{x.changedBy||'系统'}}</small></header>
                  <p>{{x.content}}</p>
                </div>
              </article>
            </div>
            <div v-else class="dc-empty"><History :size="24"/><p>暂无变更记录。</p></div>
          </div>
          <div id="asset-panel-schedule" role="tabpanel" aria-labelledby="asset-tab-schedule" v-show="tab==='schedule'">
            <div class="schedule-grid">
              <div><RefreshCw/><span>更新频率</span><b>{{data.updateFreq||'—'}}</b></div>
              <div><Clock3/><span>最近数据更新时间</span><b>{{formatTime(data.dataUpdatedAt)}}</b></div>
              <div><Workflow/><span>调度节点</span><code class="dc-tech">{{data.scheduleNode||'—'}}</code></div>
              <div class="schedule-plan"><CalendarDays/><span>调度计划</span><b>{{data.scheduleDesc||'—'}}</b></div>
            </div>
          </div>
      </section>
    </div>
    <ScopedTableAssistant v-if="scoped && consulting && access.available && !readOnly" :row="scoped" :field="askField" :period="period"
      @navigate="(page,context)=>emit('navigate',page,context)" @close="consulting=false" @run="(id,day)=>emit('run',id,day)" @unavailable="consulting=false;validate?.()"/>
    <el-drawer v-if="scoped" v-model="columnOpen" @close="columnOpen=false" :size="'min(650px,96vw)'" append-to-body title="字段详情">
      <section v-if="column && columnOpen" class="field-profile">
        <header class="field-heading" :data-kind="fieldKind(column)">
          <div class="usage-labels"><small :data-kind="fieldKind(column)">{{kindLabel(column)}}</small>
            <span class="table-name">{{scoped.tableName}}</span>
            <span v-if="column.isPrimaryKey" class="primary-note"><KeyRound :size="13"/>主键</span>
          </div>
          <h2>{{column.columnName}} <span>{{column.cnName}}</span></h2>
          <div class="field-format"><code>{{column.dataType}}</code><span v-if="column.unit">{{column.unit}}</span>
            <span v-for="tag in usageLabels(column)" :key="String(tag)">{{tag}}</span>
            <CorrectionForm v-if="!readOnly" :name="scoped.tableName+'.'+column.columnName" :target="{kind:'field',targetId:column.assetId}"/>
          </div>
        </header>
        <FieldFacts :key="column.assetId" :row="scoped" :column="column" :validate="validate" :read-only="readOnly">
          <slot name="fieldMetrics" :field="column"/>
        </FieldFacts>
        <AssetOperationBar kind="COLUMN" :key="column.assetId" :asset="column" scoped :validate="validate" :read-only="readOnly" @operation="operation"/>
        <button class="mapping-link" :aria-label="'追踪血缘 '+column.columnName" @click="operation('lineage')">追踪字段血缘</button>
        <details class="direct-edges" open><summary>直接字段血缘</summary>
        <p v-for="(f,index) in columnEdges" :key="index"><code>{{f.source.table}}.{{f.source.column}} → {{f.target.table}}.{{f.target.column}}</code> · {{f.evidence==='CONFIRMED'?'已确认':'待核验'}}</p>
        <p v-if="scoped.fieldLinksTruncated">本表仅载入前 200 条直接字段映射，未列出的关联仍可能存在。</p>
        <p v-if="!columnEdges.length">{{scoped.fieldLinksTruncated?'已载入的映射中未找到此字段。':'当前可见范围内没有该字段的直接血缘。'}}</p></details>
      </section>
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
import { computed, nextTick, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ArrowLeft, BookOpen, ClipboardList, Database, CalendarDays, CircleCheck, Clock3, Search, KeyRound, Info, Columns3, GitFork, FileCode2, History, Timer, RefreshCw, Workflow, UserRound } from 'lucide-vue-next'
import AssetIcon from '@/components/AssetIcon.vue'
import AssetOperationBar from '@/components/AssetOperationBar.vue'
import FieldFacts from '@/components/FieldFacts.vue'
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
const facts=computed(()=>{
  const d=data.value||{},i=inventory.value
  const parts=columns.value.filter(c=>c.partitionOrder).sort((a,b)=>a.partitionOrder-b.partitionOrder)
  const describe=(c:ScopedColumn)=>c.columnName+(c.dateFormat&&c.dateFormat!=='manual'?' · '+c.dateFormat:'')
  const day=columns.value.find(c=>c.isBusinessDate)
  return [
    {title:'来源与结构',icon:Database,items:{
      工作空间:d.workspaceCode,表类型:i.objectType,数据来源:d.dataSourceDesc,数据粒度:d.grain,字段数量:String(columns.value.length)
    }},
    {title:'更新与分区',icon:CalendarDays,items:{
      更新方式:i.updateMode,统计日期:day?describe(day):undefined,
      分区字段:parts.length?parts.map(describe).join('、'):props.scoped?.queryProfile?.partitionState==='none'?'无分区':undefined
    }},
    {title:'盘点信息',icon:ClipboardList,items:{
      主业务名称:i.business,是否公共表:(i.shared??d.isCommon)==null?'待确认':(i.shared??d.isCommon)?'是':'否',
      盘点状态:i.status||'未登记',盘点批次:i.batch,基准日期:i.asOf
    }},
  ]
})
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
const emit=defineEmits<{navigate:[page:'agent'|'work',context:NavigationRequest];expandLineage:[];back:[];run:[id:string,period:string];find:[term:string];state:[tab:string,fieldId?:string]}>()
const column=ref<ScopedColumn>(),columnOpen=ref(false),naming=ref(false)
const columnEdges=computed(()=>(props.scoped?.fieldLinks||[]).filter(e=>e.source.id===column.value?.assetId||e.target.id===column.value?.assetId))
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
function formatTime(v?:string){return v?String(v).replace('T',' ').slice(0,16):'—'}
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
.field-uses,.usage-labels{display:flex;gap:5px;align-items:center;flex-wrap:wrap}
.field-uses{margin:16px 0 14px;gap:8px}
.usage-tip{display:flex;align-items:flex-start;gap:7px;font-size:12px;line-height:1.65;color:var(--dc-text-2);margin:0 0 12px}
.usage-tip svg{flex:none;margin-top:3px;color:#5680ba}
.field-uses button{background:transparent;border:1px solid var(--dc-border);border-radius:6px;padding:6px 10px;color:var(--dc-text-2);font:inherit;font-size:13px;cursor:pointer}
.field-uses button[aria-pressed=true],.field-uses button:hover{background:var(--dc-primary-soft);border-color:#a5c4fc;color:var(--dc-primary-strong)}
.usage-labels{margin-top:4px}.usage-labels small{font-size:11px;line-height:1.5;padding:1px 5px;color:#49617a;background:#f0f4f8;border-radius:4px;white-space:nowrap}
.detail-head{padding:26px 28px;display:flex;justify-content:space-between;gap:24px;align-items:center}.head-main{min-width:0}.head-tags{display:flex;gap:8px;align-items:center}.status{font-size:12px;color:var(--dc-success)}.detail-head h1{font-size:29px;margin:10px 0 6px}.detail-head code{font-size:12px}.detail-head p{font-size:12px;color:var(--dc-text-3);margin:7px 0 0}.head-actions{display:flex;gap:8px;flex-wrap:wrap}.head-actions :deep(.el-button>span){display:flex;align-items:center;gap:6px}.meta-strip{margin-top:14px;padding:0;display:grid;grid-template-columns:repeat(5,minmax(0,1fr))}.meta-strip>div{padding:17px 20px;border-right:1px solid var(--dc-border)}.meta-strip>div:last-child{border:0}.meta-strip span,.kv-grid span,.schedule-grid span{display:block;color:var(--dc-text-3);font-size:12px;margin-bottom:5px}.meta-strip b{font-size:12px}.detail-layout{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:16px;margin-top:16px;align-items:start}.detail-main{padding:6px 22px 22px;min-width:0}.detail-main :deep(.el-tabs__header){margin-bottom:20px}.section-block h2{font-size:19px;margin:6px 0 10px}.section-block>p{font-size:13px;line-height:1.75;color:var(--dc-text-2)}.caliber{margin-top:18px;padding:16px 18px;border-radius:12px;background:linear-gradient(135deg,#eef9fd,#f8fcfe);border:1px solid #d8ebf4}.caliber b{font-size:12px;color:#347d9d}.caliber p{font-size:12px;line-height:1.7;margin:7px 0 0}.kv-grid,.schedule-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:16px}.kv-grid>div,.schedule-grid>div{padding:15px;border:1px solid var(--dc-border);border-radius:11px}.kv-grid b,.schedule-grid b,.schedule-grid code{font-size:12px;line-height:1.55}.detail-side{display:grid;gap:14px}.side-card{padding:18px}.side-card h3{font-size:15px;margin:6px 0 14px}.side-card dl{margin:0;display:grid;gap:12px}.side-card dl div{display:grid;gap:4px}.side-card dt{font-size:12px;color:var(--dc-text-3)}.side-card dd{margin:0;font-size:12px;overflow-wrap:anywhere}.tag-wrap{display:flex;gap:7px;flex-wrap:wrap}.table-actions{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}.table-actions :deep(.el-input){width:240px}.field-link{color:var(--dc-primary-strong)}.sql-list{display:grid;gap:14px}.sql-list article{border:1px solid var(--dc-border);border-radius:12px;overflow:hidden}.sql-list article>div{padding:16px}.sql-list h3{font-size:14px;margin:8px 0 4px}.sql-list p{font-size:12px;color:var(--dc-text-2);margin:0}.sql-list pre{margin:0;padding:16px;overflow:auto;background:#122738;color:#d9eef9;font-size:12px;line-height:1.6}.lineage-entry p{font-size:12px;line-height:1.6;color:var(--dc-text-2);margin:0 0 10px}.lineage-entry button{width:100%;border:1px solid #c8e0e9;background:#eef8fb;color:#176f92;border-radius:8px;padding:8px 10px;display:flex;align-items:center;justify-content:center;gap:6px;font-size:12px;cursor:pointer}@media(max-width:1100px){.meta-strip{grid-template-columns:repeat(3,1fr)}.meta-strip>div:nth-child(3){border-right:0}.detail-layout{grid-template-columns:1fr}.detail-side{grid-template-columns:1fr 1fr 1fr}}@media(max-width:760px){.detail-head{align-items:flex-start;flex-direction:column}.meta-strip{grid-template-columns:1fr 1fr}.meta-strip>div{border-right:1px solid var(--dc-border)!important;border-bottom:1px solid var(--dc-border)}.meta-strip>div:nth-child(2n){border-right:0!important}.kv-grid,.schedule-grid,.detail-side{grid-template-columns:1fr}.table-actions{align-items:flex-start;flex-direction:column;gap:9px}.table-actions :deep(.el-input){width:100%}}@media(max-width:520px){.detail-main{padding:4px 14px 16px}.head-actions{width:100%}.head-actions :deep(.el-button){flex:1}.meta-strip{grid-template-columns:1fr}.meta-strip>div{border-right:0!important}}
 .field-with-icon{display:inline-flex;align-items:center;gap:7px}
 .data-type{display:inline-flex;white-space:nowrap;align-items:center;gap:6px;color:var(--dc-text-2);font-family:var(--dc-mono);font-size:12px}
 .reference-actions{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
 .reference-preview{display:inline-flex;align-items:center;gap:5px;padding:6px 8px;border:1px solid #dbeafe;border-radius:7px;background:#f8fbff;color:var(--dc-primary);font-size:12px;cursor:pointer}
 .reference-preview:hover{background:var(--dc-primary-soft);border-color:var(--dc-primary)}
 .detail-layout{grid-template-columns:minmax(0,7fr) minmax(260px,3fr)}
 .detail-head,.meta-strip,.detail-main,.side-card{border-color:var(--dc-border)}
 .status{display:inline-flex;align-items:center;gap:5px}

 .detail-main{container-type:inline-size}
 .dataset-tabs{display:flex;flex-wrap:wrap;gap:0 36px;align-items:center;border-bottom:2px solid var(--dc-border);margin-bottom:16px}
 .dataset-tabs button{display:inline-flex;align-items:center;justify-content:center;gap:7px;background:none;border:0;font:inherit;font-size:14px;font-weight:550;padding:12px 0 10px;cursor:pointer;color:var(--dc-text);white-space:nowrap;border-bottom:2px solid transparent;margin-bottom:-2px}
 .dataset-tabs button[aria-selected=true],.dataset-tabs button:hover{color:var(--dc-primary-strong)}
 .dataset-tabs button[aria-selected=true]{border-color:var(--dc-primary)}
 .dataset-tabs button:focus-visible{outline:2px solid var(--dc-primary);outline-offset:-2px}
 @container(max-width:600px){.dataset-tabs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:3px 0}.dataset-tabs button{font-size:13px}}
 @container(max-width:260px){.dataset-tabs{grid-template-columns:repeat(2,minmax(0,1fr))}}
/* Detail shell: the asset name and fields are primary, relations are secondary. */
.detail-head{background:#fff;border-color:var(--dc-border);border-radius:12px;padding:25px 26px}
.detail-head h1{color:var(--dc-text);font-size:26px;font-weight:750;margin:11px 0 6px}
.detail-head .head-tags{display:flex;align-items:center;gap:9px}
.detail-head p{color:var(--dc-text-3);font-size:12px}
.head-actions{align-items:center}
.meta-strip{padding:16px 22px;border-radius:12px;border-color:var(--dc-border)}
.meta-strip>div{gap:4px}
.meta-strip span{font-size:12px;color:var(--dc-text-3)}
.meta-strip b{font-size:13px;color:var(--dc-text)}
.detail-layout{grid-template-columns:minmax(0,1fr) 265px;gap:16px;align-items:start}
.detail-main{border-radius:12px;min-width:0}
.detail-side{display:grid;gap:14px}
.side-card{padding:18px;border-radius:12px}
.side-card h3{color:var(--dc-text);font-size:14px;margin:7px 0 11px}
.side-card p{font-size:12px;line-height:1.7;color:var(--dc-text-2)}
.section-block h2{color:var(--dc-text);font-size:17px}
.section-block p{font-size:13px;line-height:1.75}
.field-link:hover{color:var(--dc-primary);text-decoration:underline}
.reference-preview{background:#f5f8ff;border-color:#dce6f8;font-size:12px}
.reference-preview:hover{background:#e9f1ff}
@media(max-width:1060px){.detail-layout{grid-template-columns:1fr}.detail-side{grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}}
@media(max-width:720px){.detail-head{padding:18px}.detail-head h1{font-size:21px}.meta-strip{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.detail-side{grid-template-columns:1fr}}
.detail-main,.head-main,.meta-strip>div{min-width:0;overflow-wrap:anywhere}
button.field-link{border:0;padding:0;background:none;cursor:pointer;font:inherit;text-align:left}
button.field-link:hover{text-decoration:underline}
.field-profile{padding:0 8px;overflow-wrap:anywhere}.field-profile p{line-height:1.8;color:var(--dc-text-2)}
.field-profile h3{margin-top:26px}.field-profile code{color:var(--dc-primary-strong)}
.detail-head{flex-wrap:wrap}
@media(max-width:760px){.detail-side{grid-template-columns:1fr}.meta-strip>div{padding:12px}.detail-head h1{overflow-wrap:anywhere}}
.reference-drawer{padding:20px 4px 28px;color:var(--dc-text)}
.drawer-header{display:flex;align-items:center;gap:12px;border-bottom:1px solid var(--dc-border);padding-bottom:18px}
.drawer-header>div{flex:1}.drawer-header h2{font-size:19px;margin:4px 0 0}
.drawer-close{width:32px;height:32px;display:grid;place-items:center;border:1px solid var(--dc-border);border-radius:8px;background:#fff;cursor:pointer}
.preview-name{font-size:20px;margin:22px 0 8px}
.preview-definition{font-size:14px;color:var(--dc-text-2);line-height:1.7;padding:14px;border-radius:10px;background:var(--dc-primary-soft)}
.preview-info{display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid var(--dc-border);padding:12px 0;font-size:13px}
.preview-info span{color:var(--dc-text-2)}.preview-info b{font-size:12px;overflow-wrap:anywhere;text-align:right}
.preview-info button{display:inline-flex;align-items:center;gap:6px;color:var(--dc-primary);border:0;background:transparent;cursor:pointer}
.authorized .detail-head{padding:18px 22px}
.authorized .detail-head h1{font-size:24px;margin:5px 0 1px}
.authorized .detail-head p{margin-top:3px}
.authorized .meta-strip{padding:10px 4px}
.authorized .meta-strip>div{padding:6px 16px}
.authorized .table-actions{justify-content:flex-start;gap:12px;flex-wrap:wrap}
.authorized .table-actions :deep(.el-input){width:min(100%,305px);max-width:100%}
.wide-fields{display:inline-flex;align-items:center;gap:6px;color:var(--dc-primary-strong);cursor:pointer;background:transparent;border:0;font-size:13px;padding:6px}
.authorized #asset-panel-columns .dc-table-wrap{max-height:65vh;scrollbar-width:thin}
.authorized #asset-panel-columns th{position:sticky;top:0;z-index:1;white-space:nowrap}
.authorized #asset-panel-columns :is(th,td){padding:7px 9px;font-size:13px}
.authorized #asset-panel-columns .field-with-icon code{white-space:nowrap;overflow-wrap:normal}
.authorized #asset-panel-columns .dc-table td:nth-child(3){min-width:86px}
.authorized #asset-panel-columns .dc-table td:nth-child(5){min-width:148px;line-height:1.7}
.authorized #asset-panel-columns .dc-table td:nth-child(6){width:34%;line-height:1.65;overflow-wrap:anywhere}
.authorized .pk{color:#a75e05;flex:none}
.mapping-link{display:inline-flex;gap:5px;align-items:center;font-size:13px;white-space:nowrap;color:var(--dc-primary-strong);border:0;background:none;padding:5px;cursor:pointer}
.mapping-link:hover{background:var(--dc-primary-soft);border-radius:6px}
.authorized .detail-head{background:#fff;box-shadow:var(--dc-shadow-sm);border-radius:12px 12px 0 0;border-bottom:0;padding-block:13px}
.authorized .meta-strip{margin-top:0;border-radius:0 0 12px 12px;box-shadow:var(--dc-shadow-sm);padding:6px}
.authorized .meta-strip b,.authorized .meta-strip span{font-size:13px;margin:0}
.authorized .detail-layout{gap:14px;margin-top:14px}
.authorized .reference-preview{padding:3px 6px;font-size:12px}
.authorized .reference-preview{white-space:nowrap}
.preview-values .dc-table{min-width:0;table-layout:fixed;overflow-wrap:anywhere}
.preview-values .dc-table :is(td,th){padding:10px}
@media(min-width:1061px){
  .authorized .wide{grid-template-columns:minmax(0,1fr)}
  .authorized .wide .detail-side{grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr))}
  .authorized .detail-head h1{margin:0}
}
@media(max-width:1060px){.wide-fields{display:none}}
@media(max-width:720px){
  .authorized .table-actions :deep(.el-input){width:100%}
  .authorized .meta-strip>div{border:0;padding:4px 10px}
  .authorized .detail-head{padding:14px}
}
.binding-note{display:block;font-size:13px;color:var(--dc-text-2);margin:3px 0 12px;line-height:1.7;overflow-wrap:anywhere}
.preview-values .el-input,.preview-values .dc-table-wrap{margin-bottom:12px}
.preview-values{margin-top:22px}.preview-values h4{display:flex;align-items:center;gap:8px;margin:0 0 10px}
.preview-values h4 small{color:var(--dc-text-3);font-weight:400}
.preview-values .dc-table{min-width:0}.preview-values .dc-table th,.preview-values .dc-table td{padding:9px;font-size:12px}
.preview-hint{font-size:12px;color:var(--dc-text-3)}
.preview-full-link{display:flex;justify-content:center;align-items:center;gap:8px;margin-top:24px;padding:12px;border-radius:9px;background:var(--dc-primary);color:#fff;font-size:13px;font-weight:700}
.preview-error{display:flex;align-items:center;gap:8px;margin-top:24px;color:var(--dc-danger);font-size:13px}
.detail-head{border-color:#cbdff8;background:linear-gradient(120deg,#fff,#f4f9ff);box-shadow:var(--dc-shadow-md);padding:29px}.detail-head h1{font-size:29px;color:#1a3a6a}.detail-head .head-actions :deep(.el-button){font-size:14px}.meta-strip{background:#fff;border-color:#d1e2f8;box-shadow:0 5px 19px rgba(35,84,156,.07)}.meta-strip span{font-size:13px}.meta-strip b{font-size:14px}.detail-main{border-color:#d3e2f7;box-shadow:var(--dc-shadow-sm)}.detail-main :deep(.el-tabs__item){font-size:14px;font-weight:680;height:52px}.detail-main :deep(.el-tabs__item.is-active){color:#2466d5}.detail-main :deep(.el-tabs__active-bar){background:#276dec}.side-card{border-color:#d4e3f7;background:linear-gradient(140deg,#fff,#fafcff);box-shadow:var(--dc-shadow-sm)}.side-card h3{font-size:16px;color:#274a7b}.side-card dl{font-size:13px}.reference-preview{font-size:13px;padding:6px 9px}.reference-preview:hover{border-color:#a8c8f9}.dc-table td{font-size:14px}.dc-table th{font-size:13px}@media(max-width:760px){.detail-head{padding:20px}.detail-head h1{font-size:24px}}

.head-main{display:flex;align-items:center;gap:14px}
.heading-copy{min-width:0}
.detail-head .head-tags,.tech-row{display:flex;align-items:center;flex-wrap:wrap;gap:7px 12px}
.tech-row{margin-top:7px;color:var(--dc-text-2);font-size:12px}
.tech-row .dc-tech{font-size:13px;font-weight:550;color:#496587;white-space:normal}
.tech-row span{border-left:1px solid var(--dc-border);padding-left:12px}
.head-tags .status{background:#fff5e3;color:#965413;border-radius:6px;font-weight:600;padding:3px 7px}
.head-tags .status.online{background:#eafaf4;color:#087358}
.authorized .detail-head{padding-block:18px}
.authorized .meta-strip{padding:10px 12px}
.authorized .meta-strip>div{padding:4px 12px}
.authorized .detail-layout{margin-top:18px;gap:18px}
.authorized .detail-side .dc-eyebrow,.authorized .section-block .dc-eyebrow{display:none}
.authorized .section-block p,.authorized .kv-grid b,.authorized .caliber b,.authorized .schedule-grid b{font-size:14px}
.authorized .detail-main .caliber{background:#f4f8ff;border-color:#dce7f7}
.authorized .caliber b{color:var(--dc-primary-strong)}
.field-count{margin-left:0;font-size:12px;padding:2px 6px;background:#f1f5fb;border-radius:5px}
[aria-selected=true] .field-count{background:var(--dc-primary-soft)}
.authorized .dataset-tabs{gap:0 clamp(16px,2vw,32px)}
.authorized .dataset-tabs button{padding-block:13px;font-weight:600}
.authorized .table-actions{gap:9px}
.authorized .table-actions b{font-size:13px;color:var(--dc-text-2);font-weight:500;margin-left:auto}
.table-actions select,.primary-filter,.wide-fields,.clear-fields{display:inline-flex;align-items:center;gap:6px;min-height:34px;max-width:100%;padding:6px 10px;border-radius:7px;background:white;color:var(--dc-text-2);border:1px solid var(--dc-border-strong);font-size:13px;cursor:pointer}
.primary-filter[aria-pressed=true],.wide-fields[aria-pressed=true]{background:var(--dc-primary-soft);border-color:#8bb2f8;color:var(--dc-primary-strong)}
.clear-fields{border-color:transparent;color:var(--dc-primary-strong)}
.authorized #asset-panel-columns :is(th,td){padding:9px 10px}
.authorized #asset-panel-columns th{background:#f2f6fc;color:#4e6682}
.authorized #asset-panel-columns .dc-table tr:is(.marked,:focus-within) td{background:#edf5ff}
.authorized #asset-panel-columns .dc-table tr:is(.marked,:focus-within) td:first-child{box-shadow:inset 3px 0 var(--dc-primary)}
.authorized #asset-panel-columns .reference-preview{padding:4px 5px;background:transparent;border-color:transparent}
.authorized #asset-panel-columns .reference-preview:hover{background:var(--dc-primary-soft)}
.authorized .dc-table-wrap .data-type{font-size:13px}
@container(min-width:1020px){
  .authorized #asset-panel-columns td{font-size:14px}
}
@container(max-width:600px){
  .authorized .dataset-tabs{gap:0 8px}
  .authorized .table-actions{align-items:center;flex-direction:row}
  .authorized .table-actions :deep(.el-input){width:100%}
  .authorized .table-actions b{margin-left:0}
}
@media(max-width:650px){
  .head-main{align-items:flex-start;gap:8px}
  .authorized .detail-head h1{font-size:20px}
  .tech-row span{border:none;padding:0}
}
.detail-layout.wide{grid-template-columns:minmax(0,1fr)}
.detail-head .heading-copy h1{font:700 clamp(18px,2vw,25px)/1.3 ui-monospace,monospace;overflow-wrap:anywhere}
.head-main .tech-row{font-size:15px}
.detail-head .head-main .tech-row span{padding-left:0;border:0}
.detail-head .heading-copy h1{margin:0}
.detail-head+.meta-strip{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:0;padding:14px 12px}
.detail-head+.meta-strip>div{display:flex;flex-flow:column nowrap;align-items:flex-start;gap:5px;min-width:0;padding:2px 16px;border:0;border-inline-start:1px solid #e6edf6}
.detail-head+.meta-strip>div:first-child{border:0}
.meta-strip>div span{color:#63768d;font-size:12px}
.detail-head+.meta-strip>div b{font-weight:600;font-size:14px;line-height:1.5}
.inventory-layout{display:grid;gap:18px;grid-template-columns:minmax(0,1fr) minmax(0,1.85fr);padding:4px 0 18px;overflow-wrap:anywhere}
.inventory-layout :is(h2,h3){display:flex;align-items:center;gap:8px;margin:0 0 12px;font-size:15px;color:#1d3757}
.inventory-layout svg{color:#4678b9}
.meaning p{margin:0;color:#435a76;white-space:pre-line}
.meaning section{margin-top:20px}
.meaning section h3{font-size:13px;margin-bottom:5px}
.scope-note{background:linear-gradient(100deg,#f0f6ff,#f8faff);border-left:3px solid #8aafec;padding:12px 15px;border-radius:0 8px 8px 0}
.inventory-groups{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.meaning,.inventory-groups section{border:1px solid #e2e9f2;border-radius:10px;padding:18px}
.meaning{background:linear-gradient(150deg,#f6f9ff,white 72%)}
.inventory-layout h3 svg,.inventory-layout h2 svg{color:var(--dc-primary)}
.inventory-groups dd{font-weight:500}
.inventory-groups dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:8px 16px;font-size:13px;margin:0}
.inventory-groups dt,.inventory-groups dd.missing{color:#63758b}.inventory-groups dd{margin:0;color:#263f5e}
.inventory-groups section:last-child{grid-column:1/-1}
.inventory-groups section:last-child dl{grid-template-columns:repeat(2,auto minmax(0,1fr))}
.pending{border-top:1px solid #e5edf5;padding-top:12px;font-size:13px;color:var(--dc-text-2);margin-bottom:16px}.pending summary,.direct-edges summary{cursor:pointer}
[data-kind]{--ink:#566781;--wash:#f1f4fa;--dot:#8795ac}
[data-kind=dimension]{--ink:#275d9f;--wash:#ebf3ff;--dot:#598cdf}
[data-kind=measure]{--ink:#0a6c5a;--wash:#e5f6f0;--dot:#35a68c}
[data-kind=code]{--ink:#694698;--wash:#f3edfe;--dot:#9772ce}
[data-kind=technical]{--ink:#4c5b7a;--wash:#edf0f7;--dot:#7888a6}
[data-kind=business]{--ink:#875910;--wash:#fff4df;--dot:#cc913a}
.field-uses button[data-kind],.usage-labels small[data-kind]{display:inline-flex;align-items:center;gap:6px;color:var(--ink)}
.field-uses button i,.usage-labels small[data-kind]:before{content:'';width:6px;height:6px;border-radius:50%;background:var(--dot)}
.field-uses button[data-kind]:is(:hover,[aria-pressed=true]),.usage-labels small[data-kind]{background:var(--wash);border-color:var(--dot)}
.field-uses button span{font-size:11px;line-height:18px;min-width:20px;padding:0 5px;border-radius:5px;background:var(--wash);font-variant-numeric:tabular-nums}
.field-uses button[data-kind][aria-pressed=true] span{background:#fff}
.field-uses button[aria-pressed=true]{font-weight:600}
.field-uses button:first-child[aria-pressed=true]{color:white;background:var(--dc-primary);border-color:var(--dc-primary)}
.field-uses button[data-kind]:not(:hover,[aria-pressed=true]){color:var(--dc-text-2)}
.field-uses button[data-kind] span{color:var(--ink)}
.usage-labels small[data-kind]{font-size:12px;font-weight:600;line-height:1.6;padding:2px 8px;border-radius:5px}
.authorized #asset-panel-columns thead th{position:sticky;top:0;z-index:1;box-shadow:0 1px #dce6f2}
.authorized #asset-panel-columns .dc-table tbody tr:nth-child(even):not(.marked,:focus-within){background:#f8fafd}
.authorized #asset-panel-columns .dc-table tbody tr:not(.marked,:focus-within) td{background:transparent;border-color:#edf2f8}
.authorized #asset-panel-columns .dc-table tbody tr:not(.marked):hover td{background:#eaf3ff}
.authorized #asset-panel-columns .usage-labels{margin:0;gap:4px}
#asset-panel-columns .usage-labels small{white-space:normal}
#asset-panel-columns .field-link code{font:600 13px/1.6 var(--dc-mono);color:var(--dc-primary-strong)}
#asset-panel-columns td:nth-child(3) .field-link{color:var(--dc-text);font-weight:500}
#asset-panel-columns td:nth-child(3) .field-link:hover{color:var(--dc-primary)}
#asset-panel-columns .data-type{display:inline-block;max-width:100%;padding:2px 6px;font:12px/1.6 var(--dc-mono);color:#495d76;background:#eef2f7;border-radius:5px;overflow-wrap:anywhere}
#asset-panel-columns .pk{margin-left:6px;vertical-align:middle}
#asset-panel-columns .field-definition{color:#486079}
.authorized #asset-panel-columns td.field-definition{font-size:13px}
.authorized #asset-panel-columns :is(td,th):first-child:not([colspan]){width:54px;text-align:center}
.authorized #asset-panel-columns td:nth-child(2){min-width:135px}
.primary-note{display:inline-flex;align-items:center;gap:5px;font-size:12px;color:#895c0b}
.field-profile .field-heading{border:1px solid color-mix(in srgb,var(--dot) 23%,white)}
.field-heading .table-name{flex:1;min-width:0}
.field-format code{font:600 13px/1.6 var(--dc-mono);padding:2px 7px;background:#ffffffc9;border-radius:5px}
.authorized #asset-panel-columns td:first-child{color:#647891;font-variant-numeric:tabular-nums}
.field-heading{background:linear-gradient(108deg,var(--wash),#fbfcff);padding:15px 18px;border-radius:12px}
.field-heading h2{font:650 21px/1.4 var(--dc-mono);margin:10px 0 7px}
.field-heading h2 span{font:500 16px/1.5 system-ui;color:#405572}
.field-heading .usage-labels{margin:0;gap:10px}
.field-heading .usage-labels small{background:#fff}
.field-heading .table-name,.field-format{font:13px/1.5 var(--dc-mono);color:#4e627c}
.field-format{display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-family:inherit}
.field-format code{color:var(--ink)}
.direct-edges{border-top:1px solid var(--dc-border);padding:14px 0;font-size:13px;margin-top:12px}
.direct-edges summary{font-weight:600}
@media(max-width:1140px){
  .inventory-layout{grid-template-columns:1fr}
  .inventory-groups{padding:0;border:0}
}
@media(max-width:880px){
  .detail-head+.meta-strip{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
  .detail-head+.meta-strip>div{border:0;padding:2px 6px}
}
@media(max-width:650px){
  .inventory-groups{grid-template-columns:1fr}
  .inventory-groups section:last-child dl{grid-template-columns:auto 1fr}
  .field-profile{padding:0}
}

.timeline{padding:6px 0}
.timeline article{display:grid;grid-template-columns:148px minmax(0,1fr);gap:18px;position:relative}
.timeline article>div{padding:0 0 26px 22px;border-left:2px solid var(--dc-border);position:relative}
.timeline article:last-child>div{border-color:transparent;padding-bottom:10px}
.timeline article>div::before{content:"";position:absolute;left:-6px;top:7px;width:10px;height:10px;border-radius:50%;background:#92abcb;box-shadow:0 0 0 4px #f2f6fb}
.timeline article:first-child>div::before{background:var(--dc-primary);box-shadow:0 0 0 4px var(--dc-primary-soft)}
.timeline time{font:13px/25px var(--dc-mono);color:var(--dc-text-2)}
.timeline header,.timeline small{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.timeline small{gap:5px;font-size:12px;color:var(--dc-text-2)}
.timeline b{background:var(--dc-primary-soft);color:var(--dc-primary-strong);font-size:12px;border-radius:5px;padding:3px 8px}
.timeline p{white-space:pre-wrap;overflow-wrap:anywhere;color:#3e536f;font-size:14px;margin:8px 0 0}
.schedule-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-top:20px}
.schedule-grid>div{display:grid;grid-template-columns:36px minmax(0,1fr);gap:4px 12px;align-content:start;padding:18px}
.schedule-grid svg{grid-row:span 2;background:var(--dc-primary-soft);width:36px;height:36px;padding:9px;color:var(--dc-primary);border-radius:9px}
.schedule-grid span{margin:0;font-size:13px}
.schedule-grid b,.schedule-grid code{font-size:14px;color:var(--dc-text);overflow-wrap:anywhere}
.schedule-grid .schedule-plan{grid-column:1/-1;background:#f8faff}
.schedule-plan b{font-weight:500;white-space:pre-line}
@container(max-width:760px){
  .schedule-grid{grid-template-columns:1fr}
  .dataset-tabs svg{display:none}
}
@container(max-width:520px){
  .timeline article{grid-template-columns:1fr;gap:5px}
  .timeline time{margin-left:24px}
  .dataset-tabs button{gap:3px}
  .field-count{display:none}
}
</style>
