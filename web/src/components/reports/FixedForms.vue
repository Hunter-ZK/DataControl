<template>
  <div class="fixed-forms" ref="root">
    <div class="sheet-toolbar">
      <div class="switch" role="group" aria-label="单元格内容">
        <button type="button" :aria-pressed="!mapping" @click="mapping=false"><Grid2X2 :size="15"/>固定表样</button>
        <button type="button" :aria-pressed="mapping" @click="mapping=true"><GitFork :size="15"/>字段映射</button>
      </div>
      <div class="find" role="search" aria-label="表样内定位">
        <Search :size="15" aria-hidden="true"/>
        <input v-model="term" type="search" aria-label="在当前表样中查找" maxlength="128"
          :placeholder="mapping ? '查找表项、位置或字段' : '查找表项、位置或编码'"
          @keydown.enter.prevent="step($event.shiftKey ? -1 : 1)" @keydown.esc="term=''"/>
        <template v-if="term.trim()">
          <span role="status">{{matches.length ? matchIndex+1 : 0}} / {{matches.length}}</span>
          <button :disabled="matches.length<2" aria-label="上个匹配表项" @click="step(-1)"><ChevronUp :size="16"/></button>
          <button :disabled="matches.length<2" aria-label="下个匹配表项" @click="step(1)"><ChevronDown :size="16"/></button>
        </template>
      </div>
      <span>{{ mapping ? '显示登记的来源字段' : '显示表项名称，不展示金额' }}</span>
    </div>
    <div class="scope" :class="{partial}">
      <p>
        <strong>本页第 {{ offset+1 }}–{{ offset+items.length }} 项 · 共 {{ total }} 项</strong>
        <span>{{ whole ? '按统计日读取该版本的全部授权表项，逐页展示。' : '仅按本页匹配的已授权表项排布，省略未命中的行列。' }}空格不代表零值。</span>
        <b v-if="partial && !whole">同一报表可能跨页，可打开整张表样。</b>
      </p>
      <label v-if="groups.length>1">
        <select aria-label="本页报表" v-model="chosen">
          <option value="">本页全部表样（{{ groups.length }}）</option>
          <option v-for="sheet in groups" :key="sheet.key" :value="sheet.key">
            {{ sheet.reportCode }} · {{ sheet.reportName }} · {{ sheet.formVersion }}{{ sheet.owner ? ' · '+sheet.owner : '' }}
          </option>
        </select>
      </label>
    </div>
    <p v-if="selected && !groups.some(group=>group.selectedColumn)" role="status" class="scope partial">所选版本不在本页表样内，请按右侧表项的报表和位置核对。</p>
    <button v-else-if="selected && chosen && !visible.some(group=>group.selectedColumn)" class="scope" type="button"
      @click="chosen=groups.find(group=>group.selectedColumn)?.key||''">返回选中表项所在的表样</button>
    <p v-if="term.trim() && !matches.length" class="no-match">本页当前表样中没有匹配项，可在上方查询其他表项。</p>
    <div class="sheets">
      <section v-for="sheet in visible" :key="sheet.key" class="sheet">
        <header>
          <h3><span>{{ sheet.reportCode }}</span>{{ sheet.reportName }}</h3>
          <small>{{ sheet.topic }} · 表样 {{ sheet.formVersion }} · 本页 {{ sheet.count }} 项</small>
          <small v-if="sheet.owner">部门 {{ sheet.owner }}</small>
          <el-button v-if="!whole && sheet.identity.departmentId" link type="primary"
            @click="emit('expand',sheet.identity)">查看整张表样</el-button>
        </header>
        <div class="surface">
          <table :aria-label="sheet.reportCode+' '+sheet.reportName+' 表样 '+sheet.formVersion">
            <thead>
              <tr>
                <th scope="col">{{ sheet.addressed ? '行 / 列' : '登记位置' }}</th>
                <th scope="col" v-for="column in sheet.columns" :key="column" :class="{axis:sheet.selectedColumn===column}">{{ column }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in sheet.rows" :key="row.label">
                <th scope="row" :class="{axis:sheet.selectedLabel===row.label}">{{ row.label }}</th>
                <td v-for="column in sheet.columns" :key="column" :class="{empty:!row.cells.has(column)}">
                  <p v-if="(row.cells.get(column)?.length || 0)>1" class="duplicate">同一位置有多个表项，请核对。</p>
                  <button v-for="item in row.cells.get(column)" :key="item.versionId" type="button"
                    class="inspect" :class="{'in-page-match':matches[matchIndex]===item.versionId,disputed:item.underReview}" :aria-label="'查看 '+item.reportCode+' · '+item.itemCode"
                    :aria-describedby="'source-'+item.versionId"
                    :aria-pressed="selected===item.versionId" @click="emit('inspect',item,$event)">
                    <span class="identity">
                      <b v-if="sheet.addressed">{{ item.position }}</b>
                      <strong>{{ item.name }}</strong>
                      <span v-if="item.underReview" class="dispute"><TriangleAlert :size="14"/>争议核定中</span>
                      <Link2 v-else-if="item.columnName" :size="15" aria-label="已登记来源"/>
                    </span>
                    <span class="info">
                      <span>{{ item.itemCode }} · v{{ item.version }}</span>
                      <span v-if="item.matchReason && !mapping" class="match">匹配依据　{{ item.matchReason }}</span>
                    </span>
                    <span :id="'source-'+item.versionId" :class="mapping ? 'source' : 'source-hint'">来源 <code>{{ item.tableName }}.{{ item.columnName }}</code></span>
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
    <div class="legend">
      <span><Link2 :size="15"/>已登记来源</span>
      <span><TriangleAlert :size="14"/>争议核定中</span>
      <span>只显示已授权的表项</span>
    </div>
  </div>
</template>
<script setup lang="ts">
import {computed, nextTick, ref, watch} from 'vue'
import {ChevronDown, ChevronUp, GitFork, Grid2X2, Link2, Search, TriangleAlert} from 'lucide-vue-next'
import type {Report, FormIdentity} from '@/api/scopedReports'

const props = defineProps<{ items: Report[]; offset:number; total:number; selected?:string; initialItem?:string; whole?:boolean }>()
const emit = defineEmits<{ inspect:[row:Report,event:MouseEvent]; expand:[key:FormIdentity] }>()
const partial = computed(()=>props.offset>0 || props.items.length<props.total)
// A metric or a source backlink can open a sheet far below the first screen.
const initialRow = props.items.find(item => props.selected ? item.versionId===props.selected : item.itemId===props.initialItem)
const sheetKey = (row:Report) => JSON.stringify([row.departmentId,row.reportCode,row.formVersion])
const chosen = ref(initialRow ? sheetKey(initialRow) : '')
const mapping = ref(false)
const sortLabels = new Intl.Collator('zh-CN',{numeric:true})

// Build only occupied row/column axes. Don't invent missing cells, double-count
// an address or try to parse ranges, annotations and other free-form labels as A1.
function sheetFor(key:string, items:Report[], owner:string){
  const first=items[0]
  const positions=items.map(item=>/^([a-z]{1,3})0*([1-9]\d{0,6})$/i.exec((item.position||'').trim()))
  const area=new Set(positions.map(p=>p?.[1].toUpperCase())).size * new Set(positions.map(p=>p?.[2])).size
  const addressed=positions.every(Boolean) && area<=320
  const columns=new Set<string>()
  const rows=new Map<string,Map<string,Report[]>>()
  let selectedLabel: string | undefined, selectedColumn: string | undefined
  items.forEach((item,index)=>{
    const position=positions[index]
    const column=addressed && position ? position[1].toUpperCase() : '表项与来源'
    const label=addressed && position ? position[2] : item.position || '未登记'
    if (props.selected===item.versionId) {
      selectedLabel=label
      selectedColumn=column
    }
    columns.add(column)
    const cells=rows.get(label) || new Map<string,Report[]>()
    const entries=cells.get(column) || []
    entries.push(item)
    cells.set(column,entries)
    rows.set(label,cells)
  })
  return {
    key, owner, addressed, selectedColumn, selectedLabel, count:items.length, topic:first.topic, reportName:first.reportName,
    identity:{departmentId:first.departmentId,reportCode:first.reportCode,formVersion:first.formVersion},
    reportCode:first.reportCode, formVersion:first.formVersion,
    columns:Array.from(columns).sort((a,b)=>a.length-b.length || a.localeCompare(b)),
    rows:Array.from(rows,([label,cells])=>({label,cells})).sort((a,b)=>sortLabels.compare(a.label,b.label)),
  }
}

const groups=computed(()=>{
  const forms=new Map<string,Report[]>()
  for(const item of props.items){
    const key=sheetKey(item)
    const items=forms.get(key)||[]
    items.push(item)
    forms.set(key,items)
  }
  const multipleOwners=new Set(props.items.map(item=>item.departmentId)).size>1
  return Array.from(forms,([key,items])=>sheetFor(key,items,multipleOwners ? items[0].departmentId : ''))
})
const visible=computed(()=>groups.value.filter(sheet=>!chosen.value || sheet.key===chosen.value))

// Walk visible cells in sheet order. Finding a label must never inspect,
// select or request any other item (including when access is rechecked).
const root=ref<HTMLElement>()
const term=ref(''),matchIndex=ref(0)
const matches=computed(()=>{
  const query=term.value.trim().toLowerCase()
  const ids:string[]=[]
  if(!query)return ids
  for(const sheet of visible.value){
    for(const row of sheet.rows){
      for(const column of sheet.columns){
        for(const item of row.cells.get(column) || []){
          const values=[item.name,item.itemCode,item.position]
          if(mapping.value)values.push(item.tableName+'.'+item.columnName)
          if(values.some(value=>value?.toLowerCase().includes(query)))ids.push(item.versionId)
        }
      }
    }
  }
  return ids
})
function revealMatch(){
  void nextTick(()=>root.value?.querySelector('.in-page-match')?.scrollIntoView({block:'nearest',inline:'nearest'}))
}
watch([term,chosen,mapping],()=>{
  matchIndex.value=0
  if(matches.value.length)revealMatch()
})
function step(delta:number){
  const n=matches.value.length
  if(!n)return
  matchIndex.value=(matchIndex.value+delta+n)%n
  revealMatch()
}
</script>
<style scoped>
.sheet-toolbar,.switch,.switch button,.legend,.legend span,.dispute,.info{display:flex;align-items:center;gap:7px}
.sheet-toolbar,.legend,.info{flex-wrap:wrap;gap:8px 16px;font-size:13px;color:var(--dc-text-2)}
.sheet-toolbar{justify-content:space-between;margin:14px 0 10px}
.switch{padding:3px;border-radius:8px;background:#f1f5fb;gap:3px}
.switch button{border:0;padding:7px 11px;border-radius:6px;background:none;color:var(--dc-text-2);cursor:pointer}
.switch button[aria-pressed=true]{background:#fff;box-shadow:0 1px 4px #223d7215;color:var(--dc-primary-strong);font-weight:650}
.legend{margin-top:14px}
.legend span:first-child svg,.identity svg{color:var(--dc-primary-strong)}
.legend span:nth-child(2) svg,.identity .dispute svg{color:#a85200}
.legend span:last-child{margin-left:auto}
.scope,.sheet header,.identity{display:flex;align-items:center;flex-wrap:wrap;gap:6px 14px}
.scope{justify-content:space-between;gap:10px;margin:0 0 12px;background:var(--dc-surface-soft);border-radius:8px;padding:10px 12px;font-size:13px;color:var(--dc-text-2)}
.scope p{display:grid;gap:2px;flex:1 1 310px;margin:0;line-height:1.55}
.scope.partial,.duplicate,.dispute{background:#fff7df;color:#865410}
.scope label{min-width:0;max-width:100%}
.scope select{max-width:100%;width:242px;height:34px;border:1px solid var(--dc-border-strong);border-radius:6px;background:white;color:var(--dc-text);padding:0 8px}
.sheets{min-width:0}
.sheet{border-radius:9px;border:1px solid var(--dc-border);overflow:hidden}
.sheet+.sheet{margin-top:14px}
.sheet header{background:#f4f8ff;padding:12px 14px}
h3{font-size:16px;color:var(--dc-text);margin:0}
h3 span{color:var(--dc-primary-strong);margin-right:10px;font-variant-numeric:tabular-nums}
small{font-size:13px;color:var(--dc-text-2)}
.surface{overflow:auto;max-height:60dvh;scrollbar-width:thin;scroll-padding:36px 0 0 72px}
table{width:100%;border-spacing:0;font-size:13px}
th,td{border:solid var(--dc-border);border-width:1px 1px 0 0}
th{color:#486081;background:#f8fafd;font-weight:600;padding:6px 8px}
th:first-child{position:sticky;left:0;width:66px;min-width:58px;z-index:1}
thead th{position:sticky;top:0;z-index:2;height:36px}
thead th:first-child{z-index:3}
th.axis{background:#dfedff;color:#174fc7}
th:last-child,td:last-child{border-right:0}
td{min-width:158px;padding:0;vertical-align:top}
td.empty{background:#fafbfd}
.inspect{display:grid;width:100%;gap:5px;padding:10px 12px;position:relative;border:0;background:#fff;cursor:pointer;text-align:left;overflow-wrap:anywhere;color:var(--dc-text-2);font-size:13px}
.inspect:hover,.inspect[aria-pressed=true]{background:#eef5ff}
.inspect[aria-pressed=true]{box-shadow:inset 0 0 0 2px var(--dc-primary)}
.inspect:focus-visible{outline-offset:-2px}
.duplicate{padding:7px 14px;margin:0}
.identity{gap:5px 10px}
.identity b{color:var(--dc-primary-strong);font:600 13px var(--dc-mono)}
.identity strong{font-size:14px;color:var(--dc-text)}
.inspect[aria-pressed=true] .identity strong{color:var(--dc-primary-strong)}
.source-hint{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.identity .dispute{border-radius:5px;padding:2px 6px}
.match{color:var(--dc-primary-strong)}
.source code{color:#3d5676;font-size:12px}
.info,.source{font-size:12px}
.source{border-top:1px solid var(--dc-border);padding-top:6px;line-height:1.6}
@media(max-width:680px){
  .legend span:last-child{margin-left:0}
  .scope select{width:100%}
}

.find{display:flex;align-items:center;gap:5px;border:1px solid var(--dc-border-strong);border-radius:8px;background:white;padding:4px 7px 4px 10px;min-width:0;max-width:100%;margin-left:auto}
.find:focus-within{border-color:var(--dc-primary);box-shadow:0 0 0 3px #215cdf12}
.find input{width:156px;min-width:0;font:inherit;color:var(--dc-text);border:0;outline:0;height:26px}
.find span{font-variant-numeric:tabular-nums;white-space:nowrap}
.find button{display:grid;place-items:center;cursor:pointer;border:0;border-radius:5px;width:24px;height:26px;padding:0;color:var(--dc-primary-strong);background:#edf4ff;flex:none}
.find button:disabled{background:#f5f7fa;color:#8294ad;cursor:default}
.no-match{font-size:13px;color:#8b500b;background:#fff8e9;border-radius:7px;padding:9px 12px}
.scope{background:#f6f9fd}
.scope.partial{background:#fffbef}
.sheet header{background:#fff;border-bottom:1px solid var(--dc-border)}
.sheet header h3{display:flex;align-items:center;gap:9px}
.sheet header h3 span{display:inline-block;padding:4px 8px;border-radius:6px;background:var(--dc-primary-soft);margin:0;font-size:13px}
.sheet header .el-button{margin-left:auto}
.surface th{background:#f2f6fc}
.surface th.axis{background:#e1ecff;color:var(--dc-primary-strong)}
.inspect{min-height:68px;align-content:center}
.inspect.disputed{background:#fff8e9}
.inspect.in-page-match{background:#fff5cf;box-shadow:inset 0 0 0 2px #d79919}
.inspect[aria-pressed=true]{background:#e9f3ff;box-shadow:inset 0 0 0 2px var(--dc-primary)}
.inspect.in-page-match[aria-pressed=true] strong{background:#ffedac}
@media(max-width:760px){.find{margin-left:0;width:100%}.find input{flex:1}.sheet header .el-button{margin-left:0}}
</style>
