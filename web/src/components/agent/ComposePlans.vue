<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { planApi, type JointPlan } from '@/api/contractPlans'
import type { Reference } from '@/api/extractionSpec'
import { usePageRecheck } from '@/composables/usePageRecheck'

const props=defineProps<{items:Reference[]; day:string}>()
const plans=computed(()=>props.items.filter((r):r is Extract<Reference,{kind:'plan'}>=>
  r.kind==='plan' && r.input.mode==='fields'))
const preview=ref<JointPlan>(), busy=ref(false), notice=ref('')
const sources=computed(()=>plans.value.map(({id,receipt})=>({id,receipt})))
const guidance=computed(()=>{
  const [first,second]=plans.value
  if(plans.value.length>2)return '仅能组合两份字段方案，请先移除多余的方案。'
  if(!second)return '请再加入一份不同的已审关联。选择相同的统计日和岗位视角，组合结果保留第一份方案的左表粒度。'
  if(first.input.relationId===second.input.relationId)return '两份方案使用了同一条关联，请移除一份，改选连接第三张表的已审关联。'
  if(first.input.profile!==second.input.profile)return '两份方案的岗位视角不同，请用相同岗位重新生成。'
  if(plans.value.some(p=>p.input.period!==props.day || p.period!==props.day))return '统计日已改变，请重新生成两份方案。'
  return ''
})
let generation=0
let timer:ReturnType<typeof setTimeout>|undefined
function reset(){
  clearTimeout(timer)
  generation++
  preview.value=undefined
  busy.value=false
  notice.value=''
}
watch([()=>props.day,()=>JSON.stringify(sources.value)],reset,{flush:'sync'})
onBeforeUnmount(reset)
usePageRecheck(reset)
async function check(copy=false){
  if(guidance.value || busy.value)return
  const prior=preview.value
  if(copy && (!prior || !(Date.parse(prior.expiresAt)>Date.now()))){reset();return}
  reset()
  const n=generation
  busy.value=true
  try{
    const result=await planApi.compose(sources.value,copy?prior?.receipt:undefined)
    if(n!==generation)return
    const ttl=Date.parse(result.expiresAt)-Date.now()
    if(result.status!=='ready' || result.period!==props.day || !(ttl>0) || result.sqlExecuted!==false
      || !result.sql?.trim() || !/^[a-f0-9]{64}$/.test(result.receipt)
      || (copy && (prior?.receipt!==result.receipt || prior.sql!==result.sql)))throw Error()
    preview.value=result
    timer=setTimeout(reset,Math.min(ttl,300000))
    if(copy){
      await navigator.clipboard.writeText(result.sql)
      if(n===generation)notice.value='已复制静态草案。'
    }
  }catch{
    if(n===generation){
      notice.value=preview.value?'复制失败，请检查剪贴板权限。':
        '未通过组合核对。请确认两份方案的有效期、授权和关联方向。两份方案需同源，或按上下游顺序加入。'
    }
  }finally{if(n===generation)busy.value=false}
}
</script>
<template>
  <section v-if="plans.length" aria-label="三表关联核对" class="combined">
    <b>三表关联核对</b>
    <p v-if="guidance">{{guidance}}</p>
    <button v-else :disabled="busy" @click="check()">重新核验并组合两份字段方案</button>
    <template v-if="preview">
      <p>{{preview.topology==='chain'?'连续左关联':'同源左关联'}} · {{preview.summary}}</p>
      <details><summary>查看两份方案的审核依据</summary>
        <p v-for="item in preview.evidence" :key="item">{{item}}</p>
      </details>
      <pre tabindex="0">{{preview.sql}}</pre>
      <small>需求单只导出依据，三表 SQL 请在此单独复制。</small>
      <button :disabled="busy" @click="check(true)">核验并复制三表草案</button>
    </template>
    <p v-if="notice || busy" role="status">{{busy?'正在核验两份方案的授权与版本…':notice}}</p>
  </section>
</template>
<style scoped>
.combined{padding:12px 14px;margin-top:10px;background:var(--dc-primary-soft);border-radius:8px;color:var(--dc-text)}
button{font:inherit;cursor:pointer;color:var(--dc-primary-strong);background:white;border:1px solid var(--dc-border);border-radius:6px;margin-left:8px;padding:6px 10px}
pre{font:13px/1.5 var(--dc-mono);background:#142b43;color:#eef4fa;white-space:pre-wrap;padding:12px;border-radius:8px}
p{margin:7px 0}summary{cursor:pointer}
</style>
