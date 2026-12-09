import { useMemo, useState } from 'react'
import {
  Card,
  Row,
  Col,
  Tag,
  Button,
  Modal,
  Form,
  Input,
  InputNumber,
  Select,
  message,
  Spin,
  Empty,
  List,
  Space,
} from 'antd'
import {
  SettingOutlined,
  ThunderboltOutlined,
  ApiOutlined,
  ReloadOutlined,
} from '@ant-design/icons'
import { motion } from 'framer-motion'
import { useTools, useCallTool, useToolLogs } from '@/hooks/useTools'
import { formatBeijingTime } from '@/utils/format'
import type { MCPTool, ToolCallResult } from '@/types/tools'

const PRESETS: Record<string, Record<string, unknown>> = {
  order_query: { order_id: 'ORD20260315001' },
  knowledge_search: { query: '库存盘点怎么操作？', top_k: 3 },
  ticket_create: {
    title: '工具页测试工单',
    description: '用户反馈销售订单审核问题未解决',
    priority: 'medium',
    category: 'order',
  },
  risk_check: { user_id: 'admin', action: 'inventory_adjust' },
}

export function ToolsPage() {
  const { data, isLoading, refetch } = useTools()
  const { data: logsData, refetch: refetchLogs } = useToolLogs(15)
  const callToolMutation = useCallTool()
  const [modalOpen, setModalOpen] = useState(false)
  const [selectedTool, setSelectedTool] = useState<MCPTool | null>(null)
  const [lastCall, setLastCall] = useState<ToolCallResult | null>(null)
  const [form] = Form.useForm()

  const tools = data?.tools ?? []
  const mode = data?.mode ?? 'mock'
  const logs = logsData?.logs ?? []
  const successCalls = useMemo(() => logs.filter((l) => l.success).length, [logs])
  const categories = useMemo(() => new Set(tools.map((t) => t.category)).size, [tools])

  const openDetail = (tool: MCPTool) => {
    setSelectedTool(tool)
    setLastCall(null)
    const props = tool.inputSchema?.properties ?? {}
    const initial: Record<string, unknown> = { ...(PRESETS[tool.name] || {}) }
    for (const [key, schema] of Object.entries(props)) {
      if (initial[key] === undefined && schema.default !== undefined) {
        initial[key] = schema.default
      }
    }
    form.setFieldsValue(initial)
    setModalOpen(true)
  }

  const handleTestTool = async () => {
    if (!selectedTool) return
    try {
      const values = await form.validateFields()
      const args: Record<string, unknown> = {}
      for (const [k, v] of Object.entries(values || {})) {
        if (v === undefined || v === null || v === '') continue
        args[k] = v
      }
      setLastCall(null)
      callToolMutation.mutate(
        { name: selectedTool.name, args },
        {
          onSuccess: (res) => {
            setLastCall(res)
            if (res.success) {
              message.success(`调用成功（${res.duration_ms.toFixed(1)}ms）`)
            } else {
              message.error(res.error || '调用失败')
            }
            refetchLogs()
          },
          onError: (err) => message.error(`调用失败: ${err.message}`),
        },
      )
    } catch {
      // 表单校验失败
    }
  }

  return (
    <div className="space-y-6">
      <Row gutter={[16, 16]}>
        <Col span={6}>
          <Card className="!rounded-xl text-center">
            <div className="text-2xl font-semibold text-primary-500">{tools.length}</div>
            <div className="text-sm text-surface-500 mt-1">工具总数</div>
          </Card>
        </Col>
        <Col span={6}>
          <Card className="!rounded-xl text-center">
            <div className="text-2xl font-semibold text-emerald-500">{successCalls}</div>
            <div className="text-sm text-surface-500 mt-1">近期成功调用</div>
          </Card>
        </Col>
        <Col span={6}>
          <Card className="!rounded-xl text-center">
            <div className="text-2xl font-semibold text-amber-500">{categories}</div>
            <div className="text-sm text-surface-500 mt-1">分类数</div>
          </Card>
        </Col>
        <Col span={6}>
          <Card className="!rounded-xl text-center">
            <div className="flex items-center justify-center gap-2">
              <Tag color={mode === 'real' ? 'green' : 'blue'}>{mode}</Tag>
              <Button type="text" size="small" icon={<ReloadOutlined />} onClick={() => { refetch(); refetchLogs() }} />
            </div>
            <div className="text-sm text-surface-500 mt-1">运行模式</div>
          </Card>
        </Col>
      </Row>

      {isLoading ? (
        <div className="flex items-center justify-center py-20"><Spin /></div>
      ) : tools.length === 0 ? (
        <Empty description="暂无工具" />
      ) : (
        <Row gutter={[16, 16]}>
          {tools.map((tool, index) => (
            <Col xs={24} md={12} lg={8} key={tool.name}>
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: index * 0.05 }}
              >
                <Card
                  className="!rounded-xl !border-surface-200 hover:!shadow-md transition-all"
                  title={
                    <div className="flex items-center gap-2">
                      <ApiOutlined className="text-primary-500" />
                      <span className="font-mono text-sm">{tool.name}</span>
                    </div>
                  }
                  extra={tool.requires_auth ? <Tag color="orange">需认证</Tag> : null}
                >
                  <div className="space-y-3">
                    <p className="text-sm text-surface-600 line-clamp-2">{tool.description}</p>
                    <div className="flex flex-wrap gap-1">
                      <Tag color="blue">{tool.category}</Tag>
                      {(tool.inputSchema?.required || []).map((req) => (
                        <Tag key={req} color="purple">{req}</Tag>
                      ))}
                    </div>
                    <Button
                      type="text"
                      size="small"
                      icon={<SettingOutlined />}
                      onClick={() => openDetail(tool)}
                      className="!w-full"
                    >
                      查看 / 测试
                    </Button>
                  </div>
                </Card>
              </motion.div>
            </Col>
          ))}
        </Row>
      )}

      <Card title="最近调用" className="!rounded-xl" extra={<Tag>{logs.length} 条</Tag>}>
        {logs.length === 0 ? (
          <Empty description="暂无调用记录，在上方打开工具并测试" />
        ) : (
          <List
            dataSource={logs}
            renderItem={(item) => (
              <List.Item>
                <List.Item.Meta
                  title={
                    <Space>
                      <span className="font-mono text-sm">{item.tool_name}</span>
                      <Tag color={item.success ? 'green' : 'red'}>{item.success ? '成功' : '失败'}</Tag>
                    </Space>
                  }
                  description={
                    <span className="text-xs text-surface-400">
                      {item.duration_ms.toFixed(1)}ms · {formatBeijingTime(item.timestamp)}
                      {item.error ? ` · ${item.error}` : ''}
                    </span>
                  }
                />
              </List.Item>
            )}
          />
        )}
      </Card>

      <Modal
        title={selectedTool?.name}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        footer={null}
        width={640}
        destroyOnClose
      >
        {selectedTool && (
          <div className="space-y-4 mt-4">
            <div className="text-sm text-surface-600">{selectedTool.description}</div>

            <Form form={form} layout="vertical">
              {Object.entries(selectedTool.inputSchema?.properties || {}).map(([key, prop]) => {
                const required = (selectedTool.inputSchema?.required || []).includes(key)
                const label = prop.description || key
                if (prop.enum?.length) {
                  return (
                    <Form.Item
                      key={key}
                      name={key}
                      label={label}
                      rules={required ? [{ required: true, message: `请填写 ${key}` }] : undefined}
                    >
                      <Select
                        allowClear={!required}
                        options={prop.enum.map((v) => ({ value: v, label: v }))}
                        placeholder={key}
                      />
                    </Form.Item>
                  )
                }
                if (prop.type === 'integer' || prop.type === 'number') {
                  return (
                    <Form.Item
                      key={key}
                      name={key}
                      label={label}
                      rules={required ? [{ required: true, message: `请填写 ${key}` }] : undefined}
                    >
                      <InputNumber className="!w-full" placeholder={key} />
                    </Form.Item>
                  )
                }
                return (
                  <Form.Item
                    key={key}
                    name={key}
                    label={label}
                    rules={required ? [{ required: true, message: `请填写 ${key}` }] : undefined}
                  >
                    <Input placeholder={key} />
                  </Form.Item>
                )
              })}
            </Form>

            <div className="flex gap-2">
              <Button
                type="primary"
                icon={<ThunderboltOutlined />}
                onClick={handleTestTool}
                loading={callToolMutation.isPending}
              >
                测试调用
              </Button>
              {PRESETS[selectedTool.name] && (
                <Button
                  onClick={() => form.setFieldsValue(PRESETS[selectedTool.name])}
                >
                  填入示例参数
                </Button>
              )}
            </div>

            {lastCall && (
              <div>
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-sm font-medium text-surface-700">调用结果</span>
                  <Tag color={lastCall.success ? 'green' : 'red'}>
                    {lastCall.success ? 'success' : 'failed'}
                  </Tag>
                  <span className="text-xs text-surface-400">{lastCall.duration_ms.toFixed(1)}ms</span>
                </div>
                <div className="bg-surface-900 rounded-lg p-4 font-mono text-sm text-green-400 whitespace-pre-wrap break-words">
                  {lastCall.success
                    ? JSON.stringify(lastCall.result, null, 2)
                    : (lastCall.error || '未知错误')}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}
