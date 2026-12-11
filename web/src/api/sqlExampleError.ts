import axios from 'axios'
const fields:Record<string,string>={sql_code:'案例编码',title:'标题',question:'适用问题',sql_text:'SQL 内容',dialect:'方言',description:'说明',metric_codes:'关联指标',review_note:'审核说明',expected_version:'版本',expected_row_revision:'修订号'}
export function sqlExampleError(e:unknown):string {
  if(!axios.isAxiosError(e))return e instanceof Error?e.message:'操作失败'
  const d=e.response?.data?.detail
  if(Array.isArray(d))return d.map(x=>{
    const key=String(x.loc?.[1]||'')
    const reason=({string_too_short:'内容过短',string_too_long:'内容过长',string_pattern_mismatch:'格式不正确',missing:'必填',too_long:'数量超限',literal_error:'选项无效'} as Record<string,string>)[x.type]||'值不符合要求'
    return (fields[key]||key||'请求参数')+'：'+reason
  }).join('；')
  if(d?.message==='SQL must reference existing, uniquely resolved full table names')return 'SQL 引用了未登记或无法唯一解析的完整表名：'+(d.tables||[]).join('、')+'。请使用下方元数据目录中的完整表名。'
  if(d?.message==='Metric references must exist and belong to an analyzed source')return '关联指标不存在或不属于 SQL 来源表：'+(d.metrics||[]).join('、')
  if(typeof d==='string'&&d.startsWith('SQL static source analysis failed'))return 'SQL 来源静态分析失败：'+d.split(': ').slice(1).join(': ')
  if(typeof d==='string')return d
  return e.response?'请求失败（HTTP '+e.response.status+'）':'无法连接后端服务'
}
