/** 通知 Hook — 使用审计日志作为通知源（admin）；非 admin 静默为空 */

import { useQuery } from '@tanstack/react-query'
import { systemService } from '@/services/system.service'

export function useNotifications(limit = 10) {
  return useQuery({
    queryKey: ['notifications', limit],
    queryFn: async () => {
      try {
        return await systemService.auditLogs({ limit, silent: true })
      } catch {
        return { logs: [], total: 0 }
      }
    },
    refetchInterval: 30_000,
    staleTime: 15_000,
    retry: false,
  })
}
