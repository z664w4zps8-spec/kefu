/** 系统监控服务 */

import { get, del } from '@/api/client'
import type { SystemMetrics, AuditLog, HealthResponse } from '@/types/system'

export const systemService = {
  metrics(): Promise<SystemMetrics> {
    return get<SystemMetrics>('/metrics')
  },

  auditLogs(params: {
    limit?: number
    offset?: number
    userId?: string
    action?: string
    resource?: string
    silent?: boolean
  } = {}): Promise<{ logs: AuditLog[]; total: number; limit?: number; offset?: number }> {
    const { limit = 50, offset = 0, userId, action, resource, silent } = params
    return get('/audit/logs', {
      params: {
        limit,
        offset,
        ...(userId ? { user_id: userId } : {}),
        ...(action ? { action } : {}),
        ...(resource ? { resource } : {}),
      },
      // 供响应拦截器识别：非 admin 拉通知时不弹错误 Toast
      ...(silent ? ({ silent: true } as Record<string, unknown>) : {}),
    })
  },

  clearAuditLogs(): Promise<{ deleted: number }> {
    return del('/audit/logs')
  },

  health(): Promise<HealthResponse> {
    return get<HealthResponse>('/health')
  },
}
