/** 实验管理服务 */

import { get, post } from '@/api/client'
import type {
  Experiment,
  ExperimentListItem,
  CreateExperimentRequest,
  AssignArmRequest,
  RecordMetricRequest,
  ComparisonResult,
} from '@/types/experiment'

export const experimentService = {
  list(status?: string): Promise<ExperimentListItem[]> {
    return get<ExperimentListItem[]>('/experiments', { params: status ? { status } : {} })
  },

  get(id: string): Promise<Experiment> {
    return get<Experiment>(`/experiments/${id}`)
  },

  create(data: CreateExperimentRequest): Promise<Experiment> {
    return post<Experiment>('/experiments', data)
  },

  start(id: string): Promise<{ message: string }> {
    return post(`/experiments/${id}/start`)
  },

  pause(id: string): Promise<{ message: string }> {
    return post(`/experiments/${id}/pause`)
  },

  stop(id: string): Promise<{ message: string }> {
    return post(`/experiments/${id}/stop`)
  },

  assign(id: string, data: AssignArmRequest): Promise<{ experiment_id: string; arm_name: string; is_control: boolean; config: Record<string, unknown> }> {
    return post(`/experiments/${id}/assign`, data)
  },

  record(id: string, data: RecordMetricRequest): Promise<{ message: string }> {
    return post(`/experiments/${id}/record`, data)
  },

  comparison(id: string): Promise<ComparisonResult> {
    return get<ComparisonResult>(`/experiments/${id}/comparison`)
  },
}
