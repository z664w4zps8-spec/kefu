/** 全局搜索服务 — 知识库 / 工具 / 会话 */

import { get, post } from '@/api/client'
import { chatService, type ChatSessionItem } from '@/services/chat.service'
import type { SearchResponse, SearchResult } from '@/types/knowledge'

export interface ToolResult {
  name: string
  description: string
}

export interface GlobalSearchResults {
  knowledge: SearchResult[]
  tools: ToolResult[]
  sessions: ChatSessionItem[]
}

function matchText(haystack: string | undefined, query: string): boolean {
  if (!haystack) return false
  return haystack.toLowerCase().includes(query.toLowerCase())
}

export const searchService = {
  async searchAll(query: string, userId = 'anonymous'): Promise<GlobalSearchResults> {
    const q = query.trim()
    if (!q) {
      return { knowledge: [], tools: [], sessions: [] }
    }

    const [knowledge, tools, sessions] = await Promise.all([
      post<SearchResponse>('/kb/search', { query: q, top_k: 5 }).catch(
        () => ({ results: [] as SearchResult[], query: q, total: 0 }),
      ),
      get<{ tools: ToolResult[] }>('/tools').catch(() => ({ tools: [] as ToolResult[] })),
      chatService.listSessions(userId, 50).catch(() => ({ sessions: [] as ChatSessionItem[], total: 0 })),
    ])

    const toolResults = (tools.tools ?? [])
      .filter((t) => matchText(t.name, q) || matchText(t.description, q))
      .slice(0, 5)

    const sessionResults = (sessions.sessions ?? [])
      .filter(
        (s) =>
          matchText(s.title, q) ||
          matchText(s.last_message, q) ||
          matchText(s.session_id, q),
      )
      .slice(0, 5)

    return {
      knowledge: knowledge.results ?? [],
      tools: toolResults,
      sessions: sessionResults,
    }
  },
}
