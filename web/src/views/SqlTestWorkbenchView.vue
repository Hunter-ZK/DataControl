<template>
  <main class="dc-container dc-page">
    <header class="dc-page-head"><div><span class="dc-eyebrow">SQL TEST WORKBENCH</span><h1 class="dc-title">SQL 合成测试</h1><p class="dc-subtitle">用少量人工数据检验 SQL 的统计逻辑：预先写出正确答案，再与实际执行结果比较。</p></div></header>
    <section class="dc-card explanation"><h2>为什么需要 SQL 合成测试？</h2><p>例如验证“余额汇总”或“同比正增长客户数”是否算对。无需真实数仓，先构造已知答案的小表，再用 SQL 计算，检查漏算、重复计数及口径错误。它不是 SQL 案例库，也不是大模型问答。</p><div class="steps"><span>① 编写 SQL 和样例</span><span>② 导出并独立运行</span><span>③ 导入结果比对</span></div><p class="notice">本页不向服务器发送 SQL 或测试数据；独立执行器仅处理人工合成数据，不连接真实业务数据库。</p></section>
    <div class="workbench">
      <section class="dc-card panel">
        <div class="heading"><h2>1. 准备测试用例</h2><div><el-button @click="reset">载入示例</el-button><el-button @click="loadGrowth">同比正增长示例</el-button></div></div>
        <p>先查看 SQL、人工测试数据和正确答案。可以直接编辑结构化表格；复杂用例可切换 JSON。</p>
        <label>打开本地用例 <input type="file" accept=".json,application/json" @change="readCase"/></label>
        <div class="heading"><el-radio-group v-model="editorMode" size="small"><el-radio-button value="form" :disabled="!structured">表单编辑</el-radio-button><el-radio-button value="json">高级 JSON</el-radio-button></el-radio-group></div>
        <template v-if="editorMode==='form'&&structured">
          <div class="field"><label>SQL 方言</label><el-select :model-value="structured.dialect" @change="(v:string)=>changeCase(c=>c.dialect=v)"><el-option v-for="d in ['duckdb','maxcompute','hive']" :key="d" :value="d" :label="d"/></el-select></div>
          <label>待测试 SQL</label><el-input :model-value="structured.sql" type="textarea" :rows="6" aria-label="待测试 SQL" spellcheck="false" @update:model-value="(v:string)=>changeCase(c=>c.sql=v)"/>
          <div class="heading"><h3>人工测试数据</h3><el-button size="small" :disabled="structured.tables.length>=8" @click="addTable">新增表</el-button></div>
          <section v-for="(t,ti) in structured.tables" :key="ti" class="fixture">
            <div class="heading"><el-input :model-value="t.name" aria-label="测试表名" @update:model-value="(v:string)=>changeCase(c=>c.tables[ti]!.name=v)"/><el-button size="small" :disabled="structured.tables.length===1" @click="changeCase(c=>c.tables.splice(ti,1))">删除表</el-button></div>
            <div class="table-scroll"><table class="data-table"><thead><tr><th v-for="(col,ci) in t.columns" :key="ci"><el-input :model-value="col.name" aria-label="字段名" @update:model-value="(v:string)=>changeCase(c=>c.tables[ti]!.columns[ci]!.name=v)"/><el-select :model-value="col.type" @change="(v:string)=>changeCase(c=>c.tables[ti]!.columns[ci]!.type=v)"><el-option v-for="kind in kinds" :key="kind" :value="kind" :label="kind"/></el-select><el-button link :disabled="t.columns.length===1" @click="removeColumn(ti,ci)">删列</el-button></th><th>操作</th></tr></thead><tbody><tr v-for="(r,ri) in t.rows" :key="ri"><td v-for="(cell,ci) in r" :key="ci"><el-input :model-value="cellText(cell)" :aria-label="'数据 '+(ri+1)+' '+(ci+1)" @change="(v:string)=>updateCell(ti,ri,ci,v)"/></td><td><el-button link @click="changeCase(c=>c.tables[ti]!.rows.splice(ri,1))">删除</el-button></td></tr></tbody></table></div>
            <div class="actions"><el-button size="small" :disabled="t.columns.length>=32" @click="addColumn(ti)">新增字段</el-button><el-button size="small" :disabled="t.rows.length>=500" @click="changeCase(c=>c.tables[ti]!.rows.push(t.columns.map(()=>null)))">新增行</el-button></div>
          </section>
          <p class="notice">单元格使用 JSON 值：数字 100、文本 "A001"、布尔 true、空值 null。字段类型必须与值匹配。</p>
          <div class="heading"><h3>人工预期结果</h3><el-button size="small" :disabled="structured.expected_columns.length>=32" @click="addExpectedColumn">新增结果列</el-button></div>
          <div class="table-scroll"><table class="data-table"><thead><tr><th v-for="(name,ci) in structured.expected_columns" :key="ci"><el-input :model-value="name" aria-label="预期结果列名" @update:model-value="(v:string)=>changeCase(c=>c.expected_columns[ci]=v)"/><el-button link :disabled="structured.expected_columns.length===1" @click="removeExpectedColumn(ci)">删列</el-button></th><th>操作</th></tr></thead><tbody><tr v-for="(r,ri) in structured.expected_rows" :key="ri"><td v-for="(cell,ci) in r" :key="ci"><el-input :model-value="cellText(cell)" aria-label="预期值" @change="(v:string)=>updateExpected(ri,ci,v)"/></td><td><el-button link @click="changeCase(c=>c.expected_rows.splice(ri,1))">删除</el-button></td></tr></tbody></table></div>
          <el-button size="small" :disabled="structured.expected_rows.length>=100" @click="changeCase(c=>c.expected_rows.push(c.expected_columns.map(()=>null)))">新增预期行</el-button>
          <el-checkbox :model-value="structured.ordered" @change="(v:unknown)=>changeCase(c=>c.ordered=!!v)">要求结果行顺序一致</el-checkbox>
        </template>
        <template v-else><p>原始 JSON 保留精确数值和输入字节。含超出 JavaScript 安全整数范围或特殊数值表示的文件请使用此模式。</p><el-input v-model="source" type="textarea" :rows="21" spellcheck="false" aria-label="测试用例 JSON" @input="invalidate"/></template>
        <div class="actions"><el-checkbox v-model="attested">确认仅包含人工合成数据</el-checkbox><el-button type="primary" :disabled="!attested" @click="exportCase">导出用例 JSON</el-button></div>
        <p v-if="error" class="error" role="alert">{{error}}</p>
      </section>
      <section class="dc-card panel">
        <h2>2. 独立运行与结果比对</h2>
        <p>将下载的 synthetic-case.json 放到项目根目录的 .local 文件夹。Windows 用户在项目根目录 PowerShell 执行下方命令，报告使用时间戳命名，不会覆盖旧文件。</p>
        <pre class="command">{{command}}</pre><el-button @click="copyCommand">复制 Windows 执行命令</el-button><p v-if="copyHint" role="status">{{copyHint}}</p>
        <p>执行完成后，在下方选择生成的 synthetic-report 文件。即使结果错误，报告也会生成；断言失败表示测试发现问题，不是程序故障。</p>
        <p>优先使用项目提供的限制网络、权限及资源的测试容器。CLI 单独运行并不构成正式安全沙箱。</p>
        <label>导入执行结果 <input type="file" accept=".json,application/json" :disabled="!attested" @change="readReport"/></label>
        <el-alert v-if="report" :type="report.assertion==='passed'?'success':'warning'" :closable="false" :title="report.assertion==='passed'?'导入报告：合成断言通过':report.assertion==='failed'?'导入报告：合成断言失败':'导入报告：未执行断言'"/>
        <template v-if="report">
          <p>文件 SHA-256 与当前用例匹配。导入报告没有数字签名，不能证明执行器身份或真实业务正确性。</p>
          <div class="metrics"><div><small>执行状态</small><b>{{report.status}}</b></div><div><small>缺失行</small><b>{{report.comparison?.missingRowCount??'—'}}</b></div><div><small>多余行</small><b>{{report.comparison?.unexpectedRowCount??'—'}}</b></div></div>
          <h3>预期结果</h3><div v-if="Array.isArray(report.expectedRows)&&Array.isArray(report.expectedColumns)" class="table-scroll"><table class="data-table"><thead><tr><th v-for="(n,i) in report.expectedColumns" :key="i">{{n}}</th></tr></thead><tbody><tr v-for="(r,i) in report.expectedRows" :key="i"><td v-for="(v,j) in r" :key="j">{{cellText(v)}}</td></tr></tbody></table></div><pre v-else>{{pretty(report.expectedRows)}}</pre><h3>实际结果</h3><div v-if="Array.isArray(report.rows)&&Array.isArray(report.columns)" class="table-scroll"><table class="data-table"><thead><tr><th v-for="(n,i) in report.columns" :key="i">{{n}}</th></tr></thead><tbody><tr v-for="(r,i) in report.rows" :key="i"><td v-for="(v,j) in r" :key="j">{{cellText(v)}}</td></tr></tbody></table></div><pre v-else>{{pretty(report.rows)}}</pre>
          <h3>差异及执行信息</h3><pre>{{pretty(report.comparison||{error:report.error})}}</pre>
        </template>
        <el-empty v-else description="等待导入与当前用例匹配的报告"/>
        <p class="notice">本页不保存测试文件，不提供服务器用例库，不把导入报告标记为生产验收。</p>
      </section>
    </div>
  </main>
</template>
<script setup lang="ts">
import {computed,ref} from 'vue'
const example=JSON.stringify({dialect:'duckdb',sql:'SELECT SUM(n) AS total FROM sample',tables:[{name:'sample',columns:[{name:'n',type:'BIGINT'}],rows:[[1],[2],[2]]}],expected_columns:['total'],expected_rows:[[5]],ordered:false},null,2)
type Cell=string|number|boolean|null
interface Fixture {name:string;columns:{name:string;type:string}[];rows:Cell[][]}
interface TestCase {dialect:string;sql:string;tables:Fixture[];expected_columns:string[];expected_rows:Cell[][];ordered:boolean}
interface Report {schemaVersion:number;inputSha256:string;syntheticOnly:boolean;productionExecution:boolean;assertion:string;status:string;expectedColumns?:string[];columns?:string[];expectedRows?:Cell[][];rows?:Cell[][];comparison?:{missingRowCount?:number;unexpectedRowCount?:number};error?:unknown}
const source=ref(example),attested=ref(false),error=ref(''),report=ref<Report|null>(null)
const editorMode=ref<'form'|'json'>('form'),copyHint=ref('')
const kinds=['VARCHAR','BIGINT','DOUBLE','BOOLEAN','DATE']
const command=String.raw`$report = ".local/synthetic-report-$(Get-Date -Format yyyyMMdd-HHmmssfff).json"
.\.venv\Scripts\python.exe -m agent3.evaluation.sql_test_cases --input .local/synthetic-case.json --output $report
Write-Host $report`
async function copyCommand(){try{await navigator.clipboard.writeText(command);copyHint.value='命令已复制'}catch{copyHint.value='请手动选中上方命令并复制'}}
function cellText(v:unknown){return JSON.stringify(v)??'null'}
function validCell(v:unknown):v is Cell{return v===null||typeof v==='string'||typeof v==='boolean'||typeof v==='number'&&Number.isFinite(v)&&(!Number.isInteger(v)||Number.isSafeInteger(v))}
const structured=computed<TestCase|null>(()=>{try{
  const c=JSON.parse(source.value)
  if(!c||typeof c.sql!=='string'||!['duckdb','maxcompute','hive'].includes(c.dialect)||typeof c.ordered!=='boolean'||!Array.isArray(c.tables)||!c.tables.length||!Array.isArray(c.expected_columns)||!c.expected_columns.length||!c.expected_columns.every((v:unknown)=>typeof v==='string')||!Array.isArray(c.expected_rows))return null
  if(!c.tables.every((t:Fixture)=>typeof t.name==='string'&&Array.isArray(t.columns)&&t.columns.length&&t.columns.every(col=>typeof col.name==='string'&&kinds.includes(col.type))&&Array.isArray(t.rows)&&t.rows.every(r=>Array.isArray(r)&&r.length===t.columns.length&&r.every(validCell))))return null
  if(!c.expected_rows.every((r:Cell[])=>Array.isArray(r)&&r.length===c.expected_columns.length&&r.every(validCell)))return null
  return c as TestCase
}catch{return null}})
function changeCase(fn:(c:TestCase)=>void){if(!structured.value)return;const c=JSON.parse(JSON.stringify(structured.value)) as TestCase;fn(c);source.value=JSON.stringify(c,null,2);invalidate()}
function parseCell(raw:string):Cell{const v:unknown=JSON.parse(raw);if(!validCell(v))throw Error('请输入有效 JSON 标量；大整数请使用高级 JSON');return v}
function updateCell(t:number,r:number,c:number,v:string){try{const value=parseCell(v);changeCase(x=>x.tables[t]!.rows[r]![c]=value)}catch{error.value='单元格必须为数字、带双引号的文本、true/false 或 null。大整数使用高级 JSON。'}}
function updateExpected(r:number,c:number,v:string){try{const value=parseCell(v);changeCase(x=>x.expected_rows[r]![c]=value)}catch{error.value='预期结果必须是有效 JSON 标量。'}}
function addTable(){changeCase(c=>c.tables.push({name:'sample_'+(c.tables.length+1),columns:[{name:'n',type:'BIGINT'}],rows:[[1]]}))}
function addColumn(t:number){changeCase(c=>{const table=c.tables[t]!;table.columns.push({name:'col_'+(table.columns.length+1),type:'BIGINT'});table.rows.forEach(r=>r.push(null))})}
function removeColumn(t:number,i:number){changeCase(c=>{const table=c.tables[t]!;table.columns.splice(i,1);table.rows.forEach(r=>r.splice(i,1))})}
function addExpectedColumn(){changeCase(c=>{c.expected_columns.push('col_'+(c.expected_columns.length+1));c.expected_rows.forEach(r=>r.push(null))})}
function removeExpectedColumn(i:number){changeCase(c=>{c.expected_columns.splice(i,1);c.expected_rows.forEach(r=>r.splice(i,1))})}
function loadGrowth(){source.value=JSON.stringify({dialect:'duckdb',sql:"WITH c AS (SELECT customer,SUM(balance) AS bal FROM sample_deposit WHERE period='current' GROUP BY customer), p AS (SELECT customer,SUM(balance) AS bal FROM sample_deposit WHERE period='previous' GROUP BY customer) SELECT COUNT(*) AS total FROM c LEFT JOIN p ON c.customer=p.customer WHERE c.bal>=10 AND c.bal>COALESCE(p.bal,0)",tables:[{name:'sample_deposit',columns:[{name:'period',type:'VARCHAR'},{name:'customer',type:'VARCHAR'},{name:'balance',type:'BIGINT'}],rows:[['current','A',6],['current','A',8],['previous','A',10],['current','B',20],['previous','B',30],['current','C',12],['previous','D',100],['current','E',9],['current','F',10],['previous','F',10]]}],expected_columns:['total'],expected_rows:[[2]],ordered:false},null,2);editorMode.value='form';invalidate()}
let epoch=0
function invalidate(){++epoch;report.value=null;error.value='';attested.value=false}
function reset(){source.value=example;editorMode.value='form';invalidate()}
function validate(){const bytes=new TextEncoder().encode(source.value);if(bytes.length>200000)throw Error('用例超过200 KB');const parsed=JSON.parse(source.value);if(!parsed||typeof parsed!=='object'||typeof parsed.sql!=='string'||!Array.isArray(parsed.tables)||!Array.isArray(parsed.expected_rows)||!Array.isArray(parsed.expected_columns))throw Error('用例结构缺少 SQL、合成表或预期结果');return bytes}
async function readCase(e:Event){const input=e.target as HTMLInputElement,file=input.files?.[0];input.value='';if(!file)return;invalidate();const token=epoch;try{if(file.size>200000)throw Error('用例超过200 KB');const text=await file.text();if(token===epoch){source.value=text;editorMode.value='json';validate()}}catch(e){if(token===epoch)error.value=e instanceof Error?e.message:'无法读取用例'}}
function exportCase(){try{if(!attested.value)return;const bytes=validate();const link=document.createElement('a');const url=URL.createObjectURL(new Blob([bytes],{type:'application/json'}));link.href=url;link.download='synthetic-case.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);error.value=''}catch(e){error.value=e instanceof Error?e.message:'无法导出'}}
async function readReport(e:Event){const input=e.target as HTMLInputElement,file=input.files?.[0];input.value='';if(!file||!attested.value)return;const token=++epoch;report.value=null;error.value='';try{if(file.size>1000000)throw Error('报告超过1 MB');const bytes=validate();if(!globalThis.crypto?.subtle)throw Error('需要 HTTPS 或可信 localhost 才能核对文件指纹');const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(b=>b.toString(16).padStart(2,'0')).join('');const value=JSON.parse(await file.text()) as Report;if(value?.schemaVersion!==1||value.syntheticOnly!==true||value.productionExecution!==false||value.inputSha256!==digest||!['passed','failed','not_run'].includes(value.assertion)||typeof value.status!=='string')throw Error('报告边界、格式或用例指纹不匹配');if(token===epoch&&attested.value)report.value=value}catch(e){if(token===epoch)error.value=e instanceof Error?e.message:'无法读取报告'}}
function pretty(value:unknown){return value===undefined?'—':JSON.stringify(value,null,2)}
</script>
<style scoped>.explanation{padding:18px;margin-bottom:16px}.explanation h2{font-size:17px;margin:0}.explanation p{line-height:1.7;font-size:13px}.steps{display:flex;gap:12px;flex-wrap:wrap}.steps span{padding:8px 12px;background:#eef5fc;border-radius:6px;font-size:13px}.fixture{border:1px solid var(--dc-border,#dae5f0);padding:12px;border-radius:8px;margin:12px 0}.fixture .heading .el-input{max-width:240px}.table-scroll{overflow:auto;margin:12px 0}.data-table{border-collapse:collapse;width:100%;font-size:12px}.data-table th,.data-table td{border:1px solid #dce5f0;padding:7px;text-align:left;min-width:94px}.data-table th{background:#f2f6fb}.data-table .el-select{margin-top:5px}.panel h3{font-size:15px}.panel .field label{margin-bottom:5px}.workbench{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:18px 0}.panel{padding:20px;min-width:0}.heading,.actions,.metrics{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.panel h2{margin:0 0 14px}.panel p,.notice{font-size:13px;color:var(--dc-text-2);line-height:1.7}.panel label{display:block;margin:12px 0}.panel pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--dc-bg,#f5f7fa);padding:12px;border-radius:6px;font-size:12px;max-height:280px;overflow:auto}.actions{margin-top:12px}.metrics{margin:16px 0}.metrics div{display:grid;gap:5px}.metrics small{color:var(--dc-text-2)}.panel .error{color:#c0392b}@media(max-width:900px){.workbench{grid-template-columns:1fr}}</style>
