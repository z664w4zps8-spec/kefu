/** 实验管理 Hooks */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { experimentService } from '@/services/experiment.service'
import type { CreateExperimentRequest, RecordMetricRequest } from '@/types/experiment'

export function useExperiments(status?: string) {
  return useQuery({
    queryKey: ['experiments', status],
    queryFn: () => experimentService.list(status),
    staleTime: 15_000,
  })
}

export function useExperimentDetail(id: string | null) {
  return useQuery({
    queryKey: ['experiment', id],
    queryFn: () => experimentService.get(id!),
    enabled: !!id,
    staleTime: 15_000,
  })
}

export function useCreateExperiment() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (data: CreateExperimentRequest) => experimentService.create(data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['experiments'] })
    },
  })
}

export function useExperimentLifecycle() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'start' | 'pause' | 'stop' }) => {
      switch (action) {
        case 'start':
          return experimentService.start(id)
        case 'pause':
          return experimentService.pause(id)
        case 'stop':
          return experimentService.stop(id)
      }
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['experiments'] })
      qc.invalidateQueries({ queryKey: ['experiment'] })
    },
  })
}

export function useRecordMetric() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: RecordMetricRequest }) =>
      experimentService.record(id, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['experiment'] })
    },
  })
}

export function useExperimentComparison(id: string | null) {
  return useQuery({
    queryKey: ['experiment-comparison', id],
    queryFn: () => experimentService.comparison(id!),
    enabled: !!id,
    staleTime: 30_000,
  })
}
