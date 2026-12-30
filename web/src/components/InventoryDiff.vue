<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Snapshot } from '@/api/inventoryHistory'
import type { NavigationRequest, Section } from '@/api/portalNavigation'

const props=defineProps<{detail:Snapshot}>()
const emit=defineEmits<{close:[];asset:[id:string];navigate:[section:Section,request:NavigationRequest]}>()
const impact=computed(()=>props.detail.impact)
const query=ref(''), changesOnly=ref(false), limit=ref(30)
const time=(s:string)=>s.slice(0,19).replace('T',' ')
const changed=(field:Snapshot['fields'][number])=>field.state!=='未变'&&field.state!=='在册'
const count=computed(()=>props.detail.fields.filter(changed).length)
const fields=computed(()=>props.detail.fields.filter(f=>(!changesOnly.value||changed(f))&&
  (f.name+' '+(f.cnName||'')).toLowerCase().includes(query.value.trim().toLowerCase())))
watch(()=>props.detail,()=>{query.value='';changesOnly.value=!!count.value},{immediate:true})
watch([query,changesOnly],()=>{limit.value=30})
</script>

<template>
  <div class="diff">
    <div class="bar">
      <h2>{{detail.bizName}} · {{detail.action}}</h2>
      <button v-if="detail.assetId" @click="emit('asset',detail.assetId)">查看当前表</button>
      <button @click="emit('close')">收起快照</button>
    </div>
    <p>{{detail.tableName}} · 版本 {{detail.revision}} · {{time(detail.stamp)}}
      <span v-if="detail.before">，与上一版 {{time(detail.before)}} 对照</span>
      <span v-else>，为首次记录，仅展示当时登记值</span></p>
    <div v-if="detail.tableChanges.length" class="facts">
      <div v-for="d in detail.tableChanges" :key="d.label">
        <b>{{d.label}}</b> <template v-if="detail.before"><del>{{d.before}}</del> → </template>{{d.after}}
      </div>
    </div>
    <h3>下游影响核查</h3>
    <template v-if="impact">
      <p>沿当前可见血缘追踪，按 {{detail.period}} 有效的指标与报送项列出待核对象。字段链路仅采用已确认映射。
        表关联提示潜在影响，需结合口径复核。未登记、已下线或无权查看的依赖不会列出。</p>
      <p v-if="impact.truncated" class="warn">已达到追踪上限，仅显示部分依赖。</p>
      <div class="paths">
        <div><strong>下游表 · {{impact.tables.length}}</strong>
          <button v-for="t in impact.tables" :key="t.assetId" @click="emit('asset',t.assetId)">
            {{t.bizName}} <small>{{t.tableName}} · 第 {{t.depth}} 层 · {{t.columns.length?'字段链路 '+t.columns.join('、'):'表级关联'}}</small>
          </button>
        </div>
        <div v-if="impact.metricsEnabled"><strong>指标 · {{impact.metrics.length}}</strong>
          <button v-for="m in impact.metrics" :key="m.id" @click="emit('navigate','metrics',{metricId:m.id,period:detail.period})">
            {{m.name}} <small>{{m.code}} · {{m.evidence}} {{m.underReview?'· 复核中':''}}</small>
          </button>
        </div>
        <div><strong>报送项 · {{impact.reports.length}}</strong>
          <button v-for="r in impact.reports" :key="r.versionId"
            @click="emit('navigate','reports',{itemId:r.itemId,itemVersionId:r.versionId,period:detail.period})">
            {{r.reportCode}} {{r.position}} · {{r.name}} <small>{{r.evidence}} {{r.underReview?'· 复核中':''}}</small>
          </button>
        </div>
      </div>
    </template>
    <p v-else>该表当前已下线，无法按在线血缘核查下游。</p>
    <div class="bar">
      <h3>字段快照 <small v-if="detail.before">变动 {{count}} 个字段</small></h3>
      <input type="search" aria-label="检索快照字段" placeholder="字段名或中文名" v-model="query"/>
      <label v-if="detail.before"><input type="checkbox" v-model="changesOnly"/> 只看变动</label>
    </div>
    <p>字段角色、统计日和分区仅展示当时登记的规则。使用前请在当前表核对规则有效性。</p>
    <p v-if="!fields.length">没有匹配的字段。</p>
    <div class="field" v-for="(f,i) in fields.slice(0,limit)" :key="i">
      <div><b>{{f.cnName}} {{f.name}}</b> <small>{{f.state}}</small></div>
      <div>
        <template v-if="changed(f)">
          <div v-for="d in f.changes" :key="d.label">{{d.label}} <del>{{d.before}}</del> → {{d.after}}</div>
        </template>
        <details :open="!changed(f)">
          <summary>{{f.state==='移除'?'移除前':'当时'}}登记值</summary>
          <span v-for="d in f.facts" :key="d.label">{{d.label}} {{d.value}} </span>
        </details>
      </div>
    </div>
    <button v-if="fields.length>limit" @click="limit+=30">再显示 {{Math.min(30,fields.length-limit)}} 个字段</button>
  </div>
</template>
<style scoped>
.diff{overflow-wrap:anywhere;line-height:1.7}.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
h2,h3{font-size:17px;margin:0 auto 0 0}h3{margin-top:16px}.bar h3{margin-top:0}
.diff button,input[type=search]{font:inherit;color:var(--dc-primary);background:#fff;padding:6px 10px;border:1px solid var(--dc-border);border-radius:8px;max-width:100%}
.diff button,summary{cursor:pointer}.diff button:hover{background:#eef5ff}small,p,span{font-size:13px;color:var(--dc-text-2);font-weight:400}
small{display:block}.warn,del{color:#a35813}
.facts{padding:12px 14px;background:#f5f8ff;border-radius:8px;display:grid;gap:5px}
.paths{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:15px;margin:12px 0 20px}
.paths>div{display:grid;align-content:start;gap:8px;max-height:285px;overflow:auto}
.paths button{text-align:left;overflow-wrap:anywhere}
.field{padding:12px 0;border-top:1px solid var(--dc-border);display:grid;grid-template-columns:minmax(140px,28%) minmax(0,1fr);gap:8px}
span{margin-right:12px}summary{font-size:13px;color:var(--dc-text-2)}
.bar+.field{margin-top:12px}
@media(max-width:600px){.field{grid-template-columns:minmax(0,1fr)}}
</style>
