<template>
  <div class="registry">
    <header class="bar">
      <div>
        <h2>指标版本</h2>
        <small>可单独管理业务定义，也可以绑定固定报表中的 ADS 结果。仅保存元数据。</small>
      </div>
      <el-button v-if="can('author')" type="primary" :disabled="busy" @click="editor={edit:false}">新增指标</el-button>
    </header>
    <form class="metric-filters" aria-label="筛选指标版本" @submit.prevent="filterRows">
      <el-input v-model="terms.q" clearable maxlength="128" aria-label="指标关键词" placeholder="指标名称、编码、主题或口径"/>
      <select v-model="terms.systemCode" aria-label="业务体系筛选">
        <option value="">全部业务体系</option><option v-for="name in systems" :key="name">{{name}}</option>
      </select>
      <select v-model="terms.status" aria-label="版本状态筛选">
        <option value="">全部状态</option><option v-for="(name,key) in statuses" :key="key" :value="key">{{name}}</option>
      </select>
      <el-button type="primary" plain native-type="submit" :disabled="busy">筛选版本</el-button>
      <el-button :disabled="busy" @click="reset">重置</el-button>
    </form>
    <el-alert v-if="message" type="success" :title="message" @close="message=''"/>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <el-table v-loading="busy" :data="rows" row-key="versionId" max-height="480" empty-text="本部门暂无指标版本">
      <el-table-column label="指标名称 / 编码" min-width="192">
        <template #default="{row}"><strong>{{row.name}}</strong><small>{{row.code}} · v{{row.version}}</small></template>
      </el-table-column>
      <el-table-column label="体系 / 主题" min-width="165">
        <template #default="{row}">{{row.systemCode||'未分类'}}<small>{{row.topic}} · {{kind(row)}}</small></template>
      </el-table-column>
      <el-table-column label="固定报表结果" min-width="150">
        <template #default="{row}">
          <template v-if="row.results.length">
            {{row.results[0].formCode}} · {{row.results[0].position}}
            <small>{{row.results[0].tableName}} · 共 {{row.results.length}} 处</small>
          </template>
          <small v-else>仅登记定义</small>
        </template>
      </el-table-column>
      <el-table-column prop="validFrom" label="生效日期" width="122"/>
      <el-table-column label="状态" width="108">
        <template #default="{row}"><el-tag :type="tone(row)">{{status(row)}}</el-tag></template>
      </el-table-column>
      <el-table-column label="操作" width="100">
        <template #default="{row}">
          <el-button link type="primary" :disabled="busy" @click="inspect(row)">查看版本</el-button>
        </template>
      </el-table-column>
    </el-table>
    <footer class="bar">
      <small>共 {{total}} 个版本<span v-if="total"> · 第 {{Math.floor(offset / limit) + 1}} 页</span></small>
      <div>
        <el-button :disabled="busy || !offset" @click="load(offset-limit)">上一页</el-button>
        <el-button :disabled="busy || offset+limit>=total" @click="load(offset+limit)">下一页</el-button>
      </div>
    </footer>

    <article v-if="current" ref="panel" tabindex="-1" aria-label="指标版本详情">
      <div class="bar">
        <div>
          <h2>{{current.name}} · v{{current.version}}</h2>
          <small>{{current.code}}　{{status(current)}} · {{current.validFrom}} 起</small>
        </div>
        <el-button link @click="inspect()">关闭详情</el-button>
      </div>
      <p>{{current.definition}}</p>
      <dl>
        <div><dt>业务体系</dt><dd>{{current.systemCode||'未分类'}}</dd></div>
        <div><dt>业务主题</dt><dd>{{current.topic}}</dd></div>
        <div><dt>类型与时间属性</dt><dd>{{kind(current)}} · {{behaviors[current.timeBehavior]}}</dd></div>
        <div><dt>单位与归属</dt><dd>{{current.unit}} · {{current.geography}}</dd></div>
        <div><dt>过滤条件</dt><dd>{{current.filters || '未登记'}}</dd></div>
        <div><dt>汇总规则</dt><dd>{{current.aggregation || '未登记'}}</dd></div>
        <div><dt>缺失值处理</dt><dd>{{current.nullPolicy || '未登记'}}</dd></div>
        <div v-if="current.formula"><dt>计算说明</dt><dd>{{current.formula}}</dd></div>
        <div v-if="current.dependencies.length"><dt>计算依赖</dt><dd>{{current.dependencies.join('、')}}</dd></div>
        <div class="wide"><dt>制度依据</dt><dd>{{current.sourceTitle || '未登记'}} · {{current.sourceClause || '未登记'}}</dd></div>
      </dl>
      <h3>固定报表定位 · {{current.results.length}}</h3>
      <p v-if="!current.results.length">仅登记指标定义，未登记可复用的 ADS 结果。</p>
      <section v-for="(cell,i) in current.results" :key="i">
        <strong>{{cell.formCode}} · 表样 {{cell.formVersion}} · {{cell.position}} · {{cell.itemCode}}</strong>
        <p>{{cell.bizName}}　<code>{{cell.tableName}}.{{cell.columnName}}</code></p>
        <p>结果粒度　{{[frequencies[cell.frequency], ...cell.dimensions].join(' × ')}}</p>
        <p>允许汇总　{{cell.additiveDimensions.join('、') || '未允许跨维度相加'}}</p>
        <p>定位条件　{{cell.conditions || '待补充'}}</p>
      </section>
      <small>编制人 {{current.authorId}} · 审核人 {{current.reviewerId ?? '—'}} · 发布人 {{current.publisherId ?? '—'}}</small>
      <p v-if="current.reviewNote">处理意见　{{current.reviewNote}}</p>
      <label v-if="reviewable || withdrawable">
        {{reviewable ? '审核意见' : '撤回原因'}}（至少 10 字）
        <textarea v-model="note" maxlength="2000" :disabled="busy" rows="3"/>
      </label>
      <p v-if="problem" class="problem" role="alert">{{problem}}</p>
      <div class="actions">
        <template v-if="editable">
          <el-button :disabled="busy" @click="editor={edit:true,base:current}">编辑草稿</el-button>
          <el-button v-if="current.status==='DRAFT'" type="primary" :disabled="busy" @click="transition('submit')">送审</el-button>
        </template>
        <template v-if="reviewable">
          <el-button v-if="current.status==='PENDING_REVIEW'" type="primary" :disabled="busy || shortNote" @click="transition('approve')">审核通过</el-button>
          <el-button :disabled="busy || shortNote" @click="transition('reject')">退回</el-button>
        </template>
        <el-button v-if="publishable" type="primary" :disabled="busy" @click="transition('publish')">发布</el-button>
        <el-button v-if="revisable"
          type="primary" :disabled="busy" @click="editor={edit:false,base:current}">编制新版本</el-button>
        <el-button v-if="withdrawable" type="danger" plain :disabled="busy || shortNote" @click="transition('withdraw')">撤回</el-button>
      </div>
    </article>
    <MetricEditor v-if="editor" :department="department" :candidates="published" :systems="systems" v-bind="editor"
      @cancel="editor=undefined" @saved="row=>finish(row,'指标草稿已保存')" @unavailable="unavailable"/>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { metricKinds, behaviors, frequencies } from '@/api/metricLibrary'
import { isUnavailable } from '@/api/scopedReports'
import { governance, statuses, actions, errorText, limit, type Version, type Action } from '../metricGovernance'
import MetricEditor from './MetricEditor.vue'

const props = defineProps<{department: string; actions: string[]; userId: number}>()
const emit = defineEmits<{unavailable: []}>()
const rows = ref<Version[]>([]), total = ref(0), offset = ref(0), busy = ref(false)
const systems=ref<string[]>([])
const empty=()=>({q:'',systemCode:'',status:''})
const terms=ref(empty()), applied=ref(empty())
function filterRows(){
  if(busy.value)return
  applied.value={...terms.value}
  void load(0)
}
function reset(){terms.value=empty();filterRows()}
const current = ref<Version>(), panel = ref<HTMLElement>()
const note = ref(''), problem = ref(''), message = ref(''), error = ref('')
const editor = ref<{edit: boolean; base?: Version}>()
const shortNote = computed(()=>note.value.trim().length < 10)
const can = (action: string) => props.actions.includes(action)
const kind = (row: Version) => metricKinds[row.kind]
const status = (row: Version) => statuses[row.status]
const tone = (row: Version) => row.status==='PUBLISHED' ? 'success' :
  row.status==='REJECTED' || row.status==='WITHDRAWN' ? 'danger' : row.status==='DRAFT' ? 'info' : 'primary'
const published = computed(()=>rows.value.filter(row=>row.status==='PUBLISHED'))
const revisable = computed(()=>current.value && can('author') && ['PUBLISHED','WITHDRAWN'].includes(current.value.status) &&
  !rows.value.some(row=>row.id===current.value?.id && row.version > current.value.version))
const editable = computed(()=>current.value && ['DRAFT','REJECTED'].includes(current.value.status) &&
  can('author') && current.value.authorId===props.userId)
const reviewable = computed(()=>current.value && ['PENDING_REVIEW','APPROVED'].includes(current.value.status) && can('review') &&
  current.value.authorId!==props.userId)
const publishable = computed(()=>current.value?.status==='APPROVED' && can('publish') &&
  current.value.authorId!==props.userId && current.value.reviewerId!==props.userId)
const withdrawable = computed(()=>current.value?.status==='PUBLISHED' && can('publish') &&
  current.value.authorId!==props.userId && current.value.reviewerId!==props.userId)
const scope = new AbortController()
onBeforeUnmount(()=>scope.abort())
onMounted(()=>load(0))

function unavailable(){
  scope.abort()
  rows.value=[]
  current.value=editor.value=undefined
  emit('unavailable')
}
async function inspect(row?: Version){
  current.value=row
  note.value=problem.value=''
  if(row){
    await nextTick()
    panel.value?.focus({preventScroll:true})
    panel.value?.scrollIntoView({block:'nearest'})
  }
}
async function load(start: number, selectedId?: string){
  busy.value=true
  error.value=''
  if(!selectedId)message.value=''
  void inspect()
  rows.value=[]
  try {
    const page=await governance.list(props.department,start,scope.signal,applied.value)
    if(scope.signal.aborted)return
    if(!page.data.length && start>0){await load(0,selectedId);return}
    systems.value=page.systems||[]
    rows.value=page.data
    total.value=page.total
    offset.value=start
    if(selectedId)void inspect(page.data.find(row=>row.versionId===selectedId))
  }catch(cause){
    if(!scope.signal.aborted){
      if(isUnavailable(cause))unavailable()
      else error.value=errorText(cause)
    }
  }finally{busy.value=false}
}
async function finish(row:Version, text:string){
  editor.value=undefined
  message.value=text
  applied.value={...empty(),q:row.code}
  terms.value={...applied.value}
  await load(0,row.versionId)
}
async function transition(action:Action) {
  const row=current.value
  if(!row || busy.value)return
  const comment=note.value.trim()
  const label=actions[action]
  const warning=action==='withdraw'?'撤回后该版本将停止提供复用依据。':''
  busy.value=true
  try{
    const ok=await ElMessageBox.confirm(warning+'确认'+label+'「'+row.name+'」v'+row.version+'？',
      '指标版本确认',{confirmButtonText:'确认',cancelButtonText:'取消',type:action==='withdraw'?'warning':'info'})
      .then(()=>true,()=>false)
    if(!ok || scope.signal.aborted || current.value?.versionId!==row.versionId)return
    const result=await governance.act(row,action,comment)
    if(!scope.signal.aborted)await finish(result,'操作成功 · '+label)
  }catch(cause){
    if(scope.signal.aborted)return
    if(isUnavailable(cause))unavailable()
    else problem.value=errorText(cause)
  }finally{busy.value=false}
}
</script>

<style scoped>
.metric-filters {display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0}
.metric-filters .el-input {flex:1;min-width:210px;max-width:430px}
.metric-filters select {padding:6px 10px;background:white;color:#334155;font:inherit;border-radius:5px;border:1px solid #d6dfe9;max-width:200px}
.metric-filters .el-button {margin:0}
.registry { overflow-wrap:anywhere }
.bar,.actions { display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin:12px 0 }
.bar { justify-content:space-between }
.registry h2 { font-size:17px; margin:0 0 6px }
.registry small,dt { display:block; color:var(--dc-text-2); font-size:13px }
.registry article { margin-top:18px; border-top:1px solid var(--dc-border); padding-top:10px; outline:none }
dl { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr)); gap:16px;
  padding:16px; border-radius:10px; background:#f5f8fe }
.wide { grid-column:1/-1 }
dd { margin:5px 0 0; font-size:14px; white-space:pre-wrap }
section { border-left:3px solid var(--dc-primary); padding:3px 14px; margin-bottom:14px; background:#f9fbff; font-size:14px }
section p { margin:6px 0 }
label { display:grid; font-size:14px; gap:6px; margin-top:14px }
textarea { font:inherit; border:1px solid var(--dc-border); border-radius:8px; padding:10px; resize:vertical }
.problem { color:var(--dc-danger) }
.actions .el-button { margin-left:0 }
</style>
