/** MCP 工具类型 */

export interface MCPToolProperty {
  type?: string
  description?: string
  default?: unknown
  enum?: string[]
}

export interface MCPTool {
  name: string
  description: string
  inputSchema: {
    type?: string
    properties?: Record<string, MCPToolProperty>
    required?: string[]
  }
  category: string
  requires_auth?: boolean
}

export interface ToolCallResult {
  tool_name: string
  success: boolean
  result: unknown
  error?: string | null
  duration_ms: number
  timestamp: string
}

export interface ToolCallLog {
  tool_name: string
  success: boolean
  duration_ms: number
  timestamp: string
  error?: string | null
}

export interface ToolListResponse {
  tools: MCPTool[]
  mode?: string
}
