import type { AgentActivity, AgentValidation, AgentValidationIssue, AgentValidationState } from '@/api/client'
import type { AgentMessage, ProcessStep } from '@/components/agent/types'

export function validationState(item: AgentMessage): AgentValidationState {
  if (item.validationState) return item.validationState
  if (!item.sql) return 'not_applicable'
  if (!item.validation) return 'not_validated'
  return item.validation.valid ? 'passed' : 'failed'
}

export function validationIssues(validation?: AgentValidation | null): AgentValidationIssue[] {
  return validation?.issues || []
}

export function hasAdvisory(validation?: AgentValidation | null) {
  return validationIssues(validation).some((issue) => issue.blocking === false || issue.severity !== 'error')
}

export function validationTone(item: AgentMessage) {
  const state = validationState(item)
  if (state === 'failed') return 'danger'
  if (state === 'not_validated' || state === 'unknown') return 'pending'
  if (state === 'passed' && (hasAdvisory(item.validation) || item.evidence?.sqlTrust?.status === 'review_required')) return 'warning'
  return 'success'
}

export function sqlStatusText(item: AgentMessage) {
  const state = validationState(item)
  if (state === 'failed') return '校验未通过 · 仅生成'
  if (state === 'not_validated') return '尚未校验 · 仅生成'
  if (state === 'unknown') return '校验状态未知 · 仅生成'
  if (state === 'passed' && item.evidence?.sqlTrust?.status === 'review_required') return '静态通过 · 需复核 · 仅生成'
  if (state === 'passed' && hasAdvisory(item.validation)) return '校验通过 · 有提示 · 仅生成'
  return '静态校验通过 · 仅生成'
}

export function validationTitle(item: AgentMessage) {
  const state = validationState(item)
  if (state === 'failed') return 'SQL 静态校验未通过'
  if (state === 'not_validated') return 'SQL 尚未完成静态校验'
  if (state === 'unknown') return 'SQL 校验状态未知'
  if (hasAdvisory(item.validation)) return 'SQL 静态校验通过，但存在提示项'
  return 'SQL 静态校验通过'
}

export function validationDescription(item: AgentMessage) {
  const state = validationState(item)
  if (state === 'failed') return '存在阻断项，当前 SQL 不应作为可信结果直接使用。'
  if (state === 'not_validated') return '仅展示生成结果，不继承其他 SQL 的校验状态。'
  if (state === 'unknown') return '校验结果缺少可判定状态，请重新执行校验。'
  if (hasAdvisory(item.validation)) return '未发现阻断项，但仍需关注下方风险或规范提示。'
  return '未发现阻断项；DataControl 仍不会执行该 SQL。'
}

export function statementLabel(validation?: AgentValidation | null) {
  return validation?.statement_type || {
    query: 'QUERY',
    dml: 'DML',
    ddl: 'DDL',
    access_control: 'ACCESS',
    unknown: 'SQL',
  }[validation?.operation || 'unknown']
}

export function riskLabel(validation?: AgentValidation | null) {
  return {
    low: '低风险',
    medium: '中风险',
    high: '高风险',
    critical: '高危操作',
  }[validation?.risk_level || 'low']
}

export function showRisk(validation?: AgentValidation | null) {
  return !!validation?.risk_level && validation.risk_level !== 'low'
}

export function severityLabel(severity: AgentValidationIssue['severity']) {
  return { error: '阻断', warning: '提示', info: '说明' }[severity]
}

export function displaySql(item: AgentMessage) {
  // New artifacts are fingerprinted from exact tool SQL, not a reformatted copy.
  if (item.evidence?.sqlTrust) return item.sql || ''
  return item.validation?.normalized_sql?.trim() || item.sql || ''
}

export function activityLabel(event: AgentActivity) {
  const labels: Record<string, string> = {
    search_assets: '检索资产',
    get_asset: '读取资产',
    find_references: '查找引用',
    get_lineage_summary: '核对依赖',
    revise_query: '修订 SQL',
    check_naming: '检查命名',
    generate_ddl: '生成建表草案',
    generate_etl: '生成加工草案',
    generate_dq_checks: '生成质量检查草案',
    plan_metric: '规划指标口径',
    build_task_context: '构建业务上下文',
    resolve_metric: '解析指标',
    resolve_code_value: '解析标准码值',
    get_schema: '读取表结构',
    search_tables: '检索数据资产',
    get_semantic_model: '读取指标口径',
    compile_query: '编译语义查询',
    validate_sql: '静态校验 SQL',
    explain_sql: '解析 SQL',
    analyze_sql: '复杂 SQL 结构及血缘分析',
    compare_sql: 'SQL 结构差异比较',
    diagnose_sql: 'SQL 业务风险诊断',
    review_sql: 'SQL 综合静态审查',
    search_verified_sql: '检索可信 SQL',
  }
  return labels[event.tool || ''] || event.tool || 'Agent3 工具'
}

type Status = ProcessStep['status']

export const toolStatusLabel: Record<Status, string> = {
  done: '调用成功', error: '调用失败', running: '调用中', unknown: '结果未确认',
}

function resultStatus(status?: string): Status {
  if (status === 'completed' || status === 'success') return 'done'
  if (status === 'failed' || status === 'error') return 'error'
  return 'unknown'
}

// A successful tool invocation says nothing about the business outcome (e.g.
// validate_sql can run successfully and still reject the proposed query).
export function processSteps(events: AgentActivity[] = [], running = false): ProcessStep[] {
  const calls = new Map<string, ProcessStep>()
  for (const event of events) {
    const { callId, tool = '', type } = event
    if (!callId || (type !== 'tool_call' && type !== 'tool_result')) continue
    const prior = calls.get(callId)
    const status = type === 'tool_call' ? 'running' : resultStatus(event.status)
    if (!prior) {
      // A result without its call can occur in truncated history.
      calls.set(callId, {
        callId, tool, label: activityLabel(event),
        status: status === 'done' ? 'unknown' : status,
      })
    } else if (prior.status === 'error' || status === 'error') {
      prior.status = 'error'
    } else if (tool && tool !== prior.tool) {
      prior.status = 'unknown'
    } else if (type === 'tool_result' && prior.status !== 'unknown') {
      prior.status = status
    }
  }
  const steps = [...calls.values()]
  if (!running) for (const step of steps) {
    if (step.status === 'running') step.status = 'unknown'
  }
  return steps
}

const groups = [
  { id: 'discovery', title: '识别任务与数据依据', tools: ['search_assets', 'search_tables', 'get_asset', 'plan_metric', 'resolve_metric', 'get_semantic_model'] },
  { id: 'context', title: '核对字段和依赖关系', tools: ['build_task_context', 'get_schema', 'find_references', 'get_lineage_summary', 'resolve_code_value', 'search_verified_sql'] },
  { id: 'generation', title: '生成 SQL 或草案', tools: ['compile_query', 'revise_query', 'check_naming', 'generate_ddl', 'generate_etl', 'generate_dq_checks'] },
  { id: 'validation', title: '静态分析与校验', tools: ['validate_sql', 'explain_sql', 'analyze_sql', 'compare_sql', 'diagnose_sql', 'review_sql'] },
  { id: 'other', title: '其他工具', tools: [] },
]

export function journeyStages(steps: ProcessStep[], tier: 'standard' | 'multi') {
  const byGroup = new Map<string, Status[]>()
  for (const step of steps) {
    const id = groups.find(group => group.tools.includes(step.tool))?.id ?? 'other'
    const key = tier === 'standard' && id === 'context' ? 'discovery' : id
    const statuses = byGroup.get(key) ?? []
    statuses.push(step.status)
    byGroup.set(key, statuses)
  }
  return groups.filter(group => (group.id !== 'context' || tier === 'multi')
    && (group.id !== 'other' || byGroup.has('other'))).map(({ id, title }) => {
    const calls = byGroup.get(id) ?? []
    const state: Status | 'idle' = calls.includes('error') ? 'error'
      : calls.includes('unknown') ? 'unknown'
      : calls.includes('running') ? 'running'
      : calls.length ? 'done' : 'idle'
    const description = state === 'idle' ? '尚未收到相关调用记录'
      : state === 'running' ? '正在等待工具返回'
      : state === 'error' ? '存在失败记录，请检查调用详情'
      : state === 'unknown' ? '缺少可确认的调用结果'
      : `已收到 ${calls.length} 次成功调用记录`
    return { id, title, state, description }
  })
}
