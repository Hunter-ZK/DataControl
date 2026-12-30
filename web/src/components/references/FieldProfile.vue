<script setup lang="ts">
import {computed} from 'vue'
import { CircleHelp, ListFilter } from 'lucide-vue-next'
import type { Attribute, DictionaryMode, Focus, ReferenceProfile } from '@/api/assetReferences'

const props=defineProps<{profile:ReferenceProfile; kind:DictionaryMode; focus?:Focus}>()
const emit=defineEmits<{choose:[focus?:Focus]}>()
const labels:Record<Attribute,string>={label:'字段名称',type:'数据类型',unit:'计量单位',codeTable:'取值码表',standard:'引用标准'}
const facets=computed(()=>{
  const attributes:Attribute[]=props.kind==='codes'?['standard','label']:['label','type','unit','codeTable']
  return attributes.flatMap(attribute=>{
    const group=props.profile[attribute]
    if(!group || (group.count===1 && !group.items[0]?.value))return []
    return [{attribute,label:labels[attribute],...group}]
  })
})
function active(attribute:Attribute,variant:string){
  return props.focus?.attribute===attribute && props.focus.variant===variant
}
</script>
<template>
  <section class="profile" :aria-label="kind==='standards'?'字段登记对照':'码表使用场景'">
    <header>
      <b>{{kind==='standards'?'字段登记对照':'码表使用场景'}}</b>
      <span>按引用字段数统计 · 点选可定位对应字段</span>
    </header>
    <p v-if="kind==='standards' && profile.definition?.count===1 && profile.definition.items[0]?.value" class="meaning">
      {{profile.definition.items[0].value}}
    </p>
    <details v-if="kind==='standards' && (profile.definition?.count || 0)>1">
      <summary>查看 {{profile.definition?.count}} 种字段说明</summary>
      <p v-for="item in profile.definition?.items" :key="item.value">{{item.value || '未填写'}} · {{item.fields}} 个字段</p>
      <small v-if="profile.definition!.count>8">展示引用最多的 8 种说明</small>
    </details>
    <dl>
      <div v-for="facet in facets" :key="facet.attribute">
        <dt :class="{different:kind==='standards' && facet.count>1}">{{facet.label}}</dt>
        <dd>
          <button v-for="item in facet.items" :key="item.value"
            :aria-pressed="active(facet.attribute,item.value)"
            :aria-label="'筛选'+facet.label+'为'+(item.value || '未登记')"
            @click="emit('choose',active(facet.attribute,item.value)?undefined:{attribute:facet.attribute,variant:item.value})">
            {{item.value || '未登记'}} <b>{{item.fields}}</b>
          </button>
          <small v-if="facet.count>8">共 {{facet.count}} 种，显示前 8 种</small>
        </dd>
      </div>
    </dl>
    <p class="help" v-if="kind==='standards'"><CircleHelp :size="14"/>按同部门、同标准编号汇总所有可见字段。字段登记只反映实际用法，是否符合标准须对照正式条文。</p>
    <p class="current" v-if="focus"><ListFilter :size="14"/>当前筛选　{{labels[focus.attribute]}} · {{focus.variant || '未登记'}}
      <button @click="emit('choose',undefined)">取消筛选</button>
    </p>
  </section>
</template>
<style scoped>
.profile{margin-top:16px;font-size:13px;color:var(--dc-text-2)}
header,.current,.help,dd{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
header{justify-content:space-between;margin-bottom:10px}
header b{font-size:15px;color:var(--dc-text)}
dl{margin:6px 0 10px;border-block:1px solid var(--dc-border)}
dl>div{display:grid;grid-template-columns:82px 1fr;gap:12px;padding:9px 0;align-items:baseline}
dl>div+div{border-top:1px dashed var(--dc-border)}
dt{font-weight:600}
dd,p{margin:0}
dd{gap:5px}
button{cursor:pointer;background:#f1f6fd;border:1px solid transparent;border-radius:6px;line-height:1.5;padding:3px 9px;font:inherit;color:var(--dc-primary-strong);text-align:left;overflow-wrap:anywhere}
button:hover,button[aria-pressed=true]{background:#e6f0ff;border-color:var(--dc-primary)}
button b{padding-left:5px;font-variant-numeric:tabular-nums}
.meaning,details{padding:10px 14px;border-left:3px solid #9dbef1;background:#f6f9ff;line-height:1.7;margin:8px 0}
summary{cursor:pointer;color:var(--dc-primary-strong)}
details p{margin-top:7px}
.help{color:var(--dc-text-3);font-size:12px;flex-wrap:nowrap;align-items:flex-start}
.help svg{flex-shrink:0}
.current,.different{color:#87530a}
.current{margin-top:12px}
</style>
