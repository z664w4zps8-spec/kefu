/** MCP 工具 Hooks */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toolsService } from '@/services/tools.service'

export function useTools() {
  return useQuery({
    queryKey: ['tools'],
    queryFn: () => toolsService.list(),
    staleTime: 60_000,
  })
}

export function useToolLogs(limit = 20) {
  return useQuery({
    queryKey: ['tool-logs', limit],
    queryFn: () => toolsService.logs(limit),
    staleTime: 5_000,
    refetchInterval: 15_000,
  })
}

export function useCallTool() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ name, args }: { name: string; args: Record<string, unknown> }) =>
      toolsService.call(name, args),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['tool-logs'] })
      qc.invalidateQueries({ queryKey: ['metrics'] })
    },
  })
}
