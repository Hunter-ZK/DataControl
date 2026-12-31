<script setup lang="ts">
import {computed,ref} from 'vue'
const props=defineProps<{items:{key:string;name:string;count:number}[];label:string}>()
defineEmits<{pick:[key:string]}>()
const hover=ref('')
const total=computed(()=>props.items.reduce((n,r)=>n+r.count,0))
const palette=['#336deb','#17b0bc','#8b72e7','#f6ac43','#4eb887','#6599ed','#de78ad']
const arcs=computed(()=>{
  let offset=0
  return props.items.map((row,i)=>{
    const length=100*row.count/(total.value||1)
    const arc={...row,length,offset,color:palette[i%palette.length]}
    offset+=length
    return arc
  })
})
const active=computed(()=>arcs.value.find(r=>r.key===hover.value))
</script>
<template>
  <div class="ringbox" @mouseleave="hover=''">
    <div class="ring">
      <svg viewBox="0 0 128 128">
        <circle cx="64" cy="64" r="50" stroke="#e9f1fc"/>
        <circle v-for="a in arcs" :key="a.key" cx="64" cy="64" r="50" pathLength="100" :stroke="a.color"
          :stroke-dasharray="a.length+' '+(100-a.length)" :stroke-dashoffset="-a.offset"
          :class="{active:hover===a.key}" @mouseenter="hover=a.key" @click="$emit('pick',a.key)"/>
      </svg>
      <div><b>{{(active?.count??total).toLocaleString()}}</b>{{active?.name||label}}</div>
    </div>
    <div class="legend">
      <button v-for="a in arcs" :key="a.key" @focus="hover=a.key" @blur="hover=''" @mouseenter="hover=a.key" @click="$emit('pick',a.key)">
        <i :style="{background:a.color}"/>{{a.name}} <b>{{a.count.toLocaleString()}}</b>
      </button>
    </div>
  </div>
</template>
<style scoped>
.ringbox{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:12px;min-height:214px}
.ring{position:relative;width:46%;min-width:145px;max-width:218px}
.ring svg{display:block;transform:rotate(-90deg);width:100%}
circle{fill:none;stroke-width:15;cursor:pointer}
.active{stroke-width:19}
.ring div{position:absolute;inset:21%;display:flex;flex-direction:column;align-items:center;justify-content:center;font-size:12px;color:#637899;pointer-events:none;overflow:hidden;text-align:center}
.ring b{font-size:21px;color:#163862}
.legend{flex:1;min-width:130px;max-height:225px;overflow:auto}
button{background:none;border:none;width:100%;display:flex;align-items:center;gap:8px;cursor:pointer;color:#435c7a;padding:8px;font-size:13px;text-align:left;overflow-wrap:anywhere}
button:hover{background:#eff6ff;color:#2364d8}
i{border-radius:3px;width:9px;height:9px;flex:none}
button b{margin-left:auto}
</style>
