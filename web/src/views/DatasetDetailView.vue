<template>
  <div class="dc-page" :class="{authorized:!!scoped}"><div class="dc-container">
    <button class="dc-back" @click="scoped ? emit('back') : router.back()"><ArrowLeft :size="16"/>{{scoped?(backLabel||'返回检索结果'):'返回资产列表'}}</button>
    <slot name="context"/>
    <section v-if="data" class="detail-head dc-card">
      <div class="head-main">
        <AssetIcon type="TABLE" :size="22"/>
        <div class="heading-copy">
          <div class="head-tags">
            <h1>{{data.bizName || data.tableName}}</h1>
            <span v-if="data.layerCode" class="dc-chip">{{data.layerCode}}</span>
            <span v-if="data.status" class="status" :class="{online:data.status==='ONLINE'}">
              <CircleCheck v-if="data.status==='ONLINE'" :size="13"/><Clock3 v-else :size="13"/>{{data.status==='ONLINE'?'在用':data.status}}
            </span>
          </div>
          <div class="tech-row">
            <code class="dc-tech">{{data.tableName}}</code>
            <span v-if="data.catalogCode">{{data.catalogCode}}</span>
            <span>{{data.assetId}}</span>
            <CorrectionForm v-if="scoped && !readOnly" :name="scoped.tableName" :target="{kind:'table',targetId:scoped.assetId}"/>
          </div>
        </div>
      </div>
      <AssetOperationBar kind="TABLE" :scoped="!!scoped" :read-only="readOnly" :validate="validate" @operation="operation" :asset="data" :columns="exportColumns" :columns-complete="columnsComplete"/>
    </section>

    <section v-if="data" class="meta-strip dc-card">
      <div><span>技术负责人</span><b>{{data.techOwner||'—'}}</b></div><div><span>业务负责人</span><b>{{data.bizOwner||'—'}}</b></div><div><span>更新频率</span><b>{{data.updateFreq||'—'}}</b></div><div><span>最近更新</span><b>{{formatTime(data.dataUpdatedAt)}}</b></div><div><span>工作空间</span><b>{{data.workspaceCode||'—'}}</b></div>
    </section>

    <div v-if="data" class="detail-layout" :class="{wide:scoped && (tab==='relations' || tab==='sql' || (tab==='columns' && wideFields))}">
      <section class="dc-card detail-main">
        <nav class="dataset-tabs" aria-label="数据集详情页签" role="tablist">
          <button v-for="([id,title],index) in panes" :key="id" :id="'asset-tab-'+id" role="tab" type="button"
            :aria-controls="'asset-panel-'+id" :aria-selected="id===tab" :tabindex="id===tab?0:-1"
            @click="tab=id" @keydown="moveTab($event,index)">{{ title }}
            <span v-if="id==='columns' && scoped" class="field-count" aria-hidden="true">{{columns.length}}</span>
          </button>
        </nav>
          <div id="asset-panel-overview" role="tabpanel" aria-labelledby="asset-tab-overview" v-show="tab==='overview'"><div class="section-block">
            <p v-if="scoped && missing.length" class="dc-muted">待补登记 · {{ missing.join('、') }}</p>
            <span class="dc-eyebrow">OVERVIEW</span><h2>资产定义</h2><p>{{data.bizDefinition||'暂无业务定义。'}}</p><div class="caliber"><b>统计口径</b><p>{{data.statCaliber||'暂无统计口径。'}}</p></div><div class="kv-grid"><div><span>数据粒度</span><b>{{data.grain||'—'}}</b></div><div><span>数据来源</span><b>{{data.dataSourceDesc||'—'}}</b></div><div><span>使用说明</span><b>{{data.usageNotes||'—'}}</b></div><div><span>所属目录</span><b>{{data.catalogCode||'—'}}</b></div></div></div></div>
          <div id="asset-panel-columns" role="tabpanel" aria-labelledby="asset-tab-columns" v-show="tab==='columns'">
            <div v-if="scoped" class="field-uses" role="group" aria-label="按业务用途筛选">
              <button :aria-pressed="!usage" @click="usage=''">全部用途</button>
              <button v-for="g in groups" :key="g.key" :aria-pressed="usage===g.key" @click="usage=usage===g.key?'':g.key">{{g.label}} {{g.count}}</button>
              <button v-if="columns.some(c=>c.isBusinessDate||c.partitionOrder)" :aria-pressed="usage==='period'" @click="usage=usage==='period'?'':'period'">统计日期与分区</button>
            </div>
            <p v-if="scoped" class="usage-tip">{{usageHint}}</p>
            <div class="table-actions">
              <el-input v-model="columnKeyword" clearable placeholder="搜索字段名、中文名或标准号" aria-label="搜索字段" :prefix-icon="Search"/>
              <select v-if="scoped" v-model="columnType" aria-label="字段类型">
                <option value="">全部类型</option>
                <option v-for="type in columnTypes" :key="type" :value="type">{{type}}</option>
              </select>
              <button v-if="scoped && primaryCount" class="primary-filter" :aria-pressed="primaryOnly" @click="primaryOnly=!primaryOnly">
                <KeyRound :size="14" class="pk"/>主键成员 {{primaryCount}}
              </button>
              <b aria-live="polite">{{hasFieldFilter ? filteredColumns.length+' / ' : ''}}{{columns.length}} 个字段</b>
              <button v-if="scoped && hasFieldFilter" class="clear-fields" @click="clearFieldFilters">清除筛选</button>
            <button v-if="scoped" class="wide-fields" :aria-pressed="wideFields" @click="wideFields=!wideFields">
              <component :is="wideFields?Minimize2:Maximize2" :size="14"/>{{wideFields?'还原布局':'展开字段区'}}
            </button></div><div class="dc-table-wrap"><table class="dc-table"><thead><tr><th>序号</th><th>字段名</th><th>中文名</th><th>类型</th><th>业务定义</th><th>标准/码表</th><th v-if="scoped">字段血缘</th></tr></thead><tbody><tr v-for="c in filteredColumns" :key="c.assetId" :class="{marked:scoped && (c.assetId===focusField || c.assetId===column?.assetId)}"><td>{{c.ordinalNo}}</td><td><button v-if="scoped" class="field-link field-with-icon" @click="showColumn(c)"><KeyRound v-if="c.isPrimaryKey" class="pk" aria-label="主键成员" :size="15"/><AssetIcon v-else type="COLUMN" :size="16" mode="inline"/><code class="dc-tech">{{c.columnName}}</code></button><RouterLink v-else class="field-link field-with-icon" :to="`/fields/${c.assetId}`"><AssetIcon type="COLUMN" :size="16" mode="inline"/><code class="dc-tech">{{c.columnName}}</code></RouterLink></td><td><button v-if="scoped" class="field-link" @click="showColumn(c)">{{c.cnName||'—'}}</button><RouterLink v-else class="field-link" :to="`/fields/${c.assetId}`">{{c.cnName||'—'}}</RouterLink><div v-if="scoped" class="usage-labels">
              <small :data-kind="c.fieldKind">{{kindLabel(c)}}</small><small v-for="tag in usageLabels(c)" :key="String(tag)">{{tag}}</small>
            </div></td><td><span class="data-type"><Code2 :size="13"/>{{c.dataType}}</span></td><td>{{c.bizDefinition||'—'}}</td><td><div class="reference-actions">
  <button v-if="c.standardNo" class="reference-preview" :title="'速览数据标准 '+c.standardNo" @click="openPreview('STANDARD',c.standardNo)"><AssetIcon type="STANDARD" :size="14" mode="inline"/>{{c.standardNo}}<PanelRightOpen :size="13"/></button>
  <button v-if="c.codeTableNo" class="reference-preview" :title="'速览码表 '+c.codeTableNo" @click="openPreview('CODE_TABLE',c.codeTableNo)"><AssetIcon type="CODE_TABLE" :size="14" mode="inline"/>{{c.codeTableNo}}<PanelRightOpen :size="13"/></button>
  <span v-if="!c.standardNo && !c.codeTableNo">—</span>
</div></td>
            <td v-if="scoped"><button class="mapping-link" :aria-label="'追踪血缘 '+c.columnName" @click="traceField(c.assetId)">
              <GitFork :size="15"/>{{linkCounts.get(c.assetId) ? linkCounts.get(c.assetId)+(scoped.fieldLinksTruncated?'+':'')+' 条' : '追踪'}}
            </button></td></tr>
            <tr v-if="!filteredColumns.length"><td :colspan="scoped?7:6" class="dc-empty">{{columns.length?'没有匹配字段，请调整关键词。':'当前授权范围内暂无字段。'}}</td></tr>
          </tbody></table></div></div>
          <div id="asset-panel-relations" role="tabpanel" aria-labelledby="asset-tab-relations" v-show="tab==='relations'"><slot v-if="scoped" name="relations" :open-field="openField" :focus-field="focusField" :set-focus="setFocus"/><DatasetRelationPanel v-else :dataset-id="data.assetId" /></div>
          <div id="asset-panel-sql" role="tabpanel" aria-labelledby="asset-tab-sql" v-show="tab==='sql'">
          <ScopedSqlTemplates v-if="scoped" :period="period" :row="scoped" :read-only="readOnly" :validate="validate">
            <template #associations="{day}">
              <AssetContracts v-if="!readOnly && tab==='sql'" :asset-id="scoped.assetId" :period="day"
                @plan="value=>emit('navigate','agent',{openContract:true,datasetId:scoped?.assetId,period:value})"/>
            </template>
          </ScopedSqlTemplates>
          <div v-else-if="sqlRows.length" class="sql-list"><article v-for="x in sqlRows" :key="x.sqlCode"><div><span class="dc-chip">{{x.dialect}}</span><h3>{{x.title}}</h3><p>{{x.question}}</p></div><pre>{{x.sqlText}}</pre></article></div><div v-else class="dc-empty">暂无常用 SQL。</div></div>
          <div id="asset-panel-changes" role="tabpanel" aria-labelledby="asset-tab-changes" v-show="tab==='changes'"><p v-if="scoped?.changesTruncated" class="dc-muted">当前列出最近 50 条变更。</p><div class="timeline" v-if="changes.length"><article v-for="x in changes" :key="x.id"><span>{{formatTime(x.changeDate)}}</span><div><b>{{x.changeType}}</b><p>{{x.content}}</p><small>{{x.changedBy||'系统'}}</small></div></article></div><div v-else class="dc-empty">暂无变更记录。</div></div>
          <div id="asset-panel-schedule" role="tabpanel" aria-labelledby="asset-tab-schedule" v-show="tab==='schedule'"><div class="schedule-grid"><div><span>更新频率</span><b>{{data.updateFreq||'—'}}</b></div><div><span>调度计划</span><b>{{data.scheduleDesc||'—'}}</b></div><div><span>调度节点</span><code class="dc-tech">{{data.scheduleNode||'—'}}</code></div><div><span>最近数据更新时间</span><b>{{formatTime(data.dataUpdatedAt)}}</b></div></div></div>
        <slot name="rules"/>
      </section>

      <aside class="detail-side">
        <slot name="actions"/>
        <section class="dc-card side-card"><span class="dc-eyebrow">ASSET PROFILE</span><h3>资产标识</h3><dl><div><dt>Asset ID</dt><dd>{{data.assetId}}</dd></div><div><dt>物理表名</dt><dd class="dc-tech">{{data.tableName}}</dd></div><div><dt>生命周期</dt><dd>{{data.status}}</dd></div></dl></section>
        <section class="dc-card side-card"><span class="dc-eyebrow">TAGS</span><h3>资产标签</h3><div class="tag-wrap"><span v-for="x in tags" :key="x.code" class="dc-chip">{{x.name}}</span><span v-if="!tags.length" class="dc-muted">暂无标签</span></div></section>
        <section class="dc-card side-card lineage-entry"><span class="dc-eyebrow">RELATIONS</span><h3>关联与血缘</h3><p>查看这张表的上下游关系与字段级来源。</p><button @click="tab='relations'"><GitFork :size="14"/>查看关系与血缘</button></section>
      </aside>
    </div>
    <ScopedTableAssistant v-if="scoped && consulting && access.available && !readOnly" :row="scoped" :field="askField" :period="period"
      @navigate="(page,context)=>emit('navigate',page,context)" @close="consulting=false" @run="(id,day)=>emit('run',id,day)" @unavailable="consulting=false;validate?.()"/>
    <el-drawer v-if="scoped" v-model="columnOpen" @close="columnOpen=false" :size="'min(550px,96vw)'" append-to-body title="字段详情">
      <section v-if="column && columnOpen" class="field-profile">
        <span class="dc-eyebrow">{{scoped.tableName}}</span>
        <h2>{{column.cnName||column.columnName}}</h2>
        <CorrectionForm v-if="!readOnly" :name="scoped.tableName+'.'+column.columnName" :target="{kind:'field',targetId:column.assetId}"/><code>{{column.columnName}}</code>
        <div class="usage-labels"><small :data-kind="column.fieldKind">{{kindLabel(column)}}</small>
          <small v-if="column.isPrimaryKey">主键成员</small>
          <small v-for="tag in usageLabels(column)" :key="String(tag)">{{tag}}</small>
        </div>
        <p>{{kindHints[column.fieldKind||'unknown']}}</p>
        <p v-if="column.businessRole">业务角色 · {{column.businessRole}}</p>
        <p v-if="column.isBusinessDate">统计日期指这行数据所属的业务日期，例如月末余额所属的月末日。</p>
        <p v-if="column.partitionOrder">分区字段用于定位存储范围。{{scoped.queryProfile?.requiredPartition?'查询时必须指定。':''}}{{scoped.queryProfile?.partitionDayOffset?'相对统计日偏移 '+scoped.queryProfile.partitionDayOffset+' 天。':''}}</p>
        <p>{{column.bizDefinition||column.description||'暂无业务定义。'}}</p>
        <AssetOperationBar kind="COLUMN" :key="column.assetId" :asset="column" scoped :validate="validate" :read-only="readOnly" @operation="operation"/>
        <div class="kv-grid">
          <div><span>数据类型</span><b>{{column.dataType}}</b></div><div><span>计量单位</span><b>{{column.unit||'未登记'}}</b></div>
          <div><span>数据标准</span><el-button v-if="column.standardNo" link type="primary" @click="openPreview('STANDARD',column.standardNo)">{{column.standardNo}} ↗</el-button><b v-else>未绑定</b></div>
          <div><span>码表</span><el-button v-if="column.codeTableNo" link type="primary" @click="openPreview('CODE_TABLE',column.codeTableNo)">{{column.codeTableNo}} ↗</el-button><b v-else>未绑定</b></div>
        </div>
        <h3>直接字段血缘</h3>
        <p v-for="(f,index) in columnEdges" :key="index"><code>{{f.source.table}}.{{f.source.column}} → {{f.target.table}}.{{f.target.column}}</code> · {{f.evidence==='CONFIRMED'?'已确认':'待核验'}}</p>
        <p v-if="scoped.fieldLinksTruncated">本表仅载入前 200 条直接字段映射，未列出的关联仍可能存在。</p>
        <p v-if="!columnEdges.length">{{scoped.fieldLinksTruncated?'已载入的映射中未找到此字段。':'当前可见范围内没有该字段的直接血缘。'}}</p>
      </section>
    </el-drawer>
    <el-dialog v-if="scoped" v-model="naming" title="检查本表字段命名" width="min(650px,94vw)">
      <p>核对小写英文、数字与下划线组合，以及重名和中文名缺失。仅检查当前字段，不修改字典。</p>
      <p v-for="c in columns" :key="c.assetId"><code>{{c.columnName}}</code>　{{namingResult(c)}}</p>
    </el-dialog>
    <el-drawer v-model="previewOpen" :size="previewDrawerWidth" direction="rtl" :with-header="false" append-to-body>
      <div class="reference-drawer">
        <header class="drawer-header">
          <AssetIcon :type="previewKind" :size="20"/>
          <div><span class="dc-eyebrow">CONTEXT PREVIEW</span><h2>{{previewKind==='CODE_TABLE'?'码表速览':'数据标准速览'}}</h2></div>
          <button class="drawer-close" title="关闭速览" aria-label="关闭速览" @click="previewOpen=false"><X :size="18"/></button>
        </header>
        <div v-if="previewLoading" class="dc-empty">正在获取关联资产…</div>
        <div v-else-if="previewError" class="preview-error"><TriangleAlert :size="18"/>{{previewError}}</div>
        <template v-else-if="previewData">
          <h3 class="preview-name">{{previewData.name || previewData.standardName || previewData.codeTableName || previewCode}}</h3>
          <code class="dc-tech">{{previewCode}}</code>
          <p v-if="scoped" class="preview-definition">以下关联仅限本表已授权字段。字段说明见下方绑定清单。</p>
          <p v-else class="preview-definition">{{previewData.definition || previewData.description || '暂无已登记的业务定义。'}}</p>
          <div class="preview-info"><span>资产编号</span><b>{{previewData.assetId || '—'}}</b></div>
          <div class="preview-info"><span>状态</span><b>{{previewData.status || '未登记'}}</b></div>
          <div v-if="previewKind==='STANDARD' && previewData.codeTableNo" class="preview-info">
            <span>关联码表</span>
            <button @click="openPreview('CODE_TABLE',previewData.codeTableNo)">{{previewData.codeTableNo}} <PanelRightOpen :size="13"/></button>
          </div>
          <section v-if="previewKind==='CODE_TABLE'" class="preview-values">
            <h4><ListTree :size="16"/>码值列表 <small>{{previewValues.length}} 项</small></h4>
            <el-input v-if="previewValues.length" v-model="valueFilter" clearable placeholder="搜索码值或名称" aria-label="搜索码值或名称" @input="valueLimit=40"/>
            <div v-if="matchingValues.length" class="dc-table-wrap"><table class="dc-table"><thead><tr><th>代码</th><th>名称</th></tr></thead><tbody>
              <tr v-for="row in matchingValues.slice(0,valueLimit)" :key="String(row.value)"><td><code class="dc-tech">{{row.value}}</code></td><td>{{row.name || '—'}}</td></tr>
            </tbody></table></div>
            <el-button v-if="matchingValues.length>valueLimit" link type="primary" @click="valueLimit+=40">加载更多（剩余 {{matchingValues.length-valueLimit}} 项）</el-button>
            <p v-if="!previewValues.length" class="preview-hint">{{scoped?'本表已绑定编号，当前授权范围内暂无可展示的码值。':'暂无可展示码值。'}}</p>
            <p v-else-if="!matchingValues.length" class="preview-hint">没有匹配的码值，请调整关键词。</p>
            <el-button v-if="scoped && !readOnly && matchingValues.length" size="small" :loading="exporting" @click="exportValues">导出匹配码值 CSV（{{ matchingValues.length }}）</el-button>
          </section>
          <section v-if="scoped" class="preview-values"><h4>本表绑定字段</h4>
            <p v-for="c in previewData.columns" :key="c.assetId"><el-button link type="primary" @click="previewOpen=false;showColumn(c)">{{c.columnName}} · {{c.cnName || '未登记中文名'}}</el-button>
              <span class="binding-note">{{c.bizDefinition || c.description || '暂无字段说明'}}</span>
            </p>
          </section>
          <RouterLink v-else class="preview-full-link" :to="previewKind==='CODE_TABLE' ? `/code-tables/${previewCode}` : `/standards/${previewCode}`" @click="previewOpen=false">打开完整资产详情 <ArrowUpRight :size="15"/></RouterLink>
        </template>
      </div>
    </el-drawer>
    <div v-if="!data" class="dc-empty">正在加载数据集详情…</div>
  </div></div>
</template>

<script setup lang="ts">
import CorrectionForm from '@/components/CorrectionForm.vue'
import { computed, nextTick, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ArrowLeft, ArrowUpRight, CircleCheck, Clock3, Code2, KeyRound, GitFork, Maximize2, Minimize2, ListTree, PanelRightOpen, Search, TriangleAlert, X } from 'lucide-vue-next'
import AssetIcon from '@/components/AssetIcon.vue'
import AssetOperationBar from '@/components/AssetOperationBar.vue'
import api from '@/api/client'
import DatasetRelationPanel from '@/components/DatasetRelationPanel.vue'
import { makeCsv } from '@/utils/assetExport'
import { activityApi, assetApi } from '@/api/client'
import { useCapabilities } from '@/api/portalCapabilities'
import ScopedTableAssistant from '@/components/ScopedTableAssistant.vue'
import type { NavigationRequest } from '@/api/portalNavigation'
import AssetContracts from '@/components/AssetContracts.vue'
import { kindHints, kindLabels, fieldGroups, usageLabels } from '@/utils/fieldUsage'
import ScopedSqlTemplates from '@/components/ScopedSqlTemplates.vue'
import type { ScopedDatasetDetail,ScopedColumn } from '@/api/client'
const {access,refresh}=useCapabilities()
// Render explicit panels. The tab library's vnode traversal can invoke an
// unmounted functional icon without Vue's slot context and blank the detail.
const panes=[["overview","基本信息"],["columns","字段信息"],["relations","关系与血缘"],["sql","常用 SQL"],["changes","变更记录"],["schedule","调度与运行"]] as const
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
const missing=computed(()=>{
  const row=props.scoped
  if(!row)return []
  const absent=Object.entries({'业务定义':row.bizDefinition,'统计口径':row.statCaliber,'粒度':row.grain,
    '数据来源':row.dataSourceDesc,'调度说明':row.scheduleDesc}).filter(([,value])=>!value?.trim()).map(([label])=>label)
  const n=row.columns.filter(field=>!field.bizDefinition?.trim()&&!field.description?.trim()).length
  return n?[...absent,n+' 个字段缺少业务定义']:absent
})
const emit=defineEmits<{navigate:[page:'agent'|'work',context:NavigationRequest];expandLineage:[];back:[];run:[id:string,period:string];find:[term:string];state:[tab:string,fieldId?:string]}>()
const column=ref<ScopedColumn>(),columnOpen=ref(false),naming=ref(false)
const columnEdges=computed(()=>(props.scoped?.fieldLinks||[]).filter(e=>e.source.id===column.value?.assetId||e.target.id===column.value?.assetId))
const focusField=ref<string>()
const linkCounts=computed(()=>{
  const counts=new Map<string,number>()
  for(const link of props.scoped?.fieldLinks || []){
    for(const id of new Set([link.source.id,link.target.id]))counts.set(id,(counts.get(id)||0)+1)
  }
  return counts
})
function traceField(id:string){
  setFocus(id)
  tab.value='relations'
  void nextTick(()=>document.getElementById('asset-tab-relations')?.focus())
}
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
const route=useRoute(); const router=useRouter(); const data=ref<any|null>(null); const columns=ref<any[]>([]); const tags=ref<any[]>([]); const sqlRows=ref<any[]>([]); const changes=ref<any[]>([]); const tab=ref<string>(validTab(props.scoped?props.initialTab:route.query.tab)); const columnKeyword=ref('')
const wideFields=ref(false)
const columnsLoaded=ref(false)
const exportColumns=ref<any[]>([])
const exportError=ref('')
const columnsComplete=computed(()=>columnsLoaded.value && !exportError.value && exportColumns.value.length>0)
const previewOpen=ref(false)
const previewLoading=ref(false)
const previewError=ref('')
const previewKind=ref<'STANDARD'|'CODE_TABLE'>('CODE_TABLE')
const previewCode=ref('')
const previewData=ref<Record<string,any>|null>(null)
const previewDrawerWidth='min(440px, 94vw)'
const previewValues=computed<Array<{value:string;name?:string}>>(()=>Array.isArray(previewData.value?.values)?previewData.value.values:[])
const valueFilter=ref(''),valueLimit=ref(40),exporting=ref(false)
const matchingValues=computed(()=>{
  const term=valueFilter.value.trim().toLowerCase()
  return term ? previewValues.value.filter(v=>(v.value+' '+(v.name||'')).toLowerCase().includes(term)) : previewValues.value
})
let previewEpoch=0
async function exportValues(){
  if(exporting.value || props.readOnly || !props.scoped || !matchingValues.value.length)return
  const epoch=previewEpoch,rows=matchingValues.value
  exporting.value=true
  try{
    if(!await props.validate?.() || props.readOnly || !previewOpen.value || epoch!==previewEpoch || matchingValues.value!==rows)return
    const csv=makeCsv([['码表编号','码值','名称'],...rows.map(row=>[previewCode.value,row.value,row.name])])
    const link=document.createElement('a')
    link.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
    link.download='datacontrol_codes.csv'
    try {link.click()} finally {setTimeout(()=>URL.revokeObjectURL(link.href),0)}
  }finally{exporting.value=false}
}
async function openPreview(kind:'STANDARD'|'CODE_TABLE',code:string){
  valueFilter.value=''
  valueLimit.value=40
  previewKind.value=kind
  previewCode.value=code
  previewOpen.value=true
  previewLoading.value=true
  previewError.value=''
  previewData.value=null
  const epoch=++previewEpoch
  try {
    if(props.scoped){
      const matches=props.scoped.columns.filter(c=>(kind==='CODE_TABLE'?c.codeTableNo:c.standardNo)===code)
      if(!matches.length)throw Error('未绑定')
      const codes=new Set(matches.map(c=>c.codeTableNo).filter(Boolean))
      previewData.value={name:code,assetId:code,status:'本表已绑定',columns:matches,
        codeTableNo:codes.size===1?[...codes][0]:undefined,
        values:matches.find(c=>c.codeValues?.length)?.codeValues||[]}
      return
    }
    const result=kind==='CODE_TABLE'
      ? await api.get<Record<string,any>>(`/code-tables/${encodeURIComponent(code)}`)
      : (await assetApi.reference('/data-standards',code) as any[]).find(row=>row.standardNo===code)
    if(epoch!==previewEpoch)return
    if(!result) throw new Error('未找到相应数据标准')
    previewData.value=result
  }catch{
    if(epoch===previewEpoch)previewError.value='无法加载关联资产。可以打开完整详情页重试。'
  }finally{
    if(epoch===previewEpoch)previewLoading.value=false
  }
}
// These filters apply to the authorized field list only. They never change
// the column inventory used for export, validation or lineage.
const usage=ref('')
const groups=computed(()=>fieldGroups(columns.value))
const kindLabel=(c:ScopedColumn)=>kindLabels[c.fieldKind||'unknown']
const usageHint=computed(()=>{
  const state=props.scoped?.queryProfile?.state
  if(state==='stale'||state==='withdrawn')return '字段定义已变更或撤回，请重新核准。'
  if(state==='missing')return '未核准业务用途和分区规则，请由维护人员在粒度定义中登记并送审。'
  if(usage.value && usage.value!=='period')return kindHints[usage.value as keyof typeof kindHints]
  return (state==='demo'?'合成字典 · ':state==='approved'?'已核准 v'+props.scoped?.queryProfile?.version+' · ':'')+
    '统计日期表示数据归属的业务日期，分区限定读取范围。两者可以是同一列。'
})
const columnType=ref(''),primaryOnly=ref(false)
const columnTypes=computed(()=>[...new Set(columns.value.map(c=>c.dataType as string).filter(Boolean))].sort())
const primaryCount=computed(()=>columns.value.filter(c=>c.isPrimaryKey).length)
const hasFieldFilter=computed(()=>!!(columnKeyword.value.trim() || usage.value || columnType.value || primaryOnly.value))
function clearFieldFilters(){
  columnKeyword.value=columnType.value=usage.value=''
  primaryOnly.value=false
}
const filteredColumns=computed(()=>{
  const keyword=columnKeyword.value.trim().toLowerCase()
  return columns.value.filter(c=>{
    if(usage.value==='period' ? !(c.isBusinessDate||c.partitionOrder) : usage.value && (c.fieldKind||'unknown')!==usage.value)return false
    if(columnType.value && c.dataType!==columnType.value)return false
    if(primaryOnly.value && !c.isPrimaryKey)return false
    return !keyword || [c.columnName,c.cnName,c.bizDefinition,c.dataType,c.standardNo,c.codeTableNo,c.unit,c.businessRole,kindLabel(c)]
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
    data.value={...row,bizDefinition:row.bizDefinition||row.description}
    columns.value=exportColumns.value=row.columns
    columnsLoaded.value=true
    tags.value=row.tags||[]
    changes.value=row.changes||[]
    if(tab.value==='relations')setFocus(props.initialField)
    else if(props.initialField){tab.value='columns';openField(props.initialField)}
    return
  }
  const id=String(value)
  data.value=null;columns.value=[];columnsLoaded.value=false;exportColumns.value=[];exportError.value='';tags.value=[];sqlRows.value=[];changes.value=[];columnKeyword.value=''
  previewOpen.value=false;previewEpoch++
  const result=await assetApi.table(id)
  if(String(route.params.id)!==id)return
  data.value=result
  await Promise.allSettled([
    assetApi.completeColumns(id).then(result=>{if(String(route.params.id)===id && result.complete && result.total===result.items.length){
      columns.value=result.items;exportColumns.value=result.items;columnsLoaded.value=true
    }}).catch(()=>{if(String(route.params.id)===id)exportError.value='完整字段信息不可用，请检查接口后重试。'}),
    assetApi.tags(id).then((v:any)=>{if(String(route.params.id)===id)tags.value=v}),
    assetApi.commonSql(id).then((v:any)=>{if(String(route.params.id)===id)sqlRows.value=v}),
    assetApi.changes(id).then((v:any)=>{if(String(route.params.id)===id)changes.value=v}),
    activityApi.recordView(id),
  ])
},{immediate:true})
watch(()=>route.query.tab,(value)=>{if(!props.scoped)tab.value=validTab(value)})
</script>

<style scoped>
.field-uses,.usage-labels{display:flex;gap:5px;align-items:center;flex-wrap:wrap}
.field-uses{margin-top:14px}.usage-tip{font-size:12px;line-height:1.6;color:var(--dc-text-2);margin:8px 0}
.field-uses button{background:transparent;border:1px solid var(--dc-border);border-radius:6px;padding:6px 10px;color:var(--dc-text-2);font:inherit;font-size:13px;cursor:pointer}
.field-uses button[aria-pressed=true],.field-uses button:hover{background:var(--dc-primary-soft);border-color:#a5c4fc;color:var(--dc-primary-strong)}
.usage-labels{margin-top:4px}.usage-labels small{font-size:11px;line-height:1.5;padding:1px 5px;color:#49617a;background:#f0f4f8;border-radius:4px;white-space:nowrap}
.usage-labels small[data-kind=dimension]{color:#2256b3;background:#e8f2ff}
.usage-labels small[data-kind=measure]{color:#086555;background:#e3f7f1}

.detail-head{padding:26px 28px;display:flex;justify-content:space-between;gap:24px;align-items:center}.head-main{min-width:0}.head-tags{display:flex;gap:8px;align-items:center}.status{font-size:12px;color:var(--dc-success)}.detail-head h1{font-size:29px;margin:10px 0 6px}.detail-head code{font-size:12px}.detail-head p{font-size:12px;color:var(--dc-text-3);margin:7px 0 0}.head-actions{display:flex;gap:8px;flex-wrap:wrap}.head-actions :deep(.el-button>span){display:flex;align-items:center;gap:6px}.meta-strip{margin-top:14px;padding:0;display:grid;grid-template-columns:repeat(5,minmax(0,1fr))}.meta-strip>div{padding:17px 20px;border-right:1px solid var(--dc-border)}.meta-strip>div:last-child{border:0}.meta-strip span,.kv-grid span,.schedule-grid span{display:block;color:var(--dc-text-3);font-size:12px;margin-bottom:5px}.meta-strip b{font-size:12px}.detail-layout{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:16px;margin-top:16px;align-items:start}.detail-main{padding:6px 22px 22px;min-width:0}.detail-main :deep(.el-tabs__header){margin-bottom:20px}.section-block h2{font-size:19px;margin:6px 0 10px}.section-block>p{font-size:13px;line-height:1.75;color:var(--dc-text-2)}.caliber{margin-top:18px;padding:16px 18px;border-radius:12px;background:linear-gradient(135deg,#eef9fd,#f8fcfe);border:1px solid #d8ebf4}.caliber b{font-size:12px;color:#347d9d}.caliber p{font-size:12px;line-height:1.7;margin:7px 0 0}.kv-grid,.schedule-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:16px}.kv-grid>div,.schedule-grid>div{padding:15px;border:1px solid var(--dc-border);border-radius:11px}.kv-grid b,.schedule-grid b,.schedule-grid code{font-size:12px;line-height:1.55}.detail-side{display:grid;gap:14px}.side-card{padding:18px}.side-card h3{font-size:15px;margin:6px 0 14px}.side-card dl{margin:0;display:grid;gap:12px}.side-card dl div{display:grid;gap:4px}.side-card dt{font-size:12px;color:var(--dc-text-3)}.side-card dd{margin:0;font-size:12px;overflow-wrap:anywhere}.tag-wrap{display:flex;gap:7px;flex-wrap:wrap}.table-actions{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}.table-actions :deep(.el-input){width:240px}.field-link{color:var(--dc-primary-strong)}.sql-list{display:grid;gap:14px}.sql-list article{border:1px solid var(--dc-border);border-radius:12px;overflow:hidden}.sql-list article>div{padding:16px}.sql-list h3{font-size:14px;margin:8px 0 4px}.sql-list p{font-size:12px;color:var(--dc-text-2);margin:0}.sql-list pre{margin:0;padding:16px;overflow:auto;background:#122738;color:#d9eef9;font-size:12px;line-height:1.6}.timeline{display:grid;gap:0}.timeline article{display:grid;grid-template-columns:120px minmax(0,1fr);gap:18px;padding:14px 0;border-bottom:1px solid #edf2f5}.timeline article>span{font-size:12px;color:var(--dc-text-3)}.timeline b{font-size:12px}.timeline p{font-size:12px;color:var(--dc-text-2);margin:5px 0}.timeline small{color:#8ca0ad}.lineage-entry p{font-size:12px;line-height:1.6;color:var(--dc-text-2);margin:0 0 10px}.lineage-entry button{width:100%;border:1px solid #c8e0e9;background:#eef8fb;color:#176f92;border-radius:8px;padding:8px 10px;display:flex;align-items:center;justify-content:center;gap:6px;font-size:12px;cursor:pointer}@media(max-width:1100px){.meta-strip{grid-template-columns:repeat(3,1fr)}.meta-strip>div:nth-child(3){border-right:0}.detail-layout{grid-template-columns:1fr}.detail-side{grid-template-columns:1fr 1fr 1fr}}@media(max-width:760px){.detail-head{align-items:flex-start;flex-direction:column}.meta-strip{grid-template-columns:1fr 1fr}.meta-strip>div{border-right:1px solid var(--dc-border)!important;border-bottom:1px solid var(--dc-border)}.meta-strip>div:nth-child(2n){border-right:0!important}.kv-grid,.schedule-grid,.detail-side{grid-template-columns:1fr}.table-actions{align-items:flex-start;flex-direction:column;gap:9px}.table-actions :deep(.el-input){width:100%}}@media(max-width:520px){.detail-main{padding:4px 14px 16px}.head-actions{width:100%}.head-actions :deep(.el-button){flex:1}.meta-strip{grid-template-columns:1fr}.meta-strip>div{border-right:0!important}}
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
 .dataset-tabs button{background:none;border:0;font:inherit;font-size:14px;font-weight:550;padding:12px 0 10px;cursor:pointer;color:var(--dc-text);white-space:nowrap;border-bottom:2px solid transparent;margin-bottom:-2px}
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
</style>
<style scoped>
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
.authorized #asset-panel-columns .dc-table td:last-child{width:9%}
.authorized #asset-panel-columns .dc-table td:nth-child(6){width:18%}
.authorized .pk{color:#a75e05;flex:none}
.mapping-link{display:inline-flex;gap:5px;align-items:center;font-size:13px;white-space:nowrap;color:var(--dc-primary-strong);border:0;background:none;padding:5px;cursor:pointer}
.mapping-link:hover{background:var(--dc-primary-soft);border-radius:6px}
.authorized .detail-head{background:#fff;box-shadow:var(--dc-shadow-sm);border-radius:12px 12px 0 0;border-bottom:0;padding-block:13px}
.authorized .meta-strip{margin-top:0;border-radius:0 0 12px 12px;box-shadow:var(--dc-shadow-sm);padding:6px}
.authorized .meta-strip>div{display:flex;align-items:baseline;gap:7px;flex-wrap:wrap;padding:4px 10px}
.authorized .meta-strip b,.authorized .meta-strip span{font-size:13px;margin:0}
.authorized .meta-strip{grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr))}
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
.field-count{margin-left:5px;font-size:12px;padding:2px 6px;background:#f1f5fb;border-radius:5px}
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
</style>
