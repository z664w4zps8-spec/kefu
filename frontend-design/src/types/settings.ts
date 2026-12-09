/** 系统设置类型 */

export interface SettingItem {
  value: string
  readonly: boolean
  /** 敏感项（如 API Key）：不回传明文 */
  secret?: boolean
  /** 敏感项是否已配置 */
  configured?: boolean
  /** 脱敏提示，例如 sk-b****bef2 */
  hint?: string
}

export interface SettingsGroup {
  model: Record<string, SettingItem>
  compliance: Record<string, SettingItem>
  notification: Record<string, SettingItem>
  storage: Record<string, SettingItem>
  logging?: Record<string, SettingItem>
}

export interface ModelOption {
  value: string
  label: string
}

export interface SettingsResponse {
  settings: SettingsGroup
  available_models: ModelOption[]
}

export interface SettingsUpdateRequest {
  updates: Record<string, string>
}

export interface SettingsUpdateResponse {
  message: string
  applied: Record<string, string>
  restart_recommended?: string[]
}

export interface ReadonlySettings {
  DATABASE_URL: string
  OTEL_EXPORTER_OTLP_ENDPOINT: string
  JWT_SECRET_KEY: string
}

export interface TestLLMResponse {
  ok: boolean
  model: string
  base_url?: string
  latency_ms: number
  reply?: string
}
