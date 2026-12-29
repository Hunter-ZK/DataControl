<template>
  <el-drawer :model-value="true" :title="field?'问这个字段':'问这张表'" size="min(570px,96vw)"
    append-to-body @close="emit('close')">
    <div class="consult">
      <header><div><Sparkles :size="18"/> Data Agent</div><h3>{{row.bizName}}</h3>
        <code>{{row.tableName}}{{field?'.'+field.columnName:''}}</code>
        <p>{{field?.bizDefinition||row.bizDefinition||row.description}}</p>
      </header>
      <label>统计日<input type="date" aria-label="表内统计日" :disabled="busy" v-model="day" @change="load(0)" required></label>
      <p role="alert" v-if="warning">{{warning}}</p>
      <div v-if="items.length" class="options">
        <b>选择要核对的报送依据</b>
        <button v-for="x in items" :key="x.versionId" :disabled="busy" :aria-pressed="x.versionId===selected?.versionId"
          @click="selected=x;answer=undefined;warning=''">
          <b>{{x.reportCode}} · {{x.name}} · v{{x.version}}</b>
          <small>{{x.reportName}} · {{x.position}} · {{x.geography}} · {{x.columnName}}</small>
        </button>
        <div v-if="offset || next!=null">
          <el-button :disabled="busy||!offset" @click="load(offset-30)">上一页</el-button>
          <el-button :disabled="busy||next==null" @click="load(next!)">下一页</el-button>
        </div>
      </div>
      <div v-else-if="day && !busy && !warning">
        <p>该日期没有可见的直接报送引用。可继续核对字段定义与血缘，暂无法据此判断报送口径。</p>
        <el-button v-if="canCheck" link type="primary" @click="open('agent')">核对来源表关联</el-button>
        <el-button v-if="canWork" link type="primary" @click="open('work')">起草字段定位任务</el-button>
      </div>
      <section v-if="selected">
        <p v-if="selected.underReview">该期依据正在核定，暂缓引用。</p>
        <template v-else>
          <form @submit.prevent="ask">
            <el-input v-model="question" :disabled="busy" @input="answer=undefined" aria-label="表内提问" maxlength="500" placeholder="例如，这个表项依据哪条制度？"/>
            <el-button type="primary" native-type="submit" :loading="busy">核对依据</el-button>
          </form>
          <article v-if="answer" aria-live="polite">
            <b>{{answer.summary}}</b>
            <p v-for="note in answer.notes" :key="note">{{note}}</p>
            <small>{{selected.sourceTitle}} · {{selected.sourceClause}}</small>
            <el-button link type="primary" @click="emit('run',answer.id,day)">在 Data Agent 继续</el-button>
          </article>
        </template>
      </section>
      <p v-if="busy" role="status">正在核对统计日、授权与版本…</p>
    </div>
  </el-drawer>
</template>
<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref} from 'vue'
import {Sparkles} from 'lucide-vue-next'
import {http,type ScopedColumn,type ScopedDatasetDetail} from '@/api/client'
import type { NavigationRequest } from '@/api/portalNavigation'
import {useCapabilities} from '@/api/portalCapabilities'
import {containsSensitiveInput,metadataWarning} from '@/utils/metadataInput'
import {usePageRecheck} from '@/composables/usePageRecheck'
import {reportApi,today,type ReportPage,type Report,reportError,isUnavailable} from '@/api/scopedReports'
const props=defineProps<{row:ScopedDatasetDetail;field?:ScopedColumn;period?:string}>()
const emit=defineEmits<{navigate:[page:'agent'|'work',context:NavigationRequest];close:[];run:[id:string,period:string];unavailable:[]}>()
const {access}=useCapabilities()
const technical=computed(()=>access.value.v2 && access.value.capabilities?.includes('technical'))
const canCheck=computed(()=>technical.value && access.value.contracts && access.value.capabilities?.includes('lineage'))
const canWork=computed(()=>technical.value && access.value.work && access.value.capabilities?.includes('task'))
function open(page:'agent'|'work'){
  if(!day.value || busy.value || !(page==='agent'?canCheck.value:canWork.value))return
  const context={datasetId:props.row.assetId,period:day.value,openContract:page==='agent'}
  emit('close')
  emit('navigate',page,context)
}
const day=ref(props.period||today()),items=ref<Report[]>([]),selected=ref<Report>()
const question=ref(''),warning=ref(''),busy=ref(false),next=ref<number|null>(),offset=ref(0)
type Answer={id:string;summary:string;notes:string[];evidence:Report[]}
const answer=ref<Answer>()
let seq=0
function fail(cause:unknown){
  warning.value=reportError(cause)
  if(isUnavailable(cause)){items.value=[];selected.value=undefined;emit('unavailable')}
}
async function load(start:number){
  const token=++seq
  answer.value=selected.value=undefined
  items.value=[];warning.value='';busy.value=false
  if(!day.value)return
  busy.value=true
  try{
    const params={datasetId:props.row.assetId,period:day.value,columnId:props.field?.assetId}
    const res=access.value.v2 ? (await http.get<ReportPage<Report>>('/scoped/agent/report-items',
      {params:{...params,offset:start,limit:30}})).data : await reportApi.items(params,start,30)
    if(token!==seq)return
    items.value=res.data;offset.value=start;next.value=res.nextOffset
    if(items.value.length===1 && !start && !next.value)selected.value=items.value[0]
  }catch(err){if(token===seq)fail(err)}
  finally{if(token===seq)busy.value=false}
}
async function ask(){
  const entry=selected.value
  if(!entry||busy.value||entry.underReview)return
  if(containsSensitiveInput(question.value)){warning.value=metadataWarning;return}
  const token=++seq
  busy.value=true;warning.value='';answer.value=undefined
  try{
    const {data}=await http.post<{data:Answer}>('/scoped/guidance',{period:day.value,
      requestKey:crypto.randomUUID(),question:question.value,intent:'auto',itemId:entry.itemId,
      ...(access.value.v2?{profile:'business',itemVersionId:entry.versionId}:{})})
    if(token!==seq)return
    const evidence=data.data.evidence[0]
    if(evidence?.versionId!==entry.versionId || evidence.datasetId!==props.row.assetId){
      await load(0)
      warning.value='该依据已变化，请重新核对表项。'
    }else answer.value=data.data
  }catch(err){if(token===seq)fail(err)}
  finally{if(token===seq)busy.value=false}
}
usePageRecheck(()=>{if(access.value.v2)return load(offset.value)})
onMounted(()=>load(0))
onBeforeUnmount(()=>++seq)
</script>
<style scoped>
.consult{display:grid;gap:16px;color:var(--dc-text-2);font-size:14px;line-height:1.7;overflow-wrap:anywhere}
header,article{background:#f0f6ff;padding:17px;border-radius:14px}
header div,label,form{display:flex;gap:8px;align-items:center;color:var(--dc-primary-strong)}
h3{margin:8px 0;color:var(--dc-text)}p{margin:6px 0}.options{display:grid;gap:9px}
input,.options button{padding:10px 12px;background:white;border-radius:9px;border:1px solid #d3e1f3;color:#305387}
.options button{cursor:pointer;text-align:left}.options button[aria-pressed=true]{background:#f0f7ff;border-color:#4176de}
small{display:block;font-size:12px;line-height:1.8}
article{margin-top:13px}article button{margin-top:15px}
</style>
