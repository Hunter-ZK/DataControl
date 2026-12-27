import type {
  AgentActivity,
  AgentModelMode,
  AgentClarification,
  AgentEvidence,
  AgentValidation,
  AgentValidationState,
} from '@/api/client'

export type AgentMessage = {
  role: 'user' | 'assistant'
  text: string
  summary?: string | null
  durationMs?: number
  toolCallCount?: number
  sql?: string | null
  validation?: AgentValidation | null
  validationState?: AgentValidationState
  events?: AgentActivity[]
  evidence?: AgentEvidence
  clarification?: AgentClarification | null
  clarificationResolved?: boolean
  clarificationSelection?: string[]
}

export type ContextAsset = {
  assetId: string
  period?: string
  asOf?: string
  versionId?: string
  tableName: string
  bizName?: string | null
}

export type AgentConversation = {
  id: string
  serverId?: string | null
  title: string
  sessionId: string | null
  modelMode: AgentModelMode
  taskTier?: 'standard' | 'multi' | 'quick'
  createdAt: number
  updatedAt: number
  pinned: boolean
  messages: AgentMessage[]
  contextAsset?: ContextAsset | null
}

export type ConversationGroup = {
  label: string
  items: AgentConversation[]
}

export type ProcessStep = {
  callId: string
  tool: string
  label: string
  status: 'done' | 'error' | 'running' | 'unknown'
}
