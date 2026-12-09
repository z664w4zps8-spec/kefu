/** 聊天对话 Hooks */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { chatService } from '@/services/chat.service'
import type { ChatRequest } from '@/types/chat'

export function useChatHistory(sessionId: string | null) {
  return useQuery({
    queryKey: ['history', sessionId],
    queryFn: () => chatService.getHistory(sessionId!),
    enabled: !!sessionId,
    staleTime: 10_000,
  })
}

export function useChatSessions(userId: string | undefined) {
  return useQuery({
    queryKey: ['sessions', userId || 'anonymous'],
    queryFn: () => chatService.listSessions(userId || 'anonymous'),
    staleTime: 5_000,
    refetchOnWindowFocus: true,
  })
}

export function useRuntimeInfo() {
  return useQuery({
    queryKey: ['runtime-info'],
    queryFn: () => chatService.runtimeInfo(),
    staleTime: 60_000,
  })
}

export function useDeleteSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ sessionId, userId }: { sessionId: string; userId: string }) =>
      chatService.deleteSession(sessionId, userId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['sessions'] })
    },
  })
}

export function useSendMessage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (data: ChatRequest) => chatService.chat(data),
    onSuccess: (_, vars) => {
      if (vars.session_id) {
        qc.invalidateQueries({ queryKey: ['history', vars.session_id] })
      }
      qc.invalidateQueries({ queryKey: ['sessions'] })
    },
  })
}
