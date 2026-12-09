/** MCP 工具服务 */

import { get, post } from '@/api/client'
import type { MCPTool, ToolCallResult, ToolCallLog } from '@/types/tools'

export const toolsService = {
  list(category?: string): Promise<{ tools: MCPTool[]; mode: string }> {
    return get<{ tools: MCPTool[]; mode: string }>('/tools', {
      params: category ? { category } : {},
    })
  },

  call(name: string, args: Record<string, unknown>): Promise<ToolCallResult> {
    return post<ToolCallResult>('/tools/call', { name, arguments: args })
  },

  logs(limit = 20): Promise<{ logs: ToolCallLog[]; total: number }> {
    return get<{ logs: ToolCallLog[]; total: number }>('/tools/logs', {
      params: { limit },
    })
  },
}
