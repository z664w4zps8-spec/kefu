import { useEffect, useMemo, useState } from 'react'
import {
  Card,
  Form,
  Input,
  AutoComplete,
  Select,
  Switch,
  Button,
  Row,
  Col,
  Slider,
  message,
  Tabs,
  Spin,
  Empty,
  Tag,
  Descriptions,
  Alert,
} from 'antd'
import {
  SettingOutlined,
  RobotOutlined,
  SafetyOutlined,
  BellOutlined,
  DatabaseOutlined,
  SaveOutlined,
  LockOutlined,
  ReloadOutlined,
  FileTextOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons'
import { useSettings, useReadonlySettings, useUpdateSettings, useAvailableModels } from '@/hooks/useSettings'
import { settingsService } from '@/services/settings.service'
import type { SettingItem, SettingsGroup } from '@/types/settings'

function val(item: SettingItem | undefined): string {
  return item?.value ?? ''
}

function toBool(item: SettingItem | undefined): boolean {
  const v = val(item)
  return v === 'true' || v === '1' || v === 'yes'
}

function buildModelOptions(
  currentItem: SettingItem | undefined,
  available: Array<{ value: string; label: string }> | undefined,
): Array<{ value: string; label: string }> {
  const list = available ?? []
  const current = val(currentItem)
  if (current && !list.some((m) => m.value === current)) {
    return [...list, { value: current, label: `${current} (自定义)` }]
  }
  return list
}

const GROUP_KEYS: Record<string, string[]> = {
  model: [
    'OPENAI_BASE_URL', 'MODEL_NAME', 'MODEL_TEMPERATURE', 'MODEL_MAX_TOKENS',
    'MODEL_TIMEOUT', 'FALLBACK_MODEL', 'SYSTEM_PROMPT', 'OPENAI_API_KEY',
  ],
  compliance: [
    'ENABLE_PII', 'ENABLE_SENSITIVE_WORD', 'ENABLE_RATE_LIMIT', 'MAX_MESSAGES_PER_SESSION',
  ],
  notification: [
    'ENABLE_EMAIL', 'ENABLE_WEBHOOK', 'WEBHOOK_URL', 'ALERT_THRESHOLD',
  ],
  storage: [
    'REDIS_URL', 'SESSION_TTL', 'OTEL_EXPORTER_OTLP_ENDPOINT',
  ],
  logging: ['LOG_LEVEL', 'LOG_FORMAT'],
}

const BOOL_KEYS = new Set([
  'ENABLE_PII', 'ENABLE_SENSITIVE_WORD', 'ENABLE_RATE_LIMIT',
  'ENABLE_EMAIL', 'ENABLE_WEBHOOK',
])

function groupValues(settings: SettingsGroup | undefined, group: string): Record<string, string | number | boolean> {
  const keys = GROUP_KEYS[group] || []
  const src = settings?.[group as keyof SettingsGroup] as Record<string, SettingItem> | undefined
  const out: Record<string, string | number | boolean> = {}
  for (const key of keys) {
    const item = src?.[key]
    if (BOOL_KEYS.has(key)) {
      out[key] = toBool(item)
    } else if (
      key === 'MODEL_TEMPERATURE' || key === 'MODEL_MAX_TOKENS' ||
      key === 'MODEL_TIMEOUT' || key === 'MAX_MESSAGES_PER_SESSION' ||
      key === 'ALERT_THRESHOLD' || key === 'SESSION_TTL'
    ) {
      const n = Number(val(item))
      out[key] = Number.isFinite(n) ? n : 0
    } else {
      out[key] = val(item)
    }
  }
  return out
}

function serializeValue(key: string, value: unknown): string {
  if (BOOL_KEYS.has(key)) {
    return value === true || value === 'true' || value === 1 || value === '1' ? 'true' : 'false'
  }
  const text = String(value ?? '')
  return ['OPENAI_API_KEY', 'OPENAI_BASE_URL', 'REDIS_URL'].includes(key) ? text.trim() : text
}

const PROVIDERS = [
  {
    value: 'deepseek',
    label: 'DeepSeek',
    baseUrl: 'https://api.deepseek.com/v1',
    models: ['deepseek-chat'],
  },
  {
    value: 'openai',
    label: 'OpenAI',
    baseUrl: 'https://api.openai.com/v1',
    models: ['gpt-4o', 'gpt-4o-mini'],
  },
  {
    value: 'dashscope',
    label: '通义千问 DashScope（兼容模式）',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    models: ['qwen-plus', 'qwen-turbo', 'qwen-max'],
  },
  {
    value: 'custom',
    label: '自定义（OpenAI 兼容接口）',
    baseUrl: '',
    models: [],
  },
] as const

function detectProvider(baseUrl: string): string {
  const matched = PROVIDERS.find((p) => p.baseUrl !== '' && p.baseUrl === baseUrl)
  return matched?.value ?? 'custom'
}

export function SettingsPage() {
  const [form] = Form.useForm()
  const [activeTab, setActiveTab] = useState('model')
  const [dirty, setDirty] = useState(false)
  const [provider, setProvider] = useState('custom')
  const [testing, setTesting] = useState(false)
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  const { data: settings, isLoading, refetch } = useSettings()
  const { data: readonlySettings, isLoading: readonlyLoading } = useReadonlySettings()
  const { data: availableModels } = useAvailableModels()
  const updateMutation = useUpdateSettings()

  // 切换 Tab / 配置刷新后，只灌入当前分组字段，避免多 Form 共享实例串值
  useEffect(() => {
    if (!settings || activeTab === 'readonly') return
    form.resetFields()
    form.setFieldsValue(groupValues(settings, activeTab))
    setDirty(false)
  }, [settings, activeTab, form])

  // 根据当前 Base URL 反推服务商预设（仅用于下拉展示）
  useEffect(() => {
    setProvider(detectProvider(settings?.model?.OPENAI_BASE_URL?.value ?? ''))
  }, [settings?.model?.OPENAI_BASE_URL?.value])

  const handleProviderChange = (value: string) => {
    setProvider(value)
    const preset = PROVIDERS.find((p) => p.value === value)
    if (!preset || preset.value === 'custom') return
    form.setFieldsValue({
      OPENAI_BASE_URL: preset.baseUrl,
      ...(preset.models[0] ? { MODEL_NAME: preset.models[0] } : {}),
    })
    setDirty(true)
  }

  const handleTestLLM = async () => {
    const values = form.getFieldsValue()
    setTesting(true)
    setFeedback(null)
    try {
      const res = await settingsService.testLLM({
        model: values.MODEL_NAME as string | undefined,
        base_url: values.OPENAI_BASE_URL as string | undefined,
        api_key: (values.OPENAI_API_KEY as string | undefined)?.trim() || undefined,
      })
      setFeedback({
        type: 'success',
        text: `连接成功：${res.model} · ${Math.round(res.latency_ms)}ms · 回复「${res.reply ?? 'ok'}」`,
      })
    } catch (err) {
      setFeedback({ type: 'error', text: (err as Error).message || '连接失败' })
    } finally {
      setTesting(false)
    }
  }

  const model = settings?.model
  const compliance = settings?.compliance
  const notification = settings?.notification
  const storage = settings?.storage
  const logging = settings?.logging

  const modelOptions = useMemo(
    () => buildModelOptions(model?.MODEL_NAME, availableModels),
    [model?.MODEL_NAME, availableModels],
  )
  const fallbackOptions = useMemo(
    () => buildModelOptions(model?.FALLBACK_MODEL, availableModels),
    [model?.FALLBACK_MODEL, availableModels],
  )

  const handleSave = () => {
    if (activeTab === 'readonly') {
      message.info('只读配置不可修改')
      return
    }
    form.validateFields().then((values) => {
      const keys = GROUP_KEYS[activeTab] || []
      const group = settings?.[activeTab as keyof SettingsGroup] as Record<string, SettingItem> | undefined
      const updates: Record<string, string> = {}
      for (const key of keys) {
        if (!(key in values)) continue
        const next = serializeValue(key, values[key])
        const current = val(group?.[key])
        if (next !== current) updates[key] = next
      }
      if (Object.keys(updates).length === 0) {
        message.info('没有需要保存的修改')
        return
      }
      updateMutation.mutate(updates, {
        onSuccess: (res) => {
          setFeedback({ type: 'success', text: res.message })
          setDirty(false)
          if (res.restart_recommended?.length) {
            message.warning(`${res.restart_recommended.join(', ')} 建议重启后端后完全生效`)
          }
        },
        onError: (err: Error) => setFeedback({ type: 'error', text: err.message }),
      })
    })
  }

  const tabItems = [
    {
      key: 'model',
      label: (
        <span className="flex items-center gap-1">
          <RobotOutlined /> 模型配置
        </span>
      ),
      children: isLoading ? (
        <div className="flex justify-center py-12"><Spin /></div>
      ) : !model ? (
        <Empty description="无法加载配置" />
      ) : (
        <>
          <Alert
            type="info"
            showIcon
            className="!mb-4"
            message="模型设置保存后会用于后续需要模型的请求。连接测试只检查模型是否可用；每条回复是否使用模型，以对话中的回复方式为准。API Key 只写入本机 .env，接口不会回传明文。"
          />
          <Form form={form} layout="vertical" onValuesChange={() => setDirty(true)}>
            <Row gutter={24}>
              <Col span={8}>
                <Form.Item label="服务商预设">
                  <Select
                    value={provider}
                    onChange={handleProviderChange}
                    options={PROVIDERS.map((p) => ({ value: p.value, label: p.label }))}
                  />
                </Form.Item>
              </Col>
              <Col span={16}>
                <Form.Item
                  name="OPENAI_BASE_URL"
                  label="API Base URL"
                  rules={[
                    { required: true, message: '请输入 Base URL' },
                    { pattern: /^https?:\/\//, message: '需以 http:// 或 https:// 开头' },
                  ]}
                >
                  <Input placeholder="https://api.deepseek.com/v1" />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item
              name="OPENAI_API_KEY"
              label="API Key"
              extra={
                model?.OPENAI_API_KEY?.configured
                  ? `已配置（${model.OPENAI_API_KEY.hint}）。留空保存表示保持不变。`
                  : '尚未配置。填写并保存后，模型请求将使用该 Key。'
              }
            >
              <Input.Password
                autoComplete="new-password"
                placeholder={
                  model?.OPENAI_API_KEY?.configured
                    ? '留空保持不变，输入新 Key 可覆盖'
                    : 'sk-...'
                }
              />
            </Form.Item>
            <div className="flex justify-end -mt-2 mb-4">
              <Button icon={<ThunderboltOutlined />} onClick={handleTestLLM} loading={testing}>
                测试连接
              </Button>
            </div>
            <Row gutter={24}>
              <Col span={12}>
                <Form.Item name="MODEL_NAME" label="默认模型" rules={[{ required: true }]}>
                  <AutoComplete options={modelOptions} placeholder="选择或输入模型名" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="FALLBACK_MODEL" label="备用模型">
                  <AutoComplete options={fallbackOptions} placeholder="可选" allowClear />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item name="MODEL_TEMPERATURE" label="Temperature (创造性)">
              <Slider min={0} max={2} step={0.1} marks={{ 0: '精确', 1: '平衡', 2: '创意' }} />
            </Form.Item>
            <Row gutter={24}>
              <Col span={12}>
                <Form.Item name="MODEL_MAX_TOKENS" label="最大 Token 数">
                  <Input type="number" suffix="tokens" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="MODEL_TIMEOUT" label="超时时间">
                  <Input type="number" suffix="秒" />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item name="SYSTEM_PROMPT" label="系统提示词">
              <Input.TextArea rows={4} placeholder="输入系统提示词..." />
            </Form.Item>
          </Form>
        </>
      ),
    },
    {
      key: 'compliance',
      label: (
        <span className="flex items-center gap-1">
          <SafetyOutlined /> 合规配置
        </span>
      ),
      children: isLoading ? (
        <div className="flex justify-center py-12"><Spin /></div>
      ) : !compliance ? (
        <Empty description="无法加载配置" />
      ) : (
        <>
          <Alert
            type="info"
            showIcon
            className="!mb-4"
            message="PII / 敏感词开关立即作用于合规审查；频率限制控制对话接口限流；单会话消息数控制短期记忆保留轮数。"
          />
          <Form form={form} layout="vertical" onValuesChange={() => setDirty(true)}>
            <div className="space-y-4">
              <div className="flex items-center justify-between p-4 bg-surface-50 rounded-xl">
                <div>
                  <div className="text-sm font-medium text-surface-700">PII 检测</div>
                  <div className="text-xs text-surface-400">检测并脱敏手机号、身份证、银行卡、邮箱</div>
                </div>
                <Form.Item name="ENABLE_PII" className="!m-0" valuePropName="checked">
                  <Switch />
                </Form.Item>
              </div>
              <div className="flex items-center justify-between p-4 bg-surface-50 rounded-xl">
                <div>
                  <div className="text-sm font-medium text-surface-700">敏感词过滤</div>
                  <div className="text-xs text-surface-400">拦截绝对化承诺、越权操作等违规内容</div>
                </div>
                <Form.Item name="ENABLE_SENSITIVE_WORD" className="!m-0" valuePropName="checked">
                  <Switch />
                </Form.Item>
              </div>
              <div className="flex items-center justify-between p-4 bg-surface-50 rounded-xl">
                <div>
                  <div className="text-sm font-medium text-surface-700">频率限制</div>
                  <div className="text-xs text-surface-400">关闭后 /api/chat 不再按分钟限流</div>
                </div>
                <Form.Item name="ENABLE_RATE_LIMIT" className="!m-0" valuePropName="checked">
                  <Switch />
                </Form.Item>
              </div>
              <Form.Item name="MAX_MESSAGES_PER_SESSION" label="单会话最大消息数">
                <Input type="number" />
              </Form.Item>
            </div>
          </Form>
        </>
      ),
    },
    {
      key: 'notification',
      label: (
        <span className="flex items-center gap-1">
          <BellOutlined /> 通知配置
        </span>
      ),
      children: isLoading ? (
        <div className="flex justify-center py-12"><Spin /></div>
      ) : !notification ? (
        <Empty description="无法加载配置" />
      ) : (
        <>
          <Alert
            type="info"
            showIcon
            className="!mb-4"
            message="对话失败或错误率超过阈值时触发：Webhook 会真实 POST；邮件无 SMTP 时写入服务日志。"
          />
          <Form form={form} layout="vertical" onValuesChange={() => setDirty(true)}>
            <div className="space-y-4">
              <div className="flex items-center justify-between p-4 bg-surface-50 rounded-xl">
                <div>
                  <div className="text-sm font-medium text-surface-700">邮件通知</div>
                  <div className="text-xs text-surface-400">异常时写 notify.email_alert 日志</div>
                </div>
                <Form.Item name="ENABLE_EMAIL" className="!m-0" valuePropName="checked">
                  <Switch />
                </Form.Item>
              </div>
              <div className="flex items-center justify-between p-4 bg-surface-50 rounded-xl">
                <div>
                  <div className="text-sm font-medium text-surface-700">Webhook</div>
                  <div className="text-xs text-surface-400">告警 JSON POST 到外部 URL</div>
                </div>
                <Form.Item name="ENABLE_WEBHOOK" className="!m-0" valuePropName="checked">
                  <Switch />
                </Form.Item>
              </div>
              <Form.Item name="WEBHOOK_URL" label="Webhook URL">
                <Input placeholder="https://..." />
              </Form.Item>
              <Form.Item name="ALERT_THRESHOLD" label="告警阈值 (错误率 %)">
                <Slider min={1} max={20} marks={{ 1: '1%', 10: '10%', 20: '20%' }} />
              </Form.Item>
            </div>
          </Form>
        </>
      ),
    },
    {
      key: 'storage',
      label: (
        <span className="flex items-center gap-1">
          <DatabaseOutlined /> 存储配置
        </span>
      ),
      children: isLoading ? (
        <div className="flex justify-center py-12"><Spin /></div>
      ) : !storage ? (
        <Empty description="无法加载配置" />
      ) : (
        <>
          <Alert
            type="warning"
            showIcon
            className="!mb-4"
            message="Redis 地址与会话过期时间会即时应用；OpenTelemetry 端点建议重启后端后生效。"
          />
          <Form form={form} layout="vertical" onValuesChange={() => setDirty(true)}>
            <Row gutter={24}>
              <Col span={12}>
                <Form.Item name="REDIS_URL" label="Redis 地址">
                  <Input placeholder="redis://localhost:6379/0" />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item name="SESSION_TTL" label="会话过期时间">
              <Input type="number" suffix="秒" />
            </Form.Item>
            <Form.Item name="OTEL_EXPORTER_OTLP_ENDPOINT" label="OpenTelemetry 端点">
              <Input placeholder="http://localhost:4317" />
            </Form.Item>
          </Form>
        </>
      ),
    },
    {
      key: 'logging',
      label: (
        <span className="flex items-center gap-1">
          <FileTextOutlined /> 日志
        </span>
      ),
      children: isLoading ? (
        <div className="flex justify-center py-12"><Spin /></div>
      ) : !logging ? (
        <Empty description="无法加载配置" />
      ) : (
        <Form form={form} layout="vertical" onValuesChange={() => setDirty(true)}>
          <Form.Item name="LOG_LEVEL" label="日志级别">
            <Select
              options={[
                { value: 'DEBUG', label: 'DEBUG' },
                { value: 'INFO', label: 'INFO' },
                { value: 'WARNING', label: 'WARNING' },
                { value: 'ERROR', label: 'ERROR' },
              ]}
            />
          </Form.Item>
          <Form.Item name="LOG_FORMAT" label="日志格式">
            <Select options={[{ value: 'json', label: 'json' }]} />
          </Form.Item>
        </Form>
      ),
    },
    {
      key: 'readonly',
      label: (
        <span className="flex items-center gap-1">
          <LockOutlined /> 只读配置
        </span>
      ),
      children: readonlyLoading ? (
        <div className="flex justify-center py-12"><Spin /></div>
      ) : !readonlySettings ? (
        <Empty description="无法加载配置" />
      ) : (
        <>
          <Alert type="info" showIcon className="!mb-4" message="数据库连接串与 JWT 密钥仅脱敏展示；模型 Key 请在「模型配置」页在线修改。" />
          <Descriptions bordered column={1} size="small">
            <Descriptions.Item label="Database URL">
              {readonlySettings.DATABASE_URL || <Tag>未设置</Tag>}
            </Descriptions.Item>
            <Descriptions.Item label="OTEL Endpoint">
              {readonlySettings.OTEL_EXPORTER_OTLP_ENDPOINT || <Tag>未设置</Tag>}
            </Descriptions.Item>
            <Descriptions.Item label="JWT Secret Key">
              {readonlySettings.JWT_SECRET_KEY || <Tag>未设置</Tag>}
            </Descriptions.Item>
          </Descriptions>
        </>
      ),
    },
  ]

  return (
    <div className="space-y-6">
      <Card className="!rounded-xl">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <SettingOutlined className="text-primary-500 text-lg" />
            <h2 className="text-base font-medium text-surface-800 m-0">系统设置</h2>
            {dirty && <Tag color="orange">有未保存的修改</Tag>}
          </div>
          <div className="flex items-center gap-2">
            <Button icon={<ReloadOutlined />} onClick={() => refetch()}>
              刷新
            </Button>
            <Button
              type="primary"
              icon={<SaveOutlined />}
              onClick={handleSave}
              loading={updateMutation.isPending}
              disabled={!dirty || activeTab === 'readonly'}
              className="!bg-primary-500"
            >
              保存设置
            </Button>
          </div>
        </div>

        {feedback && (
          <Alert
            type={feedback.type}
            showIcon
            closable
            message={feedback.text}
            className="!mb-4"
            onClose={() => setFeedback(null)}
          />
        )}

        <Tabs
          activeKey={activeTab}
          onChange={(k) => {
            if (dirty) {
              message.warning('请先保存或刷新丢弃当前页修改')
            }
            setActiveTab(k)
          }}
          items={tabItems.map((item) => ({
            key: item.key,
            label: item.label,
            children: item.children,
          }))}
        />
      </Card>
    </div>
  )
}
