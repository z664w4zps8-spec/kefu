/** 系统监控 Hooks */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { systemService } from '@/services/system.service'

export function useMetrics(refreshInterval = 15_000) {
  return useQuery({
    queryKey: ['metrics'],
    queryFn: () => systemService.metrics(),
    refetchInterval: refreshInterval,
    staleTime: 10_000,
  })
}

export function useAuditLogs(params: {
  limit?: number
  offset?: number
  userId?: string
  action?: string
  resource?: string
} = {}) {
  const { limit = 50, offset = 0, userId, action, resource } = params
  return useQuery({
    queryKey: ['audit-logs', limit, offset, userId, action, resource],
    queryFn: () => systemService.auditLogs({ limit, offset, userId, action, resource }),
    staleTime: 10_000,
  })
}

export function useClearAuditLogs() {
  const qc = useQueryClient()
  return useMutation<{ deleted: number }, Error, void>({
    mutationFn: () => systemService.clearAuditLogs(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['audit-logs'] })
      // 顶栏通知也以审计日志为数据源，清空后同步刷新角标
      qc.invalidateQueries({ queryKey: ['notifications'] })
    },
  })
}

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => systemService.health(),
    refetchInterval: 30_000,
  })
}
