/** 系统设置 Hooks */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { settingsService } from '@/services/settings.service'

export function useSettings() {
  return useQuery({
    queryKey: ['settings'],
    queryFn: () => settingsService.getAll(),
    staleTime: 30_000,
    select: (data) => data.settings,
  })
}

export function useAvailableModels() {
  return useQuery({
    queryKey: ['available-models'],
    queryFn: () => settingsService.getAll(),
    staleTime: 60_000,
    select: (data) => data.available_models,
  })
}

export function useReadonlySettings() {
  return useQuery({
    queryKey: ['settings-readonly'],
    queryFn: () => settingsService.getReadonly(),
    staleTime: 60_000,
  })
}

export function useUpdateSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (updates: Record<string, string>) => settingsService.update(updates),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['settings'] })
      qc.invalidateQueries({ queryKey: ['available-models'] })
      qc.invalidateQueries({ queryKey: ['settings-readonly'] })
      qc.invalidateQueries({ queryKey: ['runtime-info'] })
    },
  })
}
