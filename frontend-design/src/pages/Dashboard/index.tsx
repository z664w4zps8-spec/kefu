import { Row, Col, Card, Statistic, Tag, List, Spin, Empty } from 'antd'
import {
  MessageOutlined,
  ClockCircleOutlined,
  CheckCircleOutlined,
  RobotOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons'
import ReactECharts from 'echarts-for-react'
import { motion } from 'framer-motion'
import { useMetrics } from '@/hooks/useSystem'
import { formatBeijingTime } from '@/utils/format'

const AGENT_LABELS: Record<string, string> = {
  supervisor: 'Supervisor',
  intent_router: '意图识别',
  knowledge_rag: '知识检索',
  ticket_handler: '工单处理',
  compliance_checker: '合规审查',
}

export function DashboardPage() {
  const { data: metrics, isLoading } = useMetrics(15_000)
  const overview = metrics?.overview
  const agentMetrics = metrics?.agent_metrics ?? {}
  const toolLogs = metrics?.tool_call_log ?? []

  const totalRequests = overview?.total_requests ?? 0
  const avgLatencySec = overview?.avg_latency_ms
    ? Number((overview.avg_latency_ms / 1000).toFixed(1))
    : 0
  const successPct = overview?.success_rate != null
    ? Number((overview.success_rate * 100).toFixed(1))
    : 0
  const activeTools = overview?.active_tools ?? 0
  const registeredTools = overview?.registered_tools ?? 0

  const agentKeys = Object.keys(agentMetrics)
  const agentLabels = agentKeys.map((k) => AGENT_LABELS[k] ?? k)

  const stats = [
    {
      title: '对话请求数',
      value: totalRequests,
      suffix: '',
      icon: <MessageOutlined />,
      color: '#3b82f6',
    },
    {
      title: '平均端到端延迟',
      value: avgLatencySec,
      suffix: 's',
      icon: <ClockCircleOutlined />,
      color: '#8b5cf6',
    },
    {
      title: '请求成功率',
      value: successPct,
      suffix: '%',
      icon: <CheckCircleOutlined />,
      color: '#10b981',
    },
    {
      title: '活跃工具',
      value: activeTools,
      suffix: registeredTools > 0 ? `/ ${registeredTools}` : '',
      icon: <ThunderboltOutlined />,
      color: '#f59e0b',
    },
  ]

  const agentLatencyOption = {
    tooltip: { trigger: 'axis' },
    grid: { top: 20, right: 20, bottom: 30, left: 50 },
    xAxis: {
      type: 'category',
      data: agentLabels,
      axisLine: { lineStyle: { color: '#e2e8f0' } },
      axisLabel: { color: '#94a3b8', fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      name: 'ms',
      axisLine: { show: false },
      splitLine: { lineStyle: { color: '#f1f5f9' } },
      axisLabel: { color: '#94a3b8' },
    },
    series: [
      {
        type: 'bar',
        data: agentKeys.map((k) => agentMetrics[k]?.avg_duration_ms ?? 0),
        barWidth: 24,
        itemStyle: {
          borderRadius: [6, 6, 0, 0],
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: '#8b5cf6' },
              { offset: 1, color: '#a78bfa' },
            ],
          },
        },
      },
    ],
  }

  const agentCallsOption = {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, textStyle: { color: '#94a3b8' } },
    series: [
      {
        type: 'pie',
        radius: ['50%', '75%'],
        center: ['50%', '45%'],
        label: { show: false },
        data: agentKeys.map((name, idx) => ({
          value: agentMetrics[name]?.total_calls ?? 0,
          name: AGENT_LABELS[name] ?? name,
          itemStyle: { color: ['#3b82f6', '#8b5cf6', '#10b981', '#f59e0b', '#ef4444'][idx % 5] },
        })),
      },
    ],
  }

  return (
    <div className="space-y-6">
      <Row gutter={[16, 16]}>
        {stats.map((stat, index) => (
          <Col xs={24} sm={12} lg={6} key={stat.title}>
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: index * 0.1 }}
            >
              <Card className="!rounded-xl !border-surface-200 hover:!shadow-md transition-shadow">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="text-sm text-surface-500 mb-1">{stat.title}</div>
                    <Statistic
                      value={stat.value}
                      suffix={stat.suffix}
                      valueStyle={{ fontSize: 28, fontWeight: 600, color: stat.color }}
                      precision={stat.suffix === '%' || stat.suffix === 's' ? 1 : 0}
                    />
                  </div>
                  <div
                    className="w-11 h-11 rounded-xl flex items-center justify-center text-lg"
                    style={{ backgroundColor: `${stat.color}15`, color: stat.color }}
                  >
                    {stat.icon}
                  </div>
                </div>
              </Card>
            </motion.div>
          </Col>
        ))}
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={16}>
          <Card title="业务 Agent 平均延迟" className="!rounded-xl !border-surface-200">
            {isLoading ? (
              <div className="flex items-center justify-center h-[300px]">
                <Spin />
              </div>
            ) : agentKeys.length === 0 ? (
              <div className="flex items-center justify-center h-[300px]">
                <Empty description="暂无 Agent 数据（发起对话后出现）" />
              </div>
            ) : (
              <ReactECharts option={agentLatencyOption} style={{ height: 300 }} />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={8}>
          <Card title="业务 Agent 调用分布" className="!rounded-xl !border-surface-200">
            {isLoading ? (
              <div className="flex items-center justify-center h-[300px]">
                <Spin />
              </div>
            ) : agentKeys.length === 0 ? (
              <div className="flex items-center justify-center h-[300px]">
                <Empty description="暂无数据" />
              </div>
            ) : (
              <ReactECharts option={agentCallsOption} style={{ height: 300 }} />
            )}
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col span={24}>
          <Card
            title="工具调用日志"
            className="!rounded-xl !border-surface-200"
            extra={<RobotOutlined className="text-primary-500" />}
          >
            {isLoading ? (
              <div className="flex items-center justify-center py-8">
                <Spin />
              </div>
            ) : toolLogs.length === 0 ? (
              <Empty description="暂无工具调用记录" />
            ) : (
              <List
                dataSource={toolLogs}
                renderItem={(item) => (
                  <List.Item className="!px-0">
                    <List.Item.Meta
                      title={
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-mono text-surface-700">{item.tool_name}</span>
                          <Tag color={item.success ? 'green' : 'red'}>{item.success ? '成功' : '失败'}</Tag>
                        </div>
                      }
                      description={
                        <span className="text-xs text-surface-400">
                          {item.duration_ms.toFixed(0)}ms · {formatBeijingTime(item.timestamp)}
                        </span>
                      }
                    />
                    {item.error && (
                      <Tag color="red">{item.error}</Tag>
                    )}
                  </List.Item>
                )}
              />
            )}
          </Card>
        </Col>
      </Row>
    </div>
  )
}
