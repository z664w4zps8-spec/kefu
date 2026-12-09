/** 实验管理类型 */

export type ExperimentStatus = 'draft' | 'running' | 'paused' | 'completed'

export interface ExperimentArm {
  name: string
  traffic_percent: number
  is_control: boolean
  config?: Record<string, unknown>
}

export interface Experiment {
  id: string
  name: string
  description: string
  status: ExperimentStatus
  arms: ExperimentArm[]
  metrics: string[]
  created_at: string
  started_at?: string
  ended_at?: string
  created_by?: string
}

export interface ExperimentListItem {
  id: string
  name: string
  status: ExperimentStatus
  arms_count: number
  created_at: string
}

export interface CreateExperimentRequest {
  name: string
  description?: string
  arms?: {
    name: string
    traffic_percent: number
    is_control?: boolean
    config?: Record<string, unknown>
  }[]
  metrics?: string[]
}

export interface AssignArmRequest {
  user_id: string
  session_id?: string
}

export interface RecordMetricRequest {
  arm_name: string
  user_id: string
  session_id?: string
  metric_name: string
  metric_value: number
}

export interface MetricStats {
  n: number
  count: number
  mean: number
  std: number
  min: number
  max: number
}

export interface SignificanceResult {
  p_value: number | null
  significant: boolean
  mean_diff: number
  method: string
  sample_ok: boolean
}

export interface ComparisonArm {
  name: string
  is_control: boolean
  traffic_percent: number
  config?: Record<string, unknown>
  metrics: Record<string, MetricStats>
  vs_control?: Record<string, SignificanceResult> | null
}

export interface ComparisonResult {
  experiment_id: string
  name: string
  experiment_name?: string
  status: ExperimentStatus
  arms: ComparisonArm[]
  arms_by_name?: Record<string, Record<string, MetricStats>>
}
