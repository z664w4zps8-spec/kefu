/** 会话回放服务 */

import { get, del } from '@/api/client'
import type { ReplaySession, SessionSummary, TimelineEvent } from '@/types/replay'

export const replayService = {
  listSessions(limit = 50): Promise<ReplaySession[]> {
    return get<ReplaySession[]>('/replay/sessions', { params: { limit } })
  },

  getReplay(sessionId: string): Promise<SessionSummary> {
    return get<SessionSummary>(`/replay/sessions/${sessionId}`)
  },

  getTimeline(sessionId: string): Promise<{ session_id: string; events: TimelineEvent[] }> {
    return get(`/replay/sessions/${sessionId}/timeline`)
  },

  exportSession(sessionId: string): Promise<{ session_id: string; json: string }> {
    return get(`/replay/sessions/${sessionId}/export`)
  },

  deleteSession(sessionId: string): Promise<{ message: string }> {
    return del(`/replay/sessions/${sessionId}`)
  },
}
