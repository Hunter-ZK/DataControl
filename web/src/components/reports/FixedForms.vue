<template>
  <div class="fixed-forms">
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
                <th scope="col" v-for="column in sheet.columns" :key="column">{{ column }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in sheet.rows" :key="row.label">
                <th scope="row">{{ row.label }}</th>
                <td v-for="column in sheet.columns" :key="column" :class="{empty:!row.cells.has(column)}">
                  <p v-if="(row.cells.get(column)?.length || 0)>1" class="duplicate">同一位置有多个表项，请核对。</p>
                  <button v-for="item in row.cells.get(column)" :key="item.versionId" type="button"
                    class="inspect" :aria-label="'查看 '+item.reportCode+' · '+item.itemCode"
                    :aria-pressed="selected===item.versionId" @click="emit('inspect',item,$event)">
                    <span class="identity">
                      <b v-if="sheet.addressed">{{ item.position }}</b>
                      <strong>{{ item.name }}</strong>
                      <span>{{ item.itemCode }} · v{{ item.version }}</span>
                      <span v-if="item.underReview" class="dispute">争议核定中</span>
                    </span>
                    <span class="metadata">{{ [item.grain,item.unit,item.geography].filter(Boolean).join(' · ') }}</span>
                    <span class="source">来源 <code>{{ item.tableName }}.{{ item.columnName }}</code></span>
                    <span v-if="item.matchReason" class="match">匹配依据　{{ item.matchReason }}</span>
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </div>
</template>
<script setup lang="ts">
import {computed, ref} from 'vue'
import type {Report, FormIdentity} from '@/api/scopedReports'

const props = defineProps<{ items: Report[]; offset:number; total:number; selected?:string; whole?:boolean }>()
const emit = defineEmits<{ inspect:[row:Report,event:MouseEvent]; expand:[key:FormIdentity] }>()
const partial = computed(()=>props.offset>0 || props.items.length<props.total)
const chosen = ref('')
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
  items.forEach((item,index)=>{
    const position=positions[index]
    const column=addressed && position ? position[1].toUpperCase() : '表项与来源'
    const label=addressed && position ? position[2] : item.position || '未登记'
    columns.add(column)
    const cells=rows.get(label) || new Map<string,Report[]>()
    const entries=cells.get(column) || []
    entries.push(item)
    cells.set(column,entries)
    rows.set(label,cells)
  })
  return {
    key, owner, addressed, count:items.length, topic:first.topic, reportName:first.reportName,
    identity:{departmentId:first.departmentId,reportCode:first.reportCode,formVersion:first.formVersion},
    reportCode:first.reportCode, formVersion:first.formVersion,
    columns:Array.from(columns).sort((a,b)=>a.length-b.length || a.localeCompare(b)),
    rows:Array.from(rows,([label,cells])=>({label,cells})).sort((a,b)=>sortLabels.compare(a.label,b.label)),
  }
}

const groups=computed(()=>{
  const forms=new Map<string,Report[]>()
  for(const item of props.items){
    const key=JSON.stringify([item.departmentId,item.reportCode,item.formVersion])
    const items=forms.get(key)||[]
    items.push(item)
    forms.set(key,items)
  }
  const multipleOwners=new Set(props.items.map(item=>item.departmentId)).size>1
  return Array.from(forms,([key,items])=>sheetFor(key,items,multipleOwners ? items[0].departmentId : ''))
})
const visible=computed(()=>groups.value.filter(sheet=>!chosen.value || sheet.key===chosen.value))
</script>
<style scoped>
.scope,.sheet header,.identity{display:flex;align-items:center;flex-wrap:wrap;gap:6px 14px}
.scope{justify-content:space-between;gap:10px;margin:14px 0;background:var(--dc-surface-soft);border-radius:8px;padding:10px 12px;font-size:13px;color:var(--dc-text-2)}
.scope p{display:grid;gap:2px;flex:1 1 310px;margin:0;line-height:1.55}
.scope.partial,.duplicate,.dispute{background:#fff7df;color:#865410}
.scope label{min-width:0;max-width:100%}
.scope select{max-width:100%;width:242px;height:34px;border:1px solid var(--dc-border-strong);border-radius:6px;background:white;color:var(--dc-text);padding:0 8px}
.sheets{max-height:65dvh;overflow:auto;scrollbar-width:thin}
.sheet{border-radius:9px;border:1px solid var(--dc-border);overflow:hidden}
.sheet+.sheet{margin-top:14px}
.sheet header{background:#f4f8ff;padding:12px 14px}
h3{font-size:16px;color:var(--dc-text);margin:0}
h3 span{color:var(--dc-primary-strong);margin-right:10px;font-variant-numeric:tabular-nums}
small{font-size:13px;color:var(--dc-text-2)}
.surface{overflow:auto;scrollbar-width:thin}
table{width:100%;border-spacing:0;font-size:13px}
th,td{border:solid var(--dc-border);border-width:1px 1px 0 0}
th{color:#486081;background:#f8fafd;font-weight:600;padding:6px 8px}
th:first-child{position:sticky;left:0;width:70px;min-width:64px}
th:last-child,td:last-child{border-right:0}
td{min-width:202px;padding:0;vertical-align:top}
td.empty{background:#fafbfd}
.inspect{display:grid;width:100%;gap:5px;padding:11px 14px;border:0;background:#fff;cursor:pointer;text-align:left;overflow-wrap:anywhere;color:var(--dc-text-2);font-size:13px}
.inspect:hover,.inspect[aria-pressed=true]{background:#eef5ff}
.inspect[aria-pressed=true]{box-shadow:inset 3px 0 var(--dc-primary)}
.inspect:focus-visible{outline-offset:-2px}
.duplicate{padding:7px 14px;margin:0}
.identity{gap:5px 10px}
.identity b,.identity strong{color:var(--dc-primary-strong);font-size:14px}
.identity strong{font-size:15px}
.identity .dispute{border-radius:5px;padding:2px 6px}
.match{color:var(--dc-primary-strong)}
.source code{color:#3d5676;font-size:12px}
@media(min-width:1200px){
  .inspect{grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:6px 10px;align-items:center}
  .identity,.match{grid-column:1/-1}
}
</style>
