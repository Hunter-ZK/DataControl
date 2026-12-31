import axios, { type AxiosRequestConfig } from 'axios'

// The marker indicates a browser session, not a credential. Old real browser
// bearer values are discarded on upgrade; fixture tokens remain test-compatible.
const COOKIE_MARKER = 'cookie-session'
const ADMIN_SURFACE = import.meta.env.VITE_DATACONTROL_SURFACE === 'admin'
if (!ADMIN_SURFACE && typeof localStorage !== 'undefined' && localStorage.getItem('datacontrol_token')?.startsWith('dc_session_')) {
  localStorage.removeItem('datacontrol_token')
  localStorage.removeItem('datacontrol_user')
}
function legacyBearer(): string | null {
  if (ADMIN_SURFACE) return null
  const token = localStorage.getItem('datacontrol_token')
  return token && token !== COOKIE_MARKER ? token : null
}

const http = axios.create({
  baseURL: '/api/v1',
  timeout: 120000,
  paramsSerializer: { indexes: null },
})

http.interceptors.request.use((config) => {
  const token = legacyBearer()
  if (ADMIN_SURFACE && config.url === '/search') config.url = '/admin/asset-search'
  if (ADMIN_SURFACE && config.url?.startsWith('/auth/')) config.url = '/admin' + config.url
  config.headers['X-DataControl-Client'] = 'browser'
  // Browser login must never send a credential left by a previous version.
  if (token && !String(config.url || '').endsWith('/auth/login')) config.headers.Authorization = `Bearer ${token}`
  return config
})

// Expired local credentials must not leave the UI silently displaying stale data.
http.interceptors.response.use(response => response, error => {
  if (error.response?.status === 401 && !String(error.config?.url || '').endsWith('/auth/login')) {
    if (!ADMIN_SURFACE) {
      localStorage.removeItem('datacontrol_token')
      localStorage.removeItem('datacontrol_user')
    }
    if (typeof window !== 'undefined' && window.location.pathname !== '/login' && !(ADMIN_SURFACE && String(error.config?.url || '').endsWith('/admin/auth/me'))) {
      const redirect = window.location.pathname + window.location.search
      window.location.assign('/login?redirect=' + encodeURIComponent(redirect))
    }
  }
  return Promise.reject(error)
})

async function get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const response = await http.get<{ code: string; data: T }>(url, config)
  return response.data.data
}

async function post<T>(url: string, body?: unknown): Promise<T> {
  const response = await http.post<{ code: string; data: T }>(url, body)
  return response.data.data
}

async function remove<T>(url: string): Promise<T> {
  const response = await http.delete<{ code: string; data: T }>(url)
  return response.data.data
}

export interface DatasetBrief {
  grain?:string;bizDefinition?:string
  assetId: string
  tableName: string
  bizName: string
  layerCode: string
  workspaceCode?: string | null
  catalogCode: string
  status: string
  isCommon?: boolean
  techOwner?: string | null
  updateFreq?: string | null
  dataUpdatedAt?: string | null
}

export interface DatasetPage {
  layerCounts?:Record<string,number>
  total: number
  offset: number
  limit: number
  items: DatasetBrief[]
}

export interface SearchItem {
  assetId: string
  assetType: string
  title: string
  technicalName: string
  titleHighlight: string
  technicalNameHighlight: string
  snippet: string
  score: number
  matchReasons?: string[]
  matchedTerms?: string[]
  catalogCode?: string | null
  layerCode?: string | null
  status?: string | null
  parentAssetId?: string | null
}

export interface SearchResponse {
  query: string
  retrievalMode?: 'literal' | 'smart'
  vectorStatus?: string
  total: number
  offset: number
  limit: number
  items: SearchItem[]
  facets: {
    assetTypes: Record<string, number>
    layers: Record<string, number>
    catalogs: Record<string, number>
    statuses: Record<string, number>
  }
}

export interface SearchSuggestion {
  assetId: string
  assetType: string
  title: string
  technicalName: string
}

export interface RelationNode {
  assetId: string
  name: string
  tableName?: string | null
  layerCode?: string | null
  catalogCode?: string | null
  status?: string | null
  isCenter?: boolean
  level?: number
  datasetId?: string
  datasetName?: string
  columnName?: string
  dataType?: string
}

export interface RelationEdge {
  id: number
  source: string
  target: string
  taskName?: string | null
  evidence: string
  transformation?: string | null
  relationType?: string
  sourceDatasetId?: string
  targetDatasetId?: string
}

export interface RelationGraph {
  centerAssetId: string
  centerDatasetId?: string
  depth: number
  direction: string
  truncated: boolean
  nodes: RelationNode[]
  edges: RelationEdge[]
  impactCount?: number
  impactByLayer?: Record<string, number>
}

export interface TableFieldLineage {
  datasetId: string
  nodes: RelationNode[]
  edges: RelationEdge[]
}

export interface SemanticDimension {
  name: string
  label: string
  dataType?: string | null
  codeTableNo?: string | null
  standardNo?: string | null
}

export interface SemanticMetric {
  assetId: string
  metricCode: string
  name: string
  aliases: string[]
  definition?: string | null
  metricKind: string
  aggregation: string
  measureColumn: string
  formula?: string | null
  numeratorMetricCode?: string | null
  denominatorMetricCode?: string | null
  source: {
    assetId: string
    name: string
    tableName?: string | null
    layerCode?: string | null
  }
  time: {
    field: string
    grain?: string | null
    additivity: string
    latestStrategy: string
  }
  validDimensions: SemanticDimension[]
  mandatoryFilters: Array<Record<string, unknown>>
  statSystemCode?: string | null
  caliber?: string | null
  semanticNotes?: string | null
  status: string
  researchPolicy: 'internal_only'
}

export type AgentModelMode = 'deepseek' | 'free-test' | 'local-deepseek'

export interface ServerAgentConversation {
  id: string
  serverId?: string | null
  title: string
  sessionId: string | null
  modelMode: AgentModelMode
  taskTier?: 'standard' | 'multi' | 'quick'
  pinned: boolean
  createdAt: number
  updatedAt: number
  messages: Array<Record<string, unknown>>
  contextAsset?: Record<string, unknown> | null
  lastRunStatus?: string | null
}

export interface BoundAssetRef {
  type: 'TABLE'
  id: string
  period?: string
  asOf?: string
  versionId?: string
}

export interface AgentStatus {
  metadataOnly?: boolean
  modelMode?: AgentModelMode
  ready: boolean
  mode: string
  source: string
  gatewayUrl: string
  provider: string
  model: string
  sourceMigrated: boolean
  sessionBridgeImplemented: boolean
  integrated: boolean
  realModelAccepted: boolean
  serviceReachable: boolean
  nextGate?: string | null
  reason?: string | null
  sqlExecutionEnabled: boolean
  hiddenReasoningExposed: boolean
}

export type AgentStreamEvent =
  | { type: 'started'; runId: string }
  | { type: 'heartbeat'; runId: string; elapsedMs: number }
  | { type: 'activity'; event: AgentActivity }
  | { type: 'result'; result: AgentResult }
  | { type: 'cancelled' }
  | { type: 'error'; message: string; code?: string; reason?: string }

export class AgentStreamFailureError extends Error {
  readonly code: string
  readonly reason: string

  constructor(message: string, code = 'GATEWAY_FAILURE', reason = 'failed') {
    super(message)
    this.name = 'AgentStreamFailureError'
    this.code = code
    this.reason = reason
  }
}

export class AgentTurnCancelledError extends Error {
  constructor() {
    super('Agent run cancelled')
    this.name = 'AgentTurnCancelledError'
  }
}

/** Fetch the actual newline-delimited Agent stream; no simulated progress. */
export async function streamAgentTurn(
  question: string,
  _sessionId: string | null,
  runId: string,
  onEvent: (event: AgentStreamEvent) => void,
  signal: AbortSignal,
  modelMode: AgentModelMode = 'deepseek',
  conversationId: string | null = null,
  displayQuestion: string | null = null,
  taskTier: 'standard' | 'multi' | 'quick' = 'standard',
  publicGatewayConsent = false,
  quickMaxTokens: 128 | 256 | 512 = 256,
  boundAssetRefs: BoundAssetRef[] = [],
): Promise<AgentResult> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json', 'X-DataControl-Client': 'browser' }
  const token = legacyBearer()
  if (token) headers.Authorization = `Bearer ${token}`
  const response = await fetch('/api/v1/agent/query/stream', {
    method: 'POST',
    headers,
    body: JSON.stringify({
      question, runId, modelMode,
      conversationId: conversationId || undefined,
      displayQuestion: displayQuestion || undefined, taskTier,
      publicGatewayConsent, quickMaxTokens,
      boundAssetRefs: boundAssetRefs.length ? boundAssetRefs : undefined,
    }),
    signal,
  })
  if (!response.ok) throw new Error(`Agent streaming request failed (HTTP ${response.status})`)
  if (!response.body) throw new Error('Agent stream is unavailable in this browser')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  let result: AgentResult | null = null
  const parseLine = (line: string) => {
    if (!line.trim()) return
    const event = JSON.parse(line) as AgentStreamEvent
    if (signal.aborted) throw new AgentTurnCancelledError()
    if (event.type === 'activity' && !['tool_call','tool_result'].includes(event.event?.type)) return
    if (!['started', 'heartbeat', 'activity', 'result', 'cancelled', 'error'].includes(event.type)) return
    if ((event.type === 'heartbeat' || event.type === 'started') && event.runId !== runId) return
    if (event.type === 'error') {
      throw new AgentStreamFailureError(event.message, event.code, event.reason)
    }
    if (event.type === 'cancelled') throw new AgentTurnCancelledError()
    if (event.type === 'result') {
      if (result) throw new Error('Unexpected second Agent result')
      result = event.result
    }
    onEvent(event)
  }
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      pending += decoder.decode(value, { stream: true })
      const lines = pending.split('\n')
      pending = lines.pop() || ''
      for (const line of lines) parseLine(line)
    }
    pending += decoder.decode()
    if (pending.trim()) parseLine(pending)
    if (!result) throw new Error('Agent stream ended without a final result')
    return result
  } finally {
    reader.releaseLock()
  }
}

export interface AgentActivity {
  type: string
  phase?: string
  callId?: string
  tool?: string
  status?: string
  input?: unknown
  reason?: string
}

export interface AgentMetricEvidence {
  code?: string | null
  name?: string | null
  sourceEntity?: string | null
  measure?: string | null
  timeField?: string | null
  validDimensions?: string[]
}

export interface AgentDatasetEvidence {
  tableName?: string | null
  name?: string | null
}

export interface AgentEvidence {
  sqlTrust?: {sqlSha256: string; staticValidation: string; sqlSourceCallId?: string; validationCallId?: string; contextId?: string; contextState: string; semanticPlanBound: boolean; businessRulesValidated: boolean; finalTextMismatch: boolean; laterDraftNotSelected: boolean; status: string; executionPerformed: boolean} | null
  taskContext?: { contextId?: string; status: string; sourceCallId?: string; tableCount: number; metricCount: number; lineageCount: number; sqlExampleState?: string; sqlExamples?: Array<{sqlCode: string; version: number; title: string; verifiedAt?: string; truncated?: boolean}>; businessRuleState?: string; businessRules?: Array<{ruleCode: string; version: number; name: string; matchBasis: string; sourceRef?: string}>; blockingGaps: Array<{code: string; subject?: string; message: string}> } | null
  assets?: Array<{ assetId: string; assetType: string; title: string; technicalName?: string; sourceCallId?: string }>
  metrics?: AgentMetricEvidence[]
  datasets?: AgentDatasetEvidence[]
  dimensions?: string[]
  period?: { label: string; resolved: string } | null
  caliber?: string | null
  warnings?: string[]
}

export interface AgentClarificationOption {
  id: string
  label: string
  description: string
  value: string
  metadata?: Record<string, unknown> | null
}

export interface AgentClarification {
  id: string
  question: string
  selection_mode: 'single' | 'multiple'
  options: AgentClarificationOption[]
  allow_custom_input?: boolean
}

export type AgentValidationState = 'passed' | 'failed' | 'not_validated' | 'not_applicable' | 'unknown'
export type AgentSqlOperation = 'query' | 'dml' | 'ddl' | 'access_control' | 'unknown'
export type AgentSqlRiskLevel = 'low' | 'medium' | 'high' | 'critical'

export interface AgentValidationIssue {
  code: string
  severity: 'error' | 'warning' | 'info'
  message: string
  suggestion?: string | null
  metadata?: Record<string, unknown> | null
  action?: string
  blocking?: boolean
  auto_fixable?: boolean
}

export interface AgentValidation {
  valid: boolean
  dialect?: string
  issues?: AgentValidationIssue[]
  normalized_sql?: string | null
  statement_type?: string | null
  operation?: AgentSqlOperation
  risk_level?: AgentSqlRiskLevel
  execution_allowed?: boolean
}

export interface AgentResult {
  durationMs?: number
  toolCallCount?: number
  sessionId?: string | null
  answer: string
  summary?: string | null
  stopReason?: string | null
  events?: AgentActivity[]
  sql?: string | null
  validation?: AgentValidation | null
  validationState?: AgentValidationState
  sqlSourceCallId?: string | null
  validationCallId?: string | null
  clarification?: AgentClarification | null
  researchPolicy?: 'internal_only'
  evidence?: AgentEvidence
  sqlExecuted: boolean
  hiddenReasoningExposed: boolean
}

const api = { get, post, delete: remove }
export default api

export const assetApi = {
  overview: () => get<Record<string, unknown>>('/home/overview'),
  catalogs: () => get<unknown[]>('/catalogs'),
  tables: (params?: Record<string, unknown>) => get<unknown[]>('/tables', { params }),
  tablePage: (params?: Record<string, unknown>) => get<DatasetPage>('/tables/page', { params }),
  table: (id: string) => get<Record<string, any>>(`/tables/${id}`),
  columns: (params?: Record<string, unknown>) => get<unknown[]>('/columns', { params }),
  completeColumns: (id: string) => get<{ assetId: string; total: number; complete: boolean; items: import('@/utils/assetExport').ExportColumn[] }>(
    `/tables/${encodeURIComponent(id)}/columns/complete`),
  references: (kind: string, id: string, limit = 100) => get<{
    assetId: string; total?: number; status: string;
    references: Array<{ assetId: string; assetType: string; title: string; technicalName?: string }>
  }>('/agent-assets/references', { params: { asset_type: kind, asset_id: id, limit } }),
  search: (q: string, params?: Record<string, unknown>) =>
    get<SearchResponse>('/search', { params: { q, ...params } }),
  suggest: (q: string, limit = 8) =>
    get<SearchSuggestion[]>('/search/suggest', { params: { q, limit } }),
  tags: (id: string) => get<unknown[]>(`/tables/${id}/tags`),
  changes: (id: string) => get<unknown[]>(`/tables/${id}/changes`),
  commonSql: (id: string) => get<unknown[]>(`/tables/${id}/common-sql`),
  relations: (id: string) => get<unknown>(`/relations/tables/${id}`),
  reference: (endpoint: string, keyword?: string) =>
    get<unknown[]>(endpoint, { params: keyword ? { keyword } : undefined }),
}

export const semanticApi = {
  metric: (code: string) => get<SemanticMetric>(`/semantic/metrics/${code}`),
}

export const relationApi = {
  graph: (id: string, params?: Record<string, unknown>) =>
    get<RelationGraph>(`/relations/graph/${id}`, { params }),
  columnGraph: (id: string, params?: Record<string, unknown>) =>
    get<RelationGraph>(`/relations/columns/${id}`, { params }),
  tableFields: (id: string) => get<TableFieldLineage>(`/relations/fields/table/${id}`),
  impact: (id: string, params?: Record<string, unknown>) =>
    get<RelationGraph>(`/relations/impact/${id}`, { params }),
  path: (source: string, target: string, maxDepth = 8) =>
    get<any>('/relations/path', { params: { source, target, max_depth: maxDepth } }),
}

export const namingApi = {
  importFile: async (file: File): Promise<{headers:string[];items:Array<Record<string,string>>;count:number}> => {
    const form=new FormData();form.append('file',file)
    const token=legacyBearer()
    const response=await fetch('/api/v1/workbench/naming/import',{
      method:'POST',headers:{'X-DataControl-Client':'browser',...(token?{Authorization:'Bearer '+token}:{})},body:form,
    })
    if(!response.ok)throw Error('import failed: HTTP '+response.status)
    return (await response.json()).data
  },
  suggest: (names: string[], maxLength: number) => post<{items:import('@/utils/namingReview').NamingSuggestion[];engine:string;notice:string}>(
    '/workbench/naming/suggest',{names,maxLength}),
  listRuns: () => get<Array<{id:string;title:string;count:number;createdAt:string}>>('/workbench/naming/runs'),
  saveRun: (title:string,payload:Record<string,unknown>) => post<{id:string;title:string;count:number}>('/workbench/naming/runs',{title,payload}),
  deleteRun: (id:string) => remove('/workbench/naming/runs/'+encodeURIComponent(id)),
  savedExcel: async (id:string):Promise<Blob> => {
    const token=legacyBearer()
    const response=await fetch('/api/v1/workbench/naming/runs/'+encodeURIComponent(id)+'/download',{
      headers:token?{Authorization:'Bearer '+token}:{},
    })
    if(!response.ok)throw Error('download failed')
    return response.blob()
  },
  exportExcel: async (payload: Record<string,unknown>): Promise<Blob> => {
    const token=legacyBearer()
    const response=await fetch('/api/v1/workbench/naming/export',{
      method:'POST',headers:{'Content-Type':'application/json','X-DataControl-Client':'browser',...(token?{Authorization:'Bearer '+token}:{})},
      body:JSON.stringify(payload),
    })
    if(!response.ok)throw Error('export failed: HTTP '+response.status)
    return response.blob()
  },
}

export const agentApi = {
  conversations: () => get<ServerAgentConversation[]>('/agent/conversations'),
  createConversation: (title: string, modelMode: AgentModelMode,
    contextAsset?: Record<string, unknown> | null, taskTier: 'standard' | 'multi' | 'quick' = 'standard') =>
    post<ServerAgentConversation>('/agent/conversations', { title, modelMode, contextAsset, taskTier }),
  importConversations: (conversations: Array<Record<string, unknown>>) =>
    post<ServerAgentConversation[]>('/agent/conversations/import', { conversations }),
  editConversation: (id: string, data: { title?: string; pinned?: boolean }) =>
    http.patch<{ code: string; data: ServerAgentConversation }>(`/agent/conversations/${id}`, data).then(r => r.data.data),
  deleteConversation: (id: string) => remove<{ deleted: boolean }>(`/agent/conversations/${id}`),
  runStatus: (runId: string) => get<{ status: string; runId: string; modelMode: AgentModelMode }>(`/agent/runs/${runId}`),
  status: (modelMode: AgentModelMode = 'deepseek',
    taskTier: 'standard' | 'multi' | 'quick' = 'standard') =>
    get<AgentStatus>('/agent/status', { params: { modelMode, taskTier } }),
  query: (question: string, sessionId?: string | null, modelMode: AgentModelMode = 'deepseek') =>
    post<AgentResult>('/agent/query', {
      question, sessionId: sessionId || undefined, modelMode,
      publicGatewayConsent: modelMode === 'free-test',
    }),
  stream: streamAgentTurn,
  cancel: (runId: string) => post<{ cancelled: boolean }>(`/agent/query/${runId}/cancel`),
}

export interface AdminAgentRun {
  runId: string
  conversationId: string
  conversationTitle: string
  userId: number
  displayQuestion: string
  status: string
  modelMode: AgentModelMode
  taskTier: 'standard' | 'multi' | 'quick'
  createdAt: string | null
  finishedAt: string | null
  durationMs: number | null
  debugEventCount: number
  toolCallCount: number
  debugCaptureAvailable: boolean
  error?: string | null
}

export interface AdminAgentDebugEvent {
  sequence: number
  eventType: string
  source?: string | null
  createdAt: string | null
  payload: unknown
}

export interface AdminAgentRunDetail {
  run: {
    runId: string
    conversationId: string
    conversationTitle?: string | null
    userId?: number | null
    displayQuestion: string
    promptSentToHarness: string
    status: string
    modelMode: AgentModelMode
    taskTier: 'standard' | 'multi' | 'quick'
    createdAt: string | null
    finishedAt: string | null
    durationMs: number | null
    error?: string | null
    result?: Record<string, unknown> | null
  }
  debugCaptureAvailable: boolean
  debugEvents: AdminAgentDebugEvent[]
  toolEvents: Array<Record<string, unknown>>
  limitations: string[]
}

export interface AdminAgentConfigFile {
  id: string
  label: string
  kind: string
  path: string
  exists: boolean
  activeForRequest: boolean
  sha256?: string | null
  bytes: number
  content: string
  truncated: boolean
}

export interface AdminAgentConfig {
  captureEnabled: boolean
  modelMode: AgentModelMode
  taskTier: 'standard' | 'multi' | 'quick'
  profile: string
  profileDir: string
  provider: string
  model: string
  timeoutSeconds: number
  apiKeyPresent: boolean
  sqlExecutionEnabled: boolean
  hiddenReasoningCaptured: boolean
  files: AdminAgentConfigFile[]
  limitations: string[]
}

export interface AdminMetadataOverview {
  counts: Record<string, number>
  quality: Record<string, number>
}

export interface RuleLink { assetType: string; assetId: string }
export interface BusinessRule {
  id: number; ruleCode: string; ruleName: string; ruleType: string; version: number; rowRevision?: number
  content: string; keywords: string; scope: string; sourceRef: string | null; ownerDept: string | null
  status: string; links: RuleLink[]; reviewNote: string | null
  reviewedBy: number | null; publishedBy: number | null; publishedAt: string | null
}
export interface RuleInput {
  rule_name: string; rule_type: string; content: string; keywords: string; scope_desc: string
  source_ref: string; owner_dept: string; links: Array<{asset_type: string; asset_id: string}>
}
const rulePath = (code: string) => '/admin/business-rules/' + encodeURIComponent(code)
export const businessRuleApi = {
  list: (params: Record<string, unknown>) => get<{items: BusinessRule[]; total: number}>('/admin/business-rules', {params}),
  detail: (code: string) => get<{latestVersion: number; versions: BusinessRule[]}>(rulePath(code)),
  create: (body: RuleInput & {rule_code: string}) => post<BusinessRule>('/admin/business-rules', body),
  draft: (code: string) => post<BusinessRule>(rulePath(code) + '/draft'),
  save: async (code: string, body: RuleInput & {expected_version: number; expected_row_revision?: number}) =>
    (await http.put<{code: string; data: BusinessRule}>(rulePath(code) + '/draft', body)).data.data,
  submit: (code: string, version: number, revision?: number) => post<BusinessRule>(rulePath(code) + '/submit-review', {expected_version: version, expected_row_revision: revision}),
  review: (code: string, version: number, decision: 'APPROVE' | 'REJECT', note: string, revision?: number) =>
    post<BusinessRule>(rulePath(code) + '/review', {expected_version: version, expected_row_revision: revision, decision, review_note: note}),
  publish: (code: string, version: number, revision?: number) => post<BusinessRule>(rulePath(code) + '/publish', {expected_version: version, expected_row_revision: revision}),
}

export interface SqlExample {
  sqlCode:string; title:string; question:string; sqlText:string; dialect:string; description:string
  status:string; reviewStatus:string; version:number; rowRevision?:number; reviewedAt:string|null; reviewNote:string|null
  tables:string[]; datasetIds:string[]; metricCodes:string[]
}
export interface SqlExampleInput {title:string; question:string; sql_text:string; dialect:string; description:string; metric_codes:string[]}
export const sqlExampleApi = {
  sources:(q:string,offset=0)=>get<{tableName:string;bizName:string}[]>('/admin/sql-examples/sources',{params:{q,offset}}),
  check:(body:SqlExampleInput)=>post<{tables:string[];executionPerformed:boolean}>('/admin/sql-examples/check',body),
  list:(q:string,offset:number)=>get<{items:SqlExample[];total:number}>('/admin/sql-examples',{params:{q,offset,limit:50}}),
  create:(body:SqlExampleInput & {sql_code:string})=>post<SqlExample>('/admin/sql-examples',body),
  save:async(code:string,body:SqlExampleInput & {expected_version:number; expected_row_revision?:number})=>(await http.put<{code:string;data:SqlExample}>('/admin/sql-examples/'+encodeURIComponent(code),body)).data.data,
  review:(code:string,version:number,decision:'APPROVE'|'REJECT'|'INVALIDATE',note:string,revision?:number)=>post<SqlExample>('/admin/sql-examples/'+encodeURIComponent(code)+'/review',{expected_version:version,expected_row_revision:revision,decision,review_note:note}),
}

export interface AdminAuditEvent { id:number; userId:number|null; action:string; targetType:string|null; targetId:string|null; createdAt:string }
export const adminApi = {
  audit: (limit=100) => get<AdminAuditEvent[]>('/admin/audit', {params:{limit}}),
  metadataOverview: () => get<AdminMetadataOverview>('/admin/metadata/overview'),
  runs: (params?: Record<string, unknown>) => get<AdminAgentRun[]>('/admin/agent/runs', { params }),
  run: (id: string) => get<AdminAgentRunDetail>('/admin/agent/runs/' + encodeURIComponent(id)),
  config: (modelMode: AgentModelMode = 'deepseek', taskTier: 'standard' | 'multi' | 'quick' = 'standard') =>
    get<AdminAgentConfig>('/admin/agent/config', { params: { modelMode, taskTier } }),
}

export const authApi = {
  login: async (username: string, password: string) => {
    if (!ADMIN_SURFACE) {
      localStorage.removeItem('datacontrol_token')
      localStorage.removeItem('datacontrol_user')
    }
    const data = await post<any>('/auth/login', { username: username.trim(), password, transport: 'cookie' })
    if (!data?.user) throw new Error('LOGIN_RESPONSE_INVALID')
    // Confirm that the cookie really reached the backend before reporting success.
    let identity
    try { identity = await get<any>('/auth/me') }
    catch (error) {
      if (axios.isAxiosError(error) && error.response?.status === 401) throw new Error('LOGIN_SESSION_MISSING')
      throw error
    }
    if (!identity || identity.id !== data.user.id) throw new Error('LOGIN_SESSION_MISSING')
    return { ...data, user: identity }
  },
  me: () => get<any>('/auth/me'),
  logout: () => post('/auth/logout'),
  changePassword: (currentPassword:string,newPassword:string) => post('/auth/password',{currentPassword,newPassword}),
}

export const activityApi = {
  favorites: () => get<any[]>('/activity/favorites'),
  addFavorite: (assetType: string, assetId: string) => post('/activity/favorites', {assetType, assetId}),
  removeFavorite: (assetType: string, assetId: string) => remove('/activity/favorites/' + encodeURIComponent(assetType) + '/' + encodeURIComponent(assetId)),
  recent: () => get<any[]>('/activity/recent-views'),
  history: () => get<any[]>('/activity/search-history'),
  recordSearch: (keyword: string) => post('/activity/search-history', { keyword }),
  recordView: (assetId: string) => post('/activity/views', { assetType: 'TABLE', assetId }),
}


export type BusinessTaskStatus = 'queued' | 'running' | 'waiting_input' | 'waiting_review' | 'completed' | 'failed' | 'cancelled'
export type BusinessTaskType = 'general' | 'extraction'
export interface BusinessTaskPackage {
  planId: string; planRevision: number; lastStage?: string
  sections: Array<{stage: string; sha256: string; result: {answer?: string; evidence?: unknown}}>
  validation: {complete: boolean; issues: string[]; businessCorrectness: string; productionExecution: false}
}
export type BusinessTaskDecision = 'clarify' | 'revise' | 'approve' | 'cancel'
export interface BusinessTask {
  id: string; question: string; status: BusinessTaskStatus; version: number
  attempt: number; maxAttempts: number; createdAt: string; updatedAt: string
  taskType: BusinessTaskType; planRevision: number
  plan?: {id: string; stages: Array<{id: string; title: string; dependsOn: string[]; status: 'saved' | 'pending'; attempt?: number|null; sha256?: string|null; result?: {answer?: string; evidence?: unknown}|null}>}
  error?: string | null; productionExecution: false
  artifacts?: Array<{id: string; attempt: number; sha256: string; result: {answer?: string; sql?: string; validationState?: string; evidence?: unknown; clarification?: unknown; deliverable?: BusinessTaskPackage}}>
  decisions?: Array<{kind: BusinessTaskDecision; note: string; artifactId?: string | null; taskVersion: number}>
}
export const businessTaskApi = {
  list: () => get<BusinessTask[]>('/agent/tasks'),
  detail: (id: string) => get<BusinessTask>('/agent/tasks/' + encodeURIComponent(id)),
  create: (requestKey: string, question: string, taskType: BusinessTaskType = 'general') => post<BusinessTask>('/agent/tasks', {requestKey, question, taskType}),
  decide: (id: string, version: number, kind: BusinessTaskDecision, note: string, artifactId?: string) =>
    post<BusinessTask>('/agent/tasks/' + encodeURIComponent(id) + '/decisions', {version, kind, note, artifactId}),
}

export interface OrganizationContext {enabled:boolean;contracts?:boolean;platform:boolean;tenants:{id:string;name:string;status:string}[];customPermissions?:string[]}
export interface OrganizationAudit {id:number;actorId:number;action:string;objectId:string;createdAt:string}
export interface OrganizationDetail {
  id:string;name:string;
  departments:{id:string;name:string}[];
  users:{id:number;username:string;displayName:string;status:string;mustChangePassword:boolean}[];
  roles:{code:string;name:string;kind:string;permissions:string[]}[];
  bindings:{id:string;userId:number;roleCode:string;departmentId:string|null}[];
  assetScopes:{datasetId:string;departmentId:string}[];
}
const orgPath = (id:string) => '/admin/organization/tenants/'+encodeURIComponent(id)
export const organizationApi = {
  context:()=>get<OrganizationContext>('/admin/organization/context'),
  detail:(id:string)=>get<OrganizationDetail>(orgPath(id)),
  createTenant:(name:string)=>post<{id:string}>('/admin/organization/tenants',{name}),
  tenantStatus:(id:string,status:string)=>post(orgPath(id)+'/status',{status}),
  audit:(id:string)=>get<OrganizationAudit[]>(orgPath(id)+'/audit'),
  createDepartment:(id:string,name:string)=>post(orgPath(id)+'/departments',{name}),
  renameDepartment:async(id:string,departmentId:string,name:string)=>(await http.put(orgPath(id)+'/departments/'+encodeURIComponent(departmentId),{name})).data,
  createUser:(id:string,body:{username:string;displayName:string;password:string})=>post(orgPath(id)+'/users',body),
  setStatus:(id:string,userId:number,status:string)=>post(orgPath(id)+'/users/'+userId+'/status',{status}),
  editUser:async(id:string,userId:number,displayName:string)=>(await http.put(orgPath(id)+'/users/'+userId,{displayName})).data,
  resetPassword:(id:string,userId:number,password:string)=>post(orgPath(id)+'/users/'+userId+'/password',{password}),
  revoke:(id:string,userId:number)=>post(orgPath(id)+'/users/'+userId+'/revoke'),
  createRole:(id:string,body:{code:string;name:string;permissions:string[]})=>post(orgPath(id)+'/roles',body),
  updateRole:async(id:string,code:string,body:{name:string;permissions:string[]})=>(await http.put(orgPath(id)+'/roles/'+encodeURIComponent(code),body)).data,
  deleteRole:(id:string,code:string)=>remove(orgPath(id)+'/roles/'+encodeURIComponent(code)),
  bind:(id:string,body:{userId:number;roleCode:string;departmentId:string|null})=>post(orgPath(id)+'/bindings',body),
  unbind:(id:string,bindingId:string)=>remove(orgPath(id)+'/bindings/'+encodeURIComponent(bindingId)),
  assign:(id:string,body:{datasetId:string;departmentId:string})=>post(orgPath(id)+'/asset-scopes',body),
}
export interface ScopedCatalogIndex {
  data: { code: string; name: string; description: string; total: number }[]
  layers: { code: string; total: number }[]
  datasets: number
  fields: number
}
export interface Inventory {
  office?:string; business?:string; shared?:boolean|null; objectType?:string; updateMode?:string
  batch?:string; asOf?:string; status?:string
}
export interface FieldInfo {
  collection?:string; validation?:string; notes?:string; status?:string; formula?:string; pseudocode?:string
  additive?:string; aggregation?:'sum'|'weighted'|'distinct'|'count'|null; weight?:string|null; groupBy?:string|null
  partitionValues?:string[]
}
export interface ScopedDataset {
  fieldCount?:number; grain?:string; updateFreq?:string; dataUpdatedAt?:string; catalogName?:string
  catalogCode?: string
  workspaceCode?: string
  assetId: string
  tableName: string
  bizName: string
  description: string | null
  layerCode: string
  status: string
  matchReason?: 'table' | 'column' | 'both' | null
  previewFields?: { assetId?:string; fieldKind?:FieldKind; reason?:'matched'|'diff'|'key'; columnName:string; cnName?:string|null; dataType?:string|null }[]
  matchedFields?: { assetId: string; columnName: string; cnName: string | null }[]
}
interface ScopedPage { data: ScopedDataset[]; total?: number; nextOffset?: number | null }
export type FieldKind = 'dimension'|'measure'|'identifier'|'time'|'attribute'|'technical'|'code'|'business'|'unknown'
export interface QueryProfile {
  inventory?:Inventory|null
  state:'approved'|'demo'|'stale'|'withdrawn'|'missing'
  version?: number|null; validFrom?:string|null; validTo?:string|null
  partitionState?:'ordered'|'none'|'unknown'|null; requiredPartition?:boolean|null
  partitionDayOffset?:number|null; snapshotCycle?:string|null
}
export interface ScopedColumn {
  fieldInfo?:FieldInfo; dimensions?:{datasetId?:string;table:string;label:string;column:string}[]
  fieldKind?:FieldKind; businessRole?:string|null; businessKey?:boolean; isBusinessDate?:boolean
  partitionOrder?:number|null; dateFormat?:string|null; snapshotMeasure?:boolean
  assetId:string; columnName:string; cnName:string|null; dataType:string; description:string|null; ordinalNo:number
  isPrimaryKey?: boolean | null
  bizDefinition?:string; unit?:string; standardNo?:string; codeTableNo?:string; codeValues?:{value:string;name:string;description?:string}[]
}
export interface ScopedFieldEnd {id:string;datasetId:string;table:string;column:string}
export interface ScopedFieldLink {source:ScopedFieldEnd;target:ScopedFieldEnd;evidence:string;relationType?:'DIRECT'|'DERIVED'|'UNKNOWN'}
export interface ScopedDatasetDetail extends ScopedDataset {
  techOwner?:string|null; bizOwner?:string|null; isCommon?:boolean|null
  queryProfile?:QueryProfile
  columns:ScopedColumn[];tags?:{code:string;name:string}[];changes?:Record<string,unknown>[];changesTruncated?:boolean
  fieldLinks?:ScopedFieldLink[];fieldLinksTruncated?:boolean
  favorited?:boolean; bizDefinition?:string; grain?:string
  statCaliber?:string|null; dataSourceDesc?:string|null; scheduleDesc?:string|null
}
export interface ScopedLineage {source:string;sourceName:string;sourceTable:string;target:string;targetName:string;targetTable:string;evidence:string;fieldOnly?:boolean}
export interface ScopedLineageNode {
  assetId:string; bizName:string; tableName:string; layerCode:string
  columns:Pick<ScopedColumn,'assetId'|'columnName'|'cnName'|'dataType'|'ordinalNo'|'isPrimaryKey'>[]
}
export interface ScopedLineagePage {
  rows:ScopedLineage[]; nextOffset:number|null; nodes?:ScopedLineageNode[]
  fieldLinks?:ScopedFieldLink[]; fieldLinksTruncated?:boolean
}
async function assetSection<T>(id:string,section:'lineage'|'rules',offset:number) {
  const {data}=await http.get<{data:T[];nextOffset?:number|null}>(
    '/scoped/datasets/'+encodeURIComponent(id)+'/'+section,offset?{params:{offset}}:undefined)
  return {rows:data.data,nextOffset:data.nextOffset??null}
}
export const scopedAssetApi = {
  favorites:()=>get<ScopedDataset[]>('/scoped/favorites'),
  favorite:async(id:string,enabled:boolean)=>(await http.put('/scoped/datasets/'+encodeURIComponent(id)+'/favorite',null,{params:{enabled}})).data.data.favorited as boolean,
  catalogs: async ()=>(await http.get<ScopedCatalogIndex>('/scoped/catalogs')).data,
  permissions:()=>get<{tenantId:string;departmentNames?:Record<string,string>;grants:{departmentId:string|null;permission:string;implemented:boolean}[]}>('/scoped/permissions'),
  list: async (q: string, offset: number) => {
    const { data } = await http.get<ScopedPage>('/scoped/datasets', { params: { q, offset, limit: 50 } })
    // Older Portal responses do not include pagination metadata. An explicit
    // null from the new endpoint always closes the last page, even at 50 rows.
    return {
      rows: data.data, total: data.total,
      nextOffset: data.nextOffset === undefined ? (data.data.length === 50 ? offset + 50 : null) : data.nextOffset,
    }
  },
  detail:(id:string)=>get<ScopedDatasetDetail>('/scoped/datasets/'+encodeURIComponent(id)),
  async lineage(id:string,offset=0,includeFields=false):Promise<ScopedLineagePage>{
    if(!includeFields)return assetSection<ScopedLineage>(id,'lineage',offset)
    const { data } = await http.get<Omit<ScopedLineagePage,'rows'> & {data:ScopedLineage[]}>(
      '/scoped/datasets/'+encodeURIComponent(id)+'/lineage',{params:{includeFields:true,offset}})
    return {rows:data.data,nextOffset:data.nextOffset??null,nodes:data.nodes,
      fieldLinks:data.fieldLinks,fieldLinksTruncated:data.fieldLinksTruncated}
  },
}


export interface ScopedKnowledgeRule {
  id:string; departmentId:string; datasetId:string; code:string; version:number; revision:number
  name:string; content:string; status:string; authorId:number; reviewerId:number|null; publisherId:number|null
  reviewNote:string|null; updatedAt:string
}
export interface ScopedKnowledgeDepartment {id:string;name:string;actions:string[]}
export interface ScopedPublishedRule {code:string;version:number;name:string;content:string}
const knowledgeBase='/admin/organization/knowledge'
export const scopedKnowledgeApi = {
  context:()=>get<{userId:number;metricsEnabled?:boolean;departments:ScopedKnowledgeDepartment[]}>(knowledgeBase+'/context'),
  assets:(departmentId:string,q:string,offset:number)=>get<{id:string;name:string;tableName:string}[]>(knowledgeBase+'/assets',{params:{departmentId,q,offset}}),
  rules:(departmentId:string,offset:number)=>get<ScopedKnowledgeRule[]>(knowledgeBase+'/rules',{params:{departmentId,offset}}),
  create:(body:{departmentId:string;datasetId:string;code:string;name:string;content:string})=>post<ScopedKnowledgeRule>(knowledgeBase+'/rules',body),
  edit:async(id:string,body:{revision:number;name:string;content:string})=>(await http.put<{data:ScopedKnowledgeRule}>(knowledgeBase+'/rules/'+encodeURIComponent(id),body)).data.data,
  transition:(id:string,revision:number,action:string,note:string)=>post<ScopedKnowledgeRule>(knowledgeBase+'/rules/'+encodeURIComponent(id)+'/transition',{revision,action,note}),
  published:(id:string,offset=0)=>assetSection<ScopedPublishedRule>(id,'rules',offset),
}
export { http }
