/** 系统监控类型 */

export type AgentMetricSummary = Record<string, {
  total_calls: number
  avg_duration_ms: number
  error_rate: number
}>

export interface MetricsOverview {
  total_requests: number
  avg_latency_ms: number
  success_rate: number
  registered_tools: number
  active_tools: number
  request_success?: number
  request_error?: number
}

export interface ToolCallLog {
  tool_name: string
  success: boolean
  duration_ms: number
  timestamp: string
  error?: string
}

export interface SystemMetrics {
  overview: MetricsOverview
  agent_metrics: AgentMetricSummary
  tool_call_log: ToolCallLog[]
}

export interface AuditLog {
  id?: number
  user_id: string | null
  session_id: string | null
  action: string
  resource: string | null
  detail: string | null
  ip_address: string | null
  created_at: string | null
}

export interface AuditLogsResponse {
  logs: AuditLog[]
  total: number
  limit?: number
  offset?: number
}

export interface HealthResponse {
  status: string
  version?: string
  checks?: Record<string, string>
}
