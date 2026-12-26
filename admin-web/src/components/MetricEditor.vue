<template>
  <el-drawer :model-value="true" size="min(900px,98vw)" :title="edit?'编辑指标草稿':base?'编制指标新版本':'新增指标'"
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" @close="emit('cancel')">
    <nav aria-label="编制步骤">
      <button type="button" v-for="(label,index) in ['基本口径','计算关系','结果绑定']" :key="label"
        @click="jump(index)">{{index+1}}　{{label}}</button>
    </nav>
    <form id="metric-editor" @submit.prevent="save">
      <p class="tip">本表单登记指标定义、计算关系与 ADS 结果位置。请勿填写实际数值、样本行、SQL 或数据库凭据。</p>
      <fieldset :disabled="saving">
        <legend>指标身份与口径</legend>
        <div class="fields">
          <label>指标编码<input required v-model.trim="form.code" maxlength="64" :disabled="!!base" placeholder="例如 GREEN_BAL"/></label>
          <label>指标名称<input required v-model.trim="form.name" maxlength="160"/></label>
          <label>业务体系<input v-model.trim="form.systemCode" maxlength="64" list="known-systems"
            placeholder="选择已有体系或输入新名称"/>
            <datalist id="known-systems"><option v-for="name in systems" :key="name" :value="name"/></datalist>
          </label>
          <label>业务主题<input required v-model.trim="form.topic" maxlength="128"/></label>
          <label>指标类型<select v-model="form.kind">
            <option v-for="(title,key) in metricKinds" :key="key" :value="key">{{title}}</option>
          </select></label>
          <label>时间属性<select v-model="form.timeBehavior" @change="resetAdditive">
            <option v-for="(title,key) in behaviors" :key="key" :value="key">{{title}}</option>
          </select></label>
          <label>生效日期<input type="date" required v-model="form.validFrom"/></label>
          <label>计量单位<input required v-model.trim="form.unit" maxlength="64" placeholder="例如 万元"/></label>
          <label>地区归属<input required v-model.trim="form.geography" maxlength="160" placeholder="例如 客户所在地"/></label>
          <label class="wide">指标定义<textarea required v-model.trim="form.definition" maxlength="4000"/></label>
          <label>过滤条件<textarea v-model.trim="form.filters" maxlength="2000" placeholder="范围、剔除项及过滤条件"/></label>
          <label>汇总规则<textarea v-model.trim="form.aggregation" maxlength="512" placeholder="说明允许相加的范围、去重方式和跨期限制"/></label>
          <label>缺失值处理<input v-model.trim="form.nullPolicy" maxlength="512" placeholder="请区分缺报与零值"/></label>
          <label>依据文件<input v-model.trim="form.sourceTitle" maxlength="300"/></label>
          <label class="wide">制度条款<textarea v-model.trim="form.sourceClause" maxlength="4000"/></label>
        </div>
      </fieldset>
      <fieldset :disabled="saving">
        <legend>计算关系</legend>
        <div class="fields">
          <template v-if="form.kind!=='BASE'">
            <label>依赖指标编码<input v-model="dependencies" required maxlength="2079" placeholder="多个编码以逗号分隔"/></label>
            <label>从本页已发布指标添加<select @change="appendCode">
              <option value="">可选，也可直接填写本部门指标编码</option>
              <option v-for="item in options" :value="item.code" :key="item.code">{{item.name}} · {{item.code}}</option>
            </select></label>
            <small class="wide">{{form.kind==='DERIVED'?'派生指标至少需要一个依赖。':'复合指标至少需要两个不同的依赖。'}} 保存前请核对依赖编码和生效时间。</small>
          </template>
          <label class="wide">计算说明{{form.kind==='BASE'?'（可选）':''}}
            <textarea v-model.trim="form.formula" maxlength="2000" :required="form.kind!=='BASE'" placeholder="按指标编码描述关系、处理顺序和特殊情形"/>
          </label>
        </div>
      </fieldset>

      <fieldset :disabled="saving">
        <legend>固定报表结果 · {{cells.length}}</legend>
        <p v-if="!cells.length" class="tip">可先登记逻辑指标。绑定结果后，可按报表、表样版本和单元格定位已加工字段。</p>
        <template v-else>
          <div class="tools">
            <input v-model="query" aria-label="检索 ADS 表" maxlength="128" placeholder="表名或中文名称" @keydown.enter.prevent="search()">
            <el-button :loading="loading" :disabled="saving" @click="search()">检索 ADS 表</el-button>
            <el-button :disabled="saving||loading||!offset" @click="fetchAssets(offset-limit)">上页</el-button>
            <el-button :disabled="saving||loading||offset+limit>=total" @click="fetchAssets(offset+limit)">下页</el-button>
            <small>{{loading?'读取中':total?'已载入第 '+(offset+1)+'–'+(offset+assets.length)+' 张，共 '+total+' 张':'未找到本部门授权的 ADS 表'}}</small>
          </div>
          <p v-if="assetError" role="alert" class="error">{{assetError}}</p>
          <section v-for="(cell,i) in cells" :key="cell.key" :aria-label="'结果 '+(i+1)">
            <div class="tools">
              <b>结果 {{i+1}}</b>
              <span v-if="cell.formCode" class="position">{{cell.formCode}} · {{cell.position.toUpperCase() || '待定位'}}　{{form.name}}</span>
              <el-button type="danger" link :disabled="saving" @click="cells.splice(i,1)">移除结果</el-button>
            </div>
            <div class="fields">
              <label>ADS 结果表<select v-model="cell.datasetId" required @change="updateAsset(cell)">
                <option value="">请选择授权表</option>
                <option v-if="cell.datasetId && !assets.some(x=>x.datasetId===cell.datasetId)" :value="cell.datasetId">
                  {{cell.bizName}} · {{cell.tableName}}
                </option>
                <option v-for="table in assets" :key="table.datasetId" :value="table.datasetId">
                  {{table.bizName}} · {{table.tableName}}
                </option>
              </select></label>
              <label>结果字段<select v-model="cell.columnId" required :disabled="!cell.datasetId">
                <option value="">请选择度量字段</option>
                <option v-if="cell.columnId && !cell.columns.some(c=>c.columnId===cell.columnId)" :value="cell.columnId">
                  {{cell.columnName}}
                </option>
                <option v-for="column in cell.columns" :key="column.columnId" :value="column.columnId">
                  {{column.columnName}} · {{column.cnName}}
                </option>
              </select></label>
              <label>报表编号<input required v-model.trim="cell.formCode" maxlength="64" placeholder="G01"></label>
              <label>表样版本<input required v-model.trim="cell.formVersion" maxlength="64" placeholder="2026.1"></label>
              <label>表项编码<input required v-model.trim="cell.itemCode" maxlength="64" placeholder="GREEN"></label>
              <label>行列位置<input required v-model.trim="cell.position" maxlength="11" placeholder="C06"></label>
              <label>结果频度<select v-model="cell.frequency">
                <option v-for="(name,key) in frequencies" :key="key" :value="key">{{name}}</option>
              </select></label>
              <label>业务维度<input v-model="cell.grain" maxlength="2079" @input="limitAdditive(cell)" placeholder="机构、绿色分类（留空表示单值）"></label>
              <div class="wide">
                <span>可汇总维度</span>
                <small v-if="nonAdditive">比率与均值不可直接相加，已禁用可汇总维度。</small>
                <small v-else-if="!split(cell.grain).length">按实际粒度填写维度后，才能逐项授权汇总。</small>
                <div class="tools" v-else>
                  <label class="check" v-for="dimension in unique(split(cell.grain))" :key="dimension">
                    <input type="checkbox" v-model="cell.additiveDimensions" :value="dimension">{{dimension}}
                  </label>
                </div>
                <small>仅勾选分组互斥且允许沿此维度合计的项。未勾选时不能直接跨该维度求和。</small>
              </div>
              <label class="wide">结果定位条件<textarea v-model.trim="cell.conditions" maxlength="2000"
                placeholder="用中文说明统计日期、报表行筛选条件、批次选择及小计剔除规则"/></label>
            </div>
          </section>
        </template>
        <el-button type="primary" plain :disabled="saving||cells.length>=64" @click="addResult">添加结果绑定</el-button>
      </fieldset>
    </form>
    <template #footer>
      <p class="tip">缺少过滤条件、聚合规则、缺失值处理、制度或定位说明时，复用判断需要人工核对。</p>
      <p role="alert" v-if="error" class="error">{{error}}</p>
      <el-button @click="emit('cancel')" :disabled="saving">取消</el-button>
      <el-button type="primary" form="metric-editor" native-type="submit" :loading="saving">保存指标草稿</el-button>
    </template>
  </el-drawer>
</template>
<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, reactive, ref} from 'vue'
import {today, isUnavailable} from '@/api/scopedReports'
import {behaviors, metricKinds, frequencies, type MetricResult} from '@/api/metricLibrary'
import {limit, governance, errorText, type Version, type Spec, type Asset, type Result} from '../metricGovernance'

const props = defineProps<{department: string; systems:string[]; edit: boolean; base?: Version; candidates: Version[]}>()
const emit = defineEmits<{cancel: []; saved:[row:Version]; unavailable:[]}>()
const base=props.base
const form=reactive<Omit<Spec,'dependencies'|'results'>>({
  systemCode:base?.systemCode||'', code:base?.code||'', name:base?.name||'', topic:base?.topic||'', kind:base?.kind||'BASE',
  definition:base?.definition||'', unit:base?.unit||'', geography:base?.geography||'',
  timeBehavior:base?.timeBehavior||'SNAPSHOT', formula:base?.formula||'',
  filters:base?.filters||'', aggregation:base?.aggregation||'', nullPolicy:base?.nullPolicy||'',
  sourceTitle:base?.sourceTitle||'', sourceClause:base?.sourceClause||'',
  validFrom:props.edit && base ? base.validFrom : today(),
})
const saving=ref(false), error=ref(''), dependencies=ref(base?.dependencies.join('、')||'')
const split=(value:string)=>value.split(/[,，、×]/).map(v=>v.trim()).filter(Boolean)
const unique=(values:string[])=>Array.from(new Set(values))
const options=computed(()=>props.candidates.filter((v,i,a)=>v.code!==form.code && a.findIndex(x=>x.code===v.code)===i))
function appendCode(event:Event){
  const target=event.target as HTMLSelectElement
  if(target.value)dependencies.value=unique([...split(dependencies.value),target.value]).join('、')
  target.value=''
}

const assets=ref<Asset[]>([]), query=ref(''), total=ref(0), offset=ref(0)
const loading=ref(false), assetError=ref('')
let sequence=0, active=true, applied='', request:AbortController|undefined
interface Cell extends MetricResult { key: number; grain: string; columns: Asset['columns'] }
function entry(value?:MetricResult): Cell {
  return {
    key:++sequence, datasetId:value?.datasetId||'', columnId:value?.columnId||'',
    tableName:value?.tableName||'', columnName:value?.columnName||'', bizName:value?.bizName||'',
    formCode:value?.formCode||'', itemCode:value?.itemCode||'', formVersion:value?.formVersion||'',
    position:value?.position||'', frequency:value?.frequency||'MONTH', dimensions:[],
    additiveDimensions:[...(value?.additiveDimensions||[])], grain:value?.dimensions.join('、')||'',
    conditions:value?.conditions||'', columns:[],
  }
}
const cells=ref<Cell[]>((base?.results||[]).map(entry))
const nonAdditive=computed(()=>['AVERAGE','RATIO'].includes(form.timeBehavior))
function resetAdditive(){
  if(nonAdditive.value)for(const cell of cells.value)cell.additiveDimensions=[]
}
function limitAdditive(cell:Cell){
  cell.additiveDimensions=cell.additiveDimensions.filter(d=>split(cell.grain).includes(d))
}
function jump(index:number){
  const fieldset=document.querySelectorAll<HTMLFieldSetElement>('#metric-editor fieldset')[index]
  fieldset?.scrollIntoView({block:'start'})
  fieldset?.querySelector<HTMLElement>('input:not(:disabled),select,textarea,button')?.focus({preventScroll:true})
}
function addResult(){
  if(!cells.value.length && !assets.value.length)search()
  cells.value.push(entry())
}
function updateAsset(cell:Cell){
  const row=assets.value.find(asset=>asset.datasetId===cell.datasetId)
  cell.columns=row?.columns||[]
  cell.tableName=row?.tableName||''
  cell.bizName=row?.bizName||''
  cell.columnId=cell.columnName=''
}
function search(){
  applied=query.value.trim()
  void fetchAssets(0)
}
async function fetchAssets(start:number){
  request?.abort()
  const controller=request=new AbortController()
  assetError.value=''
  loading.value=true
  try{
    const page=await governance.assets(props.department,applied,start,controller.signal)
    if(controller.signal.aborted)return
    offset.value=start
    total.value=page.total
    assets.value=page.data
    for (const cell of cells.value){
      const table=assets.value.find(row=>row.datasetId===cell.datasetId)
      if(table)cell.columns=table.columns
    }
  }catch(cause){
    if(controller.signal.aborted)return
    if(isUnavailable(cause))emit('unavailable')
    else assetError.value=errorText(cause)
  }finally{
    if(!controller.signal.aborted)loading.value=false
  }
}
onMounted(()=>{if(cells.value.length)search()})
onBeforeUnmount(()=>{active=false;request?.abort()})

const code=/^[A-Za-z0-9_.-]{1,64}$/
function validate(spec:Spec) {
  if(!code.test(spec.code))return '指标编码只能使用英文字母、数字、点、短横线或下划线。'
  const deps=spec.dependencies.map(v=>v.toLowerCase())
  if(!spec.name || !spec.topic || !spec.unit || !spec.definition || !spec.geography)return '请补全指标基本信息和业务定义。'
  if(spec.kind!=='BASE' && (!spec.formula || deps.length<(spec.kind==='COMPOSITE'?2:1)))return '请填写计算说明和足够的依赖指标。'
  if(deps.length>32 || deps.some(v=>!code.test(v)) || unique(deps).length!==deps.length || deps.includes(spec.code.toLowerCase()))
    return '最多填写 32 个有效依赖编码，不能重复或引用当前指标。'
  const seen=new Set<string>()
  for(const [index,result] of spec.results.entries()){
    const label='第 '+(index+1)+' 个结果'
    const match=/^([a-zA-Z]{1,4})([0-9]{1,7})$/.exec(result.position)
    if(!match || !Number(match[2]))return label+'的位置应为列字母加正整数行号，例如 C06。'
    if(!code.test(result.formCode) || !code.test(result.itemCode))return label+'的报表编号和表项编码格式不正确。'
    const key=[result.formCode,result.formVersion,match[1],Number(match[2])].join('|').toUpperCase()
    if(seen.has(key))return label+'与前面同一表样的单元格重复。'
    seen.add(key)
    const dims=result.dimensions.map(d=>d.toLowerCase())
    if(dims.length>32 || dims.some(d=>d.length>64) || unique(dims).length!==dims.length)
      return label+'最多填写 32 个不重复的维度，每个名称最多 64 字。'
    if(result.conditions && !/[\u3400-\u9fff]/.test(result.conditions))return label+'的定位条件应使用中文说明。'
  }
  return ''
}
async function save(){
  if(!active || saving.value)return
  const results:Result[]=cells.value.map(cell=>({
    datasetId:cell.datasetId, columnId:cell.columnId, formCode:cell.formCode,
    itemCode:cell.itemCode, formVersion:cell.formVersion, position:cell.position.toUpperCase(),
    frequency:cell.frequency, dimensions:split(cell.grain), conditions:cell.conditions,
    additiveDimensions:nonAdditive.value ? [] : cell.additiveDimensions.filter(d=>split(cell.grain).includes(d)),
  }))
  const spec:Spec={...form, systemCode:form.systemCode||'未分类', dependencies:form.kind==='BASE' ? [] : split(dependencies.value), results}
  error.value=validate(spec)
  if(error.value)return
  saving.value=true
  try{
    const row=props.edit && base ? await governance.edit(base,spec) : await governance.create(props.department,spec,base?.versionId)
    if(active)emit('saved',row)
  }catch(cause){
    if(!active)return
    if(isUnavailable(cause))emit('unavailable')
    else error.value=errorText(cause)
  }finally{saving.value=false}
}
</script>

<style scoped>
nav{display:flex;gap:10px;margin:0 8px 14px;flex-wrap:wrap}
nav button,.position{color:var(--dc-primary-strong);border:none;border-radius:6px;background:#edf4ff;padding:6px 12px;font-size:14px}
nav button{cursor:pointer}nav button:hover{background:#dbeafe}
form { max-height:calc(100dvh - 290px); min-height:160px; padding:0 8px; overflow:auto; color:var(--dc-text) }
fieldset { border:1px solid var(--dc-border); padding:16px; border-radius:10px; min-width:0; margin:12px 0 18px }
legend { font-weight:700; padding:0 8px; color:var(--dc-primary-strong) }
.tip,small { color:var(--dc-text-2); font-size:13px; margin:6px 0; text-align:left }
small { display:block }
.fields { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px 16px; font-size:14px }
.wide { grid-column:1/-1 }
label { display:grid; gap:6px; min-width:0 }
input:not([type=checkbox]),select,textarea {
  border:1px solid var(--dc-border-strong); padding:8px 10px; border-radius:7px; background:#fff;
  min-width:0; width:100%; font:inherit; color:var(--dc-text); box-sizing:border-box
}
input:focus-visible,select:focus-visible,textarea:focus-visible { outline:2px solid var(--dc-primary); outline-offset:1px }
input:disabled,select:disabled { color:var(--dc-text-2); background:#f2f5f9 }
textarea { resize:vertical; min-height:60px }
.tools,.check { display:flex; align-items:center; gap:8px; flex-wrap:wrap; overflow-wrap:anywhere }
.tools .el-button { margin-left:0 }
section { margin:12px 0 16px; padding:14px; background:#f7faff; border-radius:10px }
section .tools { margin-bottom:10px }
section .tools button { margin-left:auto }
.tools>input { flex:1 1 180px }
.error { color:var(--dc-danger); text-align:left }
@media(max-width:620px){.fields { grid-template-columns:minmax(0,1fr) } fieldset,section {padding:10px} }
</style>
