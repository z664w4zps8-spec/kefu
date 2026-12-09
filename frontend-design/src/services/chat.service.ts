/** 聊天服务 */

import { del, get, post } from '@/api/client'
import type { ChatRequest, ChatResponse, HistoryResponse } from '@/types/chat'

export interface ChatSessionItem {
  session_id: string
  user_id: string
  title: string
  last_message: string
  message_count: number
  updated_at: string
  created_at: string
}

export interface RuntimeInfo {
  model_name: string
  model_configured?: boolean
  status: string
  version: string
}

export const chatService = {
  chat(data: ChatRequest): Promise<ChatResponse> {
    return post<ChatResponse>('/chat', data)
  },

  getHistory(sessionId: string): Promise<HistoryResponse> {
    return get<HistoryResponse>(`/history/${sessionId}`)
  },

  listSessions(userId: string, limit = 50): Promise<{ sessions: ChatSessionItem[]; total: number }> {
    return get('/sessions', { params: { user_id: userId, limit } })
  },

  deleteSession(sessionId: string, userId: string): Promise<{ session_id: string; status: string }> {
    return del(`/sessions/${sessionId}`, { params: { user_id: userId } })
  },

  runtimeInfo(): Promise<RuntimeInfo> {
    return get('/runtime/info')
  },
}
