/** 会话回放类型 */

export type ReplayEventType =
  | 'message_received'
  | 'agent_start'
  | 'agent_end'
  | 'tool_call'
  | 'tool_result'
  | 'compliance_check'
  | 'state_update'
  | 'response_generated'
  | 'error'

export interface ReplayEvent {
  event_id: string
  session_id: string
  event_type: ReplayEventType | string
  timestamp: number
  agent_name: string
  data: Record<string, unknown>
  duration_ms: number
  metadata: Record<string, unknown>
}

export interface TimelineEvent {
  event_id: string
  event_type: ReplayEventType | string
  agent_name: string
  relative_time_ms: number
  duration_ms: number
  data: Record<string, unknown>
}

export interface ReplaySession {
  session_id: string
  event_count: number
  started_at: number
  ended_at: number
  duration_ms: number
  preview?: string
  intent?: string
}

export interface SessionSummary {
  session_id: string
  event_count: number
  total_duration_ms: number
  started_at: number
  ended_at: number
  agent_counts: Record<string, number>
  error_count: number
  tool_call_count: number
  preview?: string
  intent?: string
  events: ReplayEvent[]
}
