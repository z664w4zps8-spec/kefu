/** 会话回放 Hooks */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { replayService } from '@/services/replay.service'

export function useReplaySessions(limit = 50) {
  return useQuery({
    queryKey: ['replay-sessions', limit],
    queryFn: () => replayService.listSessions(limit),
    staleTime: 15_000,
  })
}

export function useReplayTimeline(sessionId: string | null) {
  return useQuery({
    queryKey: ['replay-timeline', sessionId],
    queryFn: () => replayService.getTimeline(sessionId!),
    enabled: !!sessionId,
    staleTime: 30_000,
  })
}

export function useReplayDetail(sessionId: string | null) {
  return useQuery({
    queryKey: ['replay-detail', sessionId],
    queryFn: () => replayService.getReplay(sessionId!),
    enabled: !!sessionId,
    staleTime: 30_000,
  })
}

export function useDeleteReplaySession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (sessionId: string) => replayService.deleteSession(sessionId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['replay-sessions'] })
    },
  })
}
