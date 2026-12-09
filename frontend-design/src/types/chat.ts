/** 聊天对话类型 */

export type AnswerMode = 'model' | 'evidence' | 'policy'

export function parseAnswerMode(value: unknown): AnswerMode | undefined {
  return value === 'model' || value === 'evidence' || value === 'policy' ? value : undefined
}

export interface Citation {
  title?: string
  section?: string
  url?: string
  quote?: string
  source_id?: string
  chunk_id?: string
}

/** 从不可信响应中提取可展示的来源字段。 */
export function parseCitations(value: unknown): Citation[] {
  if (!Array.isArray(value)) return []
  return value.flatMap((item): Citation[] => {
    if (!item || typeof item !== 'object') return []
    const entry = item as Record<string, unknown>
    const citation: Citation = {}
    for (const key of ['title', 'section', 'url', 'quote', 'source_id', 'chunk_id'] as const) {
      if (typeof entry[key] === 'string' && entry[key].trim()) citation[key] = entry[key].trim()
    }
    if (Array.isArray(entry.section)) {
      const sections = entry.section.filter((part): part is string => typeof part === 'string' && Boolean(part.trim()))
      if (sections.length) citation.section = sections.join(' › ')
    }
    return Object.keys(citation).length ? [citation] : []
  })
}

export interface ChatMessage {
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp?: number
  agent_name?: string
  tool_calls?: string[]
  citations?: Citation[]
  knowledge_version?: string
  answer_mode?: AnswerMode
}

export interface ChatRequest {
  message: string
  user_id: string
  session_id?: string | null
}

export interface ChatResponse {
  response: string
  session_id: string
  intent?: string
  compliance_passed?: boolean
  citations?: Citation[]
  knowledge_version?: string
  answer_mode?: AnswerMode
}

export interface HistoryResponse {
  session_id: string
  messages: ChatMessage[]
  total: number
}

export interface SessionMeta {
  session_id: string
  event_count: number
  started_at: number
  ended_at: number
  duration_ms: number
}

export type SSEEventType =
  | 'session'
  | 'token'
  | 'agent_start'
  | 'agent_end'
  | 'final'
  | 'error'
  | 'done'

export interface SSEEvent {
  event: SSEEventType | string
  data: Record<string, unknown>
}
