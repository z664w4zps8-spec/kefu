/** 通用类型定义 */

export interface PaginatedResponse<T> {
  data: T[]
  total: number
  page: number
  limit: number
}

export interface ApiError {
  detail: string
  status_code: number
}

export type Role = 'admin' | 'agent' | 'user'

export interface RequestState {
  loading: boolean
  error: string | null
}
