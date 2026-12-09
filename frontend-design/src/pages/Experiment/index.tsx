import { useMemo, useState } from 'react'
import {
  Card,
  Table,
  Tag,
  Button,
  Space,
  Statistic,
  Row,
  Col,
  Modal,
  Form,
  Input,
  InputNumber,
  Switch,
  message,
  Empty,
  Drawer,
  Descriptions,
  Divider,
  Select,
} from 'antd'
import {
  PlusOutlined,
  PlayCircleOutlined,
  PauseCircleOutlined,
  StopOutlined,
  BarChartOutlined,
  ExperimentOutlined,
  ReloadOutlined,
  MinusCircleOutlined,
} from '@ant-design/icons'
import type { ColumnsType } from 'antd/es/table'
import {
  useExperiments,
  useCreateExperiment,
  useExperimentLifecycle,
  useExperimentDetail,
  useExperimentComparison,
} from '@/hooks/useExperiments'
import { formatBeijingDate } from '@/utils/format'
import type { ExperimentListItem } from '@/types/experiment'

interface ComparisonRow {
  key: string
  arm: string
  is_control: boolean
  metric: string
  mean: number | string
  count: number
  std: number | string
  significance: string
}

const statusConfig: Record<string, { color: string; label: string }> = {
  draft: { color: 'default', label: '草稿' },
  running: { color: 'green', label: '运行中' },
  paused: { color: 'orange', label: '已暂停' },
  completed: { color: 'blue', label: '已完成' },
}

const defaultStatus = { color: 'default', label: '未知' }
const METRIC_OPTIONS = [
  { value: 'conversion', label: 'conversion（对话成功）' },
  { value: 'aht', label: 'aht（端到端耗时 ms）' },
  { value: 'satisfaction', label: 'satisfaction（满意度）' },
]

export function ExperimentPage() {
  const [modalOpen, setModalOpen] = useState(false)
  const [detailId, setDetailId] = useState<string | null>(null)
  const [form] = Form.useForm()

  const { data: experiments, isLoading, refetch } = useExperiments()
  const createMutation = useCreateExperiment()
  const lifecycleMutation = useExperimentLifecycle()
  const { data: detail, isLoading: detailLoading } = useExperimentDetail(detailId)
  const { data: comparison, isLoading: comparisonLoading } = useExperimentComparison(detailId)

  const handleLifecycle = (id: string, action: 'start' | 'pause' | 'stop') => {
    lifecycleMutation.mutate(
      { id, action },
      { onSuccess: (res) => message.success(res.message) },
    )
  }

  const handleCreate = () => {
    form.validateFields().then((values) => {
      const arms = (values.arms || []).map((a: {
        name: string
        traffic_percent: number
        is_control?: boolean
        reply_prefix?: string
        reply_suffix?: string
      }) => ({
        name: a.name,
        traffic_percent: Number(a.traffic_percent),
        is_control: !!a.is_control,
        config: {
          ...(a.reply_prefix ? { reply_prefix: a.reply_prefix } : {}),
          ...(a.reply_suffix ? { reply_suffix: a.reply_suffix } : {}),
        },
      }))
      const trafficSum = arms.reduce((s: number, a: { traffic_percent: number }) => s + a.traffic_percent, 0)
      if (Math.abs(trafficSum - 100) > 0.01) {
        message.error(`流量总和须为 100%，当前 ${trafficSum}%`)
        return
      }
      createMutation.mutate(
        {
          name: values.name,
          description: values.description || '',
          arms,
          metrics: values.metrics || ['conversion', 'aht', 'satisfaction'],
        },
        {
          onSuccess: () => {
            message.success('实验创建成功')
            setModalOpen(false)
            form.resetFields()
          },
        },
      )
    })
  }

  const openCreate = () => {
    form.setFieldsValue({
      metrics: ['conversion', 'aht', 'satisfaction'],
      arms: [
        { name: 'control', traffic_percent: 50, is_control: true, reply_prefix: '' },
        { name: 'treatment', traffic_percent: 50, is_control: false, reply_prefix: '【实验组】' },
      ],
    })
    setModalOpen(true)
  }

  const columns: ColumnsType<ExperimentListItem> = [
    {
      title: '实验名称',
      dataIndex: 'name',
      render: (text: string) => (
        <div className="flex items-center gap-2">
          <ExperimentOutlined className="text-primary-500" />
          <span className="font-medium text-surface-700">{text}</span>
        </div>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (status: string) => {
        const config = statusConfig[status] ?? defaultStatus
        return <Tag color={config.color}>{config.label}</Tag>
      },
    },
    {
      title: '实验组数',
      dataIndex: 'arms_count',
      width: 100,
      render: (count: number) => <span className="text-surface-600">{count}</span>,
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      width: 180,
      render: (text: string) => (
        <span className="text-xs text-surface-500">{formatBeijingDate(text)}</span>
      ),
    },
    {
      title: '操作',
      width: 220,
      render: (_, record) => (
        <Space wrap>
          {record.status !== 'running' && record.status !== 'completed' && (
            <Button
              type="text"
              size="small"
              icon={<PlayCircleOutlined />}
              onClick={() => handleLifecycle(record.id, 'start')}
              loading={lifecycleMutation.isPending}
            >
              启动
            </Button>
          )}
          {record.status === 'running' && (
            <Button
              type="text"
              size="small"
              icon={<PauseCircleOutlined />}
              onClick={() => handleLifecycle(record.id, 'pause')}
              loading={lifecycleMutation.isPending}
            >
              暂停
            </Button>
          )}
          {record.status !== 'completed' && record.status !== 'draft' && (
            <Button
              type="text"
              size="small"
              danger
              icon={<StopOutlined />}
              onClick={() => handleLifecycle(record.id, 'stop')}
              loading={lifecycleMutation.isPending}
            >
              结束
            </Button>
          )}
          <Button
            type="text"
            size="small"
            icon={<BarChartOutlined />}
            onClick={() => setDetailId(record.id)}
          >
            详情
          </Button>
        </Space>
      ),
    },
  ]

  const runningCount = (experiments ?? []).filter((e) => e.status === 'running').length
  const completedCount = (experiments ?? []).filter((e) => e.status === 'completed').length
  const totalArms = (experiments ?? []).reduce((sum, e) => sum + e.arms_count, 0)

  const comparisonRows = useMemo(() => {
    if (!comparison?.arms) return []
    return comparison.arms.flatMap<ComparisonRow>((arm) => {
      const metricNames = Object.keys(arm.metrics || {})
      if (metricNames.length === 0) {
        return [{
          key: `${arm.name}-empty`,
          arm: arm.name,
          is_control: arm.is_control,
          metric: '-',
          mean: '-',
          count: 0,
          std: '-',
          significance: '-',
        }]
      }
      return metricNames.map((metric) => {
        const m = arm.metrics[metric]
        const sig = arm.vs_control?.[metric]
        let significance = arm.is_control ? '对照组' : '-'
        if (sig) {
          if (!sig.sample_ok) significance = '样本不足'
          else significance = sig.significant
            ? `显著 (p=${sig.p_value}) Δ=${sig.mean_diff}`
            : `不显著 (p=${sig.p_value})`
        }
        return {
          key: `${arm.name}-${metric}`,
          arm: arm.name,
          is_control: arm.is_control,
          metric,
          mean: m?.mean ?? '-',
          count: m?.count ?? m?.n ?? 0,
          std: m?.std ?? '-',
          significance,
        }
      })
    })
  }, [comparison])

  return (
    <div className="space-y-6">
      <Row gutter={[16, 16]}>
        <Col span={6}>
          <Card className="!rounded-xl text-center">
            <Statistic title="运行中实验" value={runningCount} valueStyle={{ color: '#10b981' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card className="!rounded-xl text-center">
            <Statistic title="已完成实验" value={completedCount} valueStyle={{ color: '#3b82f6' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card className="!rounded-xl text-center">
            <Statistic title="总实验组" value={totalArms} valueStyle={{ color: '#8b5cf6' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card className="!rounded-xl text-center">
            <Statistic title="实验总数" value={experiments?.length ?? 0} valueStyle={{ color: '#f59e0b' }} />
          </Card>
        </Col>
      </Row>

      <Card
        title="A/B 实验列表"
        className="!rounded-xl"
        extra={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={() => refetch()}>刷新</Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate} className="!bg-primary-500">
              新建实验
            </Button>
          </Space>
        }
      >
        <AlertTip />
        <Table
          columns={columns}
          dataSource={experiments ?? []}
          rowKey="id"
          loading={isLoading}
          locale={{ emptyText: <Empty description="暂无实验" /> }}
          pagination={{ pageSize: 10, showTotal: (total) => `共 ${total} 条` }}
        />
      </Card>

      <Modal
        title="新建实验"
        open={modalOpen}
        onCancel={() => {
          setModalOpen(false)
          form.resetFields()
        }}
        onOk={handleCreate}
        confirmLoading={createMutation.isPending}
        width={720}
        destroyOnClose
      >
        <Form form={form} layout="vertical" className="mt-4">
          <Form.Item name="name" label="实验名称" rules={[{ required: true, message: '请输入实验名称' }]}>
            <Input placeholder="输入实验名称" />
          </Form.Item>
          <Form.Item name="description" label="实验描述">
            <Input.TextArea rows={2} placeholder="描述实验目的和假设" />
          </Form.Item>
          <Form.Item name="metrics" label="关注指标">
            <Select mode="multiple" options={METRIC_OPTIONS} placeholder="选择指标" />
          </Form.Item>

          <Form.List name="arms">
            {(fields, { add, remove }) => (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="font-medium">实验组（流量合计 100%）</span>
                  <Button
                    type="dashed"
                    size="small"
                    onClick={() => add({ name: `arm_${fields.length + 1}`, traffic_percent: 0, is_control: false })}
                  >
                    添加组
                  </Button>
                </div>
                {fields.map((field) => (
                  <Card key={field.key} size="small" className="!bg-surface-50">
                    <div className="grid grid-cols-2 gap-3">
                      <Form.Item
                        {...field}
                        name={[field.name, 'name']}
                        label="组名"
                        rules={[{ required: true, message: '必填' }]}
                      >
                        <Input placeholder="control / treatment" />
                      </Form.Item>
                      <Form.Item
                        {...field}
                        name={[field.name, 'traffic_percent']}
                        label="流量 %"
                        rules={[{ required: true, message: '必填' }]}
                      >
                        <InputNumber min={0} max={100} className="!w-full" />
                      </Form.Item>
                      <Form.Item {...field} name={[field.name, 'is_control']} label="对照组" valuePropName="checked">
                        <Switch />
                      </Form.Item>
                      <div className="flex items-end justify-end pb-6">
                        {fields.length > 1 && (
                          <Button type="text" danger icon={<MinusCircleOutlined />} onClick={() => remove(field.name)}>
                            删除
                          </Button>
                        )}
                      </div>
                      <Form.Item {...field} name={[field.name, 'reply_prefix']} label="回复前缀（写入对话）">
                        <Input placeholder="可选，如【实验组】" />
                      </Form.Item>
                      <Form.Item {...field} name={[field.name, 'reply_suffix']} label="回复后缀">
                        <Input placeholder="可选" />
                      </Form.Item>
                    </div>
                  </Card>
                ))}
              </div>
            )}
          </Form.List>
        </Form>
      </Modal>

      <Drawer
        title="实验详情与对比"
        width={720}
        open={!!detailId}
        onClose={() => setDetailId(null)}
        destroyOnClose
      >
        {detailLoading || comparisonLoading ? (
          <Empty description="加载中..." />
        ) : !detail ? (
          <Empty description="实验不存在" />
        ) : (
          <>
            <Descriptions column={2} size="small">
              <Descriptions.Item label="名称">{detail.name}</Descriptions.Item>
              <Descriptions.Item label="状态">
                <Tag color={(statusConfig[detail.status] ?? defaultStatus).color}>
                  {(statusConfig[detail.status] ?? defaultStatus).label}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="描述" span={2}>{detail.description || '-'}</Descriptions.Item>
              <Descriptions.Item label="指标" span={2}>{(detail.metrics || []).join(', ') || '-'}</Descriptions.Item>
              <Descriptions.Item label="创建">{formatBeijingDate(detail.created_at)}</Descriptions.Item>
              <Descriptions.Item label="启动">{detail.started_at ? formatBeijingDate(detail.started_at) : '-'}</Descriptions.Item>
            </Descriptions>

            <Divider>实验组配置</Divider>
            <Table
              size="small"
              pagination={false}
              rowKey="name"
              dataSource={detail.arms}
              columns={[
                { title: '组名', dataIndex: 'name' },
                {
                  title: '类型',
                  dataIndex: 'is_control',
                  render: (v: boolean) => (v ? <Tag>对照</Tag> : <Tag color="purple">实验</Tag>),
                },
                { title: '流量%', dataIndex: 'traffic_percent' },
                {
                  title: '配置',
                  dataIndex: 'config',
                  render: (cfg: Record<string, unknown>) => (
                    <span className="text-xs font-mono text-surface-500">
                      {cfg && Object.keys(cfg).length ? JSON.stringify(cfg) : '-'}
                    </span>
                  ),
                },
              ]}
            />

            <Divider>指标对比（对话会自动记 conversion / aht）</Divider>
            <Table
              size="small"
              pagination={false}
              rowKey="key"
              dataSource={comparisonRows}
              locale={{ emptyText: <Empty description="暂无指标，请先启动实验并产生对话" /> }}
              columns={[
                {
                  title: '组',
                  dataIndex: 'arm',
                  render: (v: string, row: { is_control: boolean }) => (
                    <span>{v}{row.is_control ? '（对照）' : ''}</span>
                  ),
                },
                { title: '指标', dataIndex: 'metric' },
                { title: '均值', dataIndex: 'mean' },
                { title: '样本', dataIndex: 'count' },
                { title: '标准差', dataIndex: 'std' },
                { title: '相对对照显著性', dataIndex: 'significance', width: 220 },
              ]}
            />
          </>
        )}
      </Drawer>
    </div>
  )
}

function AlertTip() {
  return (
    <div className="mb-4 text-sm text-surface-500">
      启动后，对话请求会按用户 ID 稳定分流到实验组；自动记录 conversion（合规通过=1）与 aht（耗时 ms）。
      实验组可配置回复前缀/后缀以验证分流是否生效。数据落盘至后端 experiments.json。
    </div>
  )
}
