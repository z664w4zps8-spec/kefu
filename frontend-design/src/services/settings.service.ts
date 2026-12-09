/** 系统设置服务 */

import { get, put, post } from '@/api/client'
import type {
  SettingsResponse,
  SettingsUpdateResponse,
  ReadonlySettings,
  TestLLMResponse,
} from '@/types/settings'

export const settingsService = {
  /** 获取所有配置（按分组）+ 可用模型列表 */
  getAll(): Promise<SettingsResponse> {
    return get<SettingsResponse>('/admin/settings')
  },

  /** 批量更新配置 */
  update(updates: Record<string, string>): Promise<SettingsUpdateResponse> {
    return put<SettingsUpdateResponse>('/admin/settings', { updates })
  },

  /** 获取只读配置 */
  getReadonly(): Promise<ReadonlySettings> {
    return get<ReadonlySettings>('/admin/settings/readonly')
  },

  /** 用当前/临时填写的模型与 Key 发起一次连通性测试 */
  testLLM(payload: { model?: string; base_url?: string; api_key?: string }): Promise<TestLLMResponse> {
    return post<TestLLMResponse>('/admin/settings/test-llm', payload)
  },
}
