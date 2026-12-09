import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios'
import { message } from 'antd'
import { useAuthStore } from '@/store/auth'

const BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api'

/** 后端统一响应：{ code, message, data } */
interface ApiEnvelope<T = unknown> {
  code: number
  message: string
  data: T
}

function isApiEnvelope(payload: unknown): payload is ApiEnvelope {
  return (
    !!payload &&
    typeof payload === 'object' &&
    'code' in payload &&
    'data' in payload &&
    typeof (payload as ApiEnvelope).code === 'number'
  )
}

/** 解包统一响应；兼容尚未迁移的裸 body */
export function unwrapApiData<T>(payload: unknown): T {
  if (isApiEnvelope(payload)) {
    if (payload.code !== 0) {
      throw new Error(payload.message || '请求失败')
    }
    return payload.data as T
  }
  return payload as T
}

export const apiClient: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  timeout: 30_000,
  headers: {
    'Content-Type': 'application/json',
  },
})

apiClient.interceptors.request.use(
  (config) => {
    const token = useAuthStore.getState().token
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error),
)

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const silent = Boolean((error.config as { silent?: boolean } | undefined)?.silent)
    if (error.response?.status === 401) {
      useAuthStore.getState().logout()
      if (!silent) message.error('登录已过期，请重新登录')
    } else if (!silent) {
      if (error.response?.data?.message) {
        message.error(error.response.data.message)
      } else if (error.response?.data?.detail) {
        const detail = error.response.data.detail
        message.error(typeof detail === 'string' ? detail : '请求失败')
      } else if (error.message) {
        message.error(error.message)
      }
    }
    return Promise.reject(error)
  },
)

export async function get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const response = await apiClient.get(url, config)
  return unwrapApiData<T>(response.data)
}

export async function post<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
  const response = await apiClient.post(url, data, config)
  return unwrapApiData<T>(response.data)
}

export async function put<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
  const response = await apiClient.put(url, data, config)
  return unwrapApiData<T>(response.data)
}

export async function del<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const response = await apiClient.delete(url, config)
  return unwrapApiData<T>(response.data)
}
