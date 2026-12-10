<template>
  <main class="dc-container dc-page">
    <header class="dc-page-head"><div><span class="dc-eyebrow">SQL TEST WORKBENCH</span><h1 class="dc-title">SQL 合成测试</h1><p class="dc-subtitle">独立测试用例与结果比对，不执行生产 SQL，不连接业务数据库。</p></div></header>
    <el-alert title="本页仅在浏览器本地编辑、导出和导入文件；不向服务器发送 SQL 或测试数据，不直接执行查询。仅使用人工合成数据。" type="warning" :closable="false"/>
    <div class="workbench">
      <section class="dc-card panel">
        <div class="heading"><h2>1. 准备用例</h2><el-button @click="reset">载入示例</el-button></div>
        <p>在 JSON 中分别定义 SQL、测试表及人工预期结果。保留原始文本，避免浏览器转换大整数或浮点类型。</p>
        <label>打开本地用例 <input type="file" accept=".json,application/json" @change="readCase"/></label>
        <el-input v-model="source" type="textarea" :rows="21" spellcheck="false" aria-label="测试用例 JSON" @input="invalidate"/>
        <div class="actions"><el-checkbox v-model="attested">确认仅包含人工合成数据</el-checkbox><el-button type="primary" :disabled="!attested" @click="exportCase">导出用例 JSON</el-button></div>
        <p v-if="error" class="error" role="alert">{{error}}</p>
      </section>
      <section class="dc-card panel">
        <h2>2. 独立运行与比对</h2>
        <p>将导出的文件放入独立、已准备好的本地测试环境。下方命令由操作人员执行，页面不会启动进程。</p>
        <pre class="command">python -m agent3.evaluation.sql_test_cases --input synthetic-case.json --output synthetic-report.json</pre>
        <p>优先使用项目提供的限制网络、权限及资源的测试容器。CLI 单独运行并不构成正式安全沙箱。</p>
        <label>导入执行结果 <input type="file" accept=".json,application/json" :disabled="!attested" @change="readReport"/></label>
        <el-alert v-if="report" :type="report.assertion==='passed'?'success':'warning'" :closable="false" :title="report.assertion==='passed'?'导入报告：合成断言通过':report.assertion==='failed'?'导入报告：合成断言失败':'导入报告：未执行断言'"/>
        <template v-if="report">
          <p>文件 SHA-256 与当前用例匹配。导入报告没有数字签名，不能证明执行器身份或真实业务正确性。</p>
          <div class="metrics"><div><small>执行状态</small><b>{{report.status}}</b></div><div><small>缺失行</small><b>{{report.comparison?.missingRowCount??'—'}}</b></div><div><small>多余行</small><b>{{report.comparison?.unexpectedRowCount??'—'}}</b></div></div>
          <h3>预期结果</h3><pre>{{pretty(report.expectedRows)}}</pre><h3>实际结果</h3><pre>{{pretty(report.rows)}}</pre>
          <h3>差异及执行信息</h3><pre>{{pretty(report.comparison||{error:report.error})}}</pre>
        </template>
        <el-empty v-else description="等待导入与当前用例匹配的报告"/>
        <p class="notice">本页不保存测试文件，不提供服务器用例库，不把导入报告标记为生产验收。</p>
      </section>
    </div>
  </main>
</template>
<script setup lang="ts">
import {ref} from 'vue'
const example=JSON.stringify({dialect:'duckdb',sql:'SELECT SUM(n) AS total FROM sample',tables:[{name:'sample',columns:[{name:'n',type:'BIGINT'}],rows:[[1],[2],[2]]}],expected_columns:['total'],expected_rows:[[5]],ordered:false},null,2)
interface Report {schemaVersion:number;inputSha256:string;syntheticOnly:boolean;productionExecution:boolean;assertion:string;status:string;expectedRows?:unknown;rows?:unknown;comparison?:{missingRowCount?:number;unexpectedRowCount?:number};error?:unknown}
const source=ref(example),attested=ref(false),error=ref(''),report=ref<Report|null>(null)
let epoch=0
function invalidate(){++epoch;report.value=null;error.value='';attested.value=false}
function reset(){source.value=example;invalidate()}
function validate(){const bytes=new TextEncoder().encode(source.value);if(bytes.length>200000)throw Error('用例超过200 KB');const parsed=JSON.parse(source.value);if(!parsed||typeof parsed!=='object'||typeof parsed.sql!=='string'||!Array.isArray(parsed.tables)||!Array.isArray(parsed.expected_rows)||!Array.isArray(parsed.expected_columns))throw Error('用例结构缺少 SQL、合成表或预期结果');return bytes}
async function readCase(e:Event){const input=e.target as HTMLInputElement,file=input.files?.[0];input.value='';if(!file)return;invalidate();const token=epoch;try{if(file.size>200000)throw Error('用例超过200 KB');const text=await file.text();if(token===epoch){source.value=text;validate()}}catch(e){if(token===epoch)error.value=e instanceof Error?e.message:'无法读取用例'}}
function exportCase(){try{if(!attested.value)return;const bytes=validate();const link=document.createElement('a');const url=URL.createObjectURL(new Blob([bytes],{type:'application/json'}));link.href=url;link.download='synthetic-case.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);error.value=''}catch(e){error.value=e instanceof Error?e.message:'无法导出'}}
async function readReport(e:Event){const input=e.target as HTMLInputElement,file=input.files?.[0];input.value='';if(!file||!attested.value)return;const token=++epoch;report.value=null;error.value='';try{if(file.size>1000000)throw Error('报告超过1 MB');const bytes=validate();if(!globalThis.crypto?.subtle)throw Error('需要 HTTPS 或可信 localhost 才能核对文件指纹');const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(b=>b.toString(16).padStart(2,'0')).join('');const value=JSON.parse(await file.text()) as Report;if(value?.schemaVersion!==1||value.syntheticOnly!==true||value.productionExecution!==false||value.inputSha256!==digest||!['passed','failed','not_run'].includes(value.assertion)||typeof value.status!=='string')throw Error('报告边界、格式或用例指纹不匹配');if(token===epoch&&attested.value)report.value=value}catch(e){if(token===epoch)error.value=e instanceof Error?e.message:'无法读取报告'}}
function pretty(value:unknown){return value===undefined?'—':JSON.stringify(value,null,2)}
</script>
<style scoped>.workbench{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:18px 0}.panel{padding:20px;min-width:0}.heading,.actions,.metrics{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.panel h2{margin:0 0 14px}.panel p,.notice{font-size:13px;color:var(--dc-text-2);line-height:1.7}.panel label{display:block;margin:12px 0}.panel pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--dc-bg,#f5f7fa);padding:12px;border-radius:6px;font-size:12px;max-height:280px;overflow:auto}.actions{margin-top:12px}.metrics{margin:16px 0}.metrics div{display:grid;gap:5px}.metrics small{color:var(--dc-text-2)}.panel .error{color:#c0392b}@media(max-width:900px){.workbench{grid-template-columns:1fr}}</style>
