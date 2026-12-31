<template>
  <form aria-label="编制正式版本" @submit.prevent="save">
    <fieldset :disabled="busy">
      <h3>{{spec.retirement?'废止':existing?'编辑':base?'修订':'新增'}}{{names[spec.kind]}} · v{{existing?.version??(base?.version||0)+1}}</h3>
      <p>{{spec.retirement?'废止日（含）起停止使用。已发布的历史仍可查询。':'仅填写正式元数据，草稿保存后可预览并送审。编号在本部门同类资料中唯一。'}}</p>
      <div class="form-grid">
        <label>编号<input v-model.trim="spec.code" :disabled="!!base||!!existing" required maxlength="64" pattern="[A-Za-z0-9_.\-一-鿿]+" title="可用中英文、数字、下划线、点与短横线"/></label>
        <label>名称<input v-model.trim="spec.name" :disabled="spec.retirement" required maxlength="200"/></label>
        <label>业务分类<input v-model.trim="spec.domain" :disabled="spec.retirement" required maxlength="128" :placeholder="business.example"/></label>
        <label class="wide">发布依据<input v-model.trim="spec.source" required maxlength="300" placeholder="发布单位、文件名、文号或出处"/></label>
        <label>{{spec.retirement?'废止日':'生效日'}}<input v-model="spec.validFrom" required type="date" :min="base?.spec.validFrom"/></label>
        <label v-if="!spec.retirement">失效日（可选，不含当日）<input v-model="spec.validTo" type="date" :min="spec.validFrom"/></label>
        <label v-if="base" class="wide">{{spec.retirement?'废止':'修订'}}原因<textarea v-model.trim="spec.reason" required maxlength="1000" rows="2"/></label>
        <template v-if="!spec.retirement">
          <label class="wide">适用范围<textarea v-model.trim="spec.scope" required maxlength="1000" rows="2" :placeholder="business.scope"/></label>
          <label class="wide">{{business.title}}<textarea v-model.trim="spec.definition" required maxlength="4000" rows="3" :placeholder="business.hint"/></label>
          <template v-if="spec.kind==='standards'">
            <label>字段类型<input v-model.trim="spec.dataType" required maxlength="64" placeholder="例如 DECIMAL(24,2)"/></label>
            <label>计量单位（可选）<input v-model.trim="spec.unit" maxlength="32" placeholder="例如 元"/></label>
            <label>引用码表（可选）<input v-model.trim="spec.codeTable" maxlength="64" placeholder="本部门正式码表编号"/></label>
            <ReferenceSources class="wide" :department="department" kind="codes" :period="spec.validFrom"
              @unavailable="emit('unavailable')" @select="spec.codeTable=$event.code||''"/>
            <p class="wide">送审和发布时校验码表是否在生效日可用。用户端按标准编号核对已登记字段的类型、单位和码表。</p>
          </template>
        </template>
      </div>
      <template v-if="!spec.retirement && spec.kind==='codes'">
        <h3>正式码值</h3>
        <p>可从 Excel 粘贴“码值”和“含义”两列，多级码表可加第三列“父级码值”，根节点留空。保留前导零，以制表符分隔，最多 20,000 行。修订时请提交整份码表。</p>
        <label>码值与含义<textarea v-model="input" class="codes" rows="9" required :placeholder="'001\t短期\n002\t中长期'" @keydown.tab.exact="insertTab"/></label>
        <p>{{preview}}</p>
      </template>
      <template v-if="!spec.retirement && spec.kind==='definitions'">
        <h3>制度条款与适用表项</h3>
        <p>一条可关联多张报表的多个表项。保存报表和表项的稳定编号，送审、复核、发布时按生效日核对本部门已发布表项。</p>
        <section v-for="(clause,index) in spec.clauses" :key="index">
          <div class="item">
            <label>条款号<input v-model.trim="clause.number" required maxlength="64" placeholder="例 第三条"/></label>
            <el-button type="danger" text :disabled="spec.clauses.length===1" @click="spec.clauses.splice(index,1)">删除条款</el-button>
          </div>
          <label>条款原文<textarea v-model.trim="clause.text" required maxlength="4000" rows="3"/></label>
          <div v-for="(coordinate,j) in clause.items" :key="j" class="item">
            <label>报表编号<input v-model.trim="coordinate.reportCode" required maxlength="64" placeholder="例 M01"/></label>
            <label>表项编号<input v-model.trim="coordinate.itemCode" required maxlength="64" placeholder="例 LOAN"/></label>
            <el-button text @click="clause.items?.splice(j,1)">移除关联</el-button>
          </div>
          <ReferenceSources v-if="(clause.items?.length||0)<100" :department="department" kind="definitions"
            :period="spec.validFrom" @unavailable="emit('unavailable')" @select="link(clause,$event)"/>
          <el-button :disabled="(clause.items?.length||0)>=100" plain @click="(clause.items??=[]).push({reportCode:'',itemCode:''})">手动输入表项编号</el-button>
        </section>
        <el-button :disabled="spec.clauses.length>=200" plain @click="spec.clauses.push({number:'',text:'',items:[]})">新增条款</el-button>
      </template>
      <p v-if="validation" role="alert">{{validation}}</p>
      <footer>
        <el-button type="primary" :loading="busy" native-type="submit">保存草稿</el-button>
        <el-button :disabled="busy" @click="emit('cancel')">取消编辑</el-button>
      </footer>
    </fieldset>
  </form>
</template>

<script setup lang="ts">
import {computed, reactive, ref} from 'vue'
import {names, type ReferenceSpec, type Clause} from '@/api/referenceRegistry'
import type {ReferenceMode} from '@/api/assetReferences'
import {newSpec, parseCodes, type Source, type Version} from '../referenceGovernance'

import ReferenceSources from './ReferenceSources.vue'

const props=defineProps<{department:string;kind:ReferenceMode;existing?:Version;base?:Version;retirement?:boolean;busy:boolean}>()
const emit=defineEmits<{unavailable:[];cancel:[];save:[spec:ReferenceSpec]}>()
const spec=reactive<ReferenceSpec>(props.existing?JSON.parse(JSON.stringify(props.existing.spec)):newSpec(props.kind,props.base?.spec,props.retirement))
const business={
  standards:{example:'机构、客户、信贷交易',scope:'适用的业务对象、数据范围',title:'业务定义',hint:'业务含义、认定边界及计量方式'},
  codes:{example:'行政区划、币种、贷款期限',scope:'适用字段、编码场景与例外',title:'编码规则',hint:'码长、层级、保留码和未分类值处理方式'},
  definitions:{example:'金融统计、专项调查',scope:'填报机构、报送频度与适用报表',title:'填报要求',hint:'报送对象、统计时点、汇总边界及修订要求'},
}[props.kind]
const validation=ref('')
const input=ref(spec.values.map(v=>v.value+'\t'+v.name+(v.parentValue?'\t'+v.parentValue:'')).join('\n'))
const preview=computed(()=>{
  if(!input.value.trim())return ''
  try{return '已识别 '+parseCodes(input.value).length+' 个码值。'}catch(e){return (e as Error).message}
})
function insertTab(event:KeyboardEvent){
  const field=event.target as HTMLTextAreaElement
  const prefix=field.value.slice(0,field.selectionStart).split('\n').pop()
  if(!prefix||prefix.includes('\t'))return
  event.preventDefault()
  field.setRangeText('\t',field.selectionStart,field.selectionEnd,'end')
  input.value=field.value
}
function link(clause:Clause, source:Source){
  const {reportCode,itemCode}=source
  if(!reportCode || !itemCode || source.underReview)return
  const items=clause.items??=[]
  if(!items.some(i=>i.reportCode===reportCode && i.itemCode===itemCode))items.push({reportCode,itemCode})
}
function save(){
  validation.value=''
  if(spec.kind==='codes' && !spec.retirement){
    try{spec.values=parseCodes(input.value)}catch(e){validation.value=(e as Error).message;return}
  }
  if(spec.validTo && spec.validTo<=spec.validFrom){validation.value='失效日须晚于生效日。';return}
  if(spec.clauses.length!==new Set(spec.clauses.map(c=>c.number)).size){validation.value='请勿重复填写条款号。';return}
  emit('save',{...spec,validTo:spec.validTo||null})
}
</script>
<style scoped>
fieldset{border:0;padding:0;min-width:0}h3{margin:14px 0 4px}
.form-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr));gap:14px}
label{display:grid;gap:6px;color:#34465d;font-weight:500}
input,textarea{width:100%;min-width:0;border:1px solid #c9d5e4;border-radius:6px;padding:8px 10px;font:inherit;color:#223751;box-sizing:border-box}
textarea{resize:vertical;line-height:1.6}input:disabled{background:#f4f7fa;color:#55677d}
.codes{tab-size:16;font-family:monospace}
p{color:#526887;font-size:13px;line-height:1.65}p[role=alert]{color:#b42318}
.wide{grid-column:1/-1}
section{background:#f6f9fc;border:1px solid #dde5f1;padding:16px;border-radius:8px;display:grid;gap:12px;margin-bottom:12px}
.item,footer{display:flex;flex-wrap:wrap;align-items:end;gap:12px}footer{margin-top:18px}
</style>
