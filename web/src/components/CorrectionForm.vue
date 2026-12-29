<script setup lang="ts">
import { computed, inject, onBeforeUnmount, ref, watch } from 'vue'
import { isAxiosError } from 'axios'
import { MessageSquarePlus } from 'lucide-vue-next'
import { corrections, enabledKey, labels, type Target } from '@/api/corrections'
import { containsSensitiveInput, metadataWarning } from '@/utils/metadataInput'
const props=defineProps<{target:Target;name:string}>()
const enabled=inject(enabledKey,ref(false))
const dialog=ref<HTMLDialogElement>()
const attribute=ref(''),description=ref(''),proposal=ref(''),status=ref('')
const busy=ref(false),submitted=ref(false)
let epoch=0
const blocked=computed(()=>busy.value || !attribute.value.trim() || !description.value.trim() || !proposal.value.trim())
function reset(){
  ++epoch
  busy.value=submitted.value=false
  attribute.value=description.value=proposal.value=status.value=''
}
watch([()=>JSON.stringify(props.target),enabled],()=>{dialog.value?.close();reset()},{flush:'sync'})
onBeforeUnmount(reset)
async function send(){
  if(!enabled.value||blocked.value||submitted.value)return
  if(containsSensitiveInput(attribute.value,description.value,proposal.value)){
    status.value=metadataWarning
    return
  }
  const step=++epoch
  busy.value=true
  status.value=''
  try{
    const ticket=await corrections.submit({...props.target,attribute:attribute.value.trim(),
      description:description.value.trim(),proposal:proposal.value.trim()})
    if(step!==epoch)return
    if(!ticket?.id||ticket.status!=='OPEN')throw Error()
    submitted.value=true
    status.value='已提交给所在部门的数据维护员。可在个人中心的「我的纠错」查看进展。'
  }catch(error){
    if(step===epoch){
      const code=isAxiosError(error)?error.response?.status:undefined
      status.value=code===422?metadataWarning:code && [401,403,404,409].includes(code)
        ?'权限或对象版本已变化，请刷新后重试。':'暂时无法确认提交结果，请先到个人中心核对。'
    }
  }finally{if(step===epoch)busy.value=false}
}
</script>
<template>
  <span v-if="enabled" class="correction">
    <button class="link" type="button" @click="dialog?.showModal()">
      <MessageSquarePlus :size="14"/>{{labels[target.kind]}}纠错
    </button>
    <dialog ref="dialog" aria-label="提交元数据纠错" @cancel="busy && $event.preventDefault()" @close="reset">
      <form @submit.prevent="send">
        <header><b>{{labels[target.kind]}}纠错</b><button type="button" :disabled="busy" @click="dialog?.close()">关闭</button></header>
        <p>{{name}} <small v-if="target.period">· {{target.period}}</small></p>
        <template v-if="!submitted">
          <label>需修改的属性<input v-model="attribute" maxlength="64" required placeholder="例如统计粒度、单位或来源字段"/></label>
          <label>发现的问题<textarea v-model="description" maxlength="1000" required rows="3"/></label>
          <label>建议修订内容或依据<textarea v-model="proposal" maxlength="1000" required rows="3"/></label>
          <small>仅填写元数据说明，请勿填写业务明细、样本或凭据。提交后不会直接修改已发布内容。</small>
          <button class="submit" type="submit" :disabled="blocked">{{busy?'提交中…':'提交纠错'}}</button>
        </template>
        <p v-if="status" role="status">{{status}}</p>
      </form>
    </dialog>
  </span>
</template>
<style scoped>
.correction{display:inline-flex;align-items:center}
.correction button{border:none;cursor:pointer;font:inherit;color:var(--dc-primary-strong);background:transparent;border-radius:6px;padding:5px 9px}
.correction .link{display:inline-flex;align-items:center;gap:5px;font-size:13px;white-space:nowrap}
.correction button:hover{background:var(--dc-primary-soft)}
dialog{width:min(480px,90vw);background:#fff;color:var(--dc-text);border:none;border-radius:16px;padding:22px;box-sizing:border-box;margin:auto;max-height:90dvh;overflow:auto;white-space:normal;text-align:left}
dialog::backdrop{background:#142d4966}
dialog form,dialog label{display:grid;gap:12px;font:14px/1.55 system-ui,sans-serif}
dialog label{gap:5px}
dialog header{display:flex;justify-content:space-between;align-items:center;font-size:16px}
dialog p{margin:0;overflow-wrap:anywhere;color:var(--dc-primary-strong)}
dialog small{color:var(--dc-text-2);font-size:12px}
dialog input,dialog textarea{width:100%;font:inherit;box-sizing:border-box;padding:8px;border-radius:7px;border:1px solid var(--dc-border-strong);resize:vertical}
.correction .submit,.correction .submit:hover{background:var(--dc-primary);color:white;padding:9px 16px;justify-self:end}
.correction button:disabled{opacity:.5;cursor:default}
</style>
