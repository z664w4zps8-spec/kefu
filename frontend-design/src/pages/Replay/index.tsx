import { useEffect, useState } from 'react'
import { List, Tag, Timeline, Button, Empty, Badge, Spin, Popconfirm, message, Space } from 'antd'
import {
  PlayCircleOutlined,
  PauseCircleOutlined,
  StepForwardOutlined,
  StepBackwardOutlined,
  RobotOutlined,
  UserOutlined,
  ToolOutlined,
  ThunderboltOutlined,
  ClockCircleOutlined,
  DeleteOutlined,
  ReloadOutlined,
  DownloadOutlined,
} from '@ant-design/icons'
import { motion } from 'framer-motion'
import {
  useReplaySessions,
  useReplayTimeline,
  useReplayDetail,
  useDeleteReplaySession,
} from '@/hooks/useReplay'
import { replayService } from '@/services/replay.service'
import type { TimelineEvent } from '@/types/replay'

const typeConfig: Record<string, { icon: React.ReactNode; color: string; label: string }> = {
  message_received: { icon: <UserOutlined />, color: 'bg-blue-500', label: '用户消息' },
  agent_start: { icon: <RobotOutlined />, color: 'bg-purple-500', label: 'Agent 启动' },
  tool_call: { icon: <ToolOutlined />, color: 'bg-amber-500', label: '工具调用' },
  tool_result: { icon: <ToolOutlined />, color: 'bg-orange-500', label: '工具结果' },
  agent_end: { icon: <ThunderboltOutlined />, color: 'bg-emerald-500', label: 'Agent 完成' },
  compliance_check: { icon: <ClockCircleOutlined />, color: 'bg-cyan-500', label: '合规检查' },
  response_generated: { icon: <RobotOutlined />, color: 'bg-indigo-500', label: '最终回复' },
  state_update: { icon: <ThunderboltOutlined />, color: 'bg-slate-500', label: '状态更新' },
  error: { icon: <ClockCircleOutlined />, color: 'bg-red-500', label: '错误' },
}

const defaultConfig = { icon: <ClockCircleOutlined />, color: 'bg-gray-500', label: '未知' }

function formatTime(ts: number): string {
  if (ts < 1000) return `${Math.round(ts)}ms`
  return `${(ts / 1000).toFixed(1)}s`
}

function formatEventData(event: TimelineEvent): string {
  const data = event.data || {}
  if (event.event_type === 'message_received') {
    return String(data.message || '')
  }
  if (event.event_type === 'response_generated') {
    const intent = data.intent ? `意图: ${data.intent}\n` : ''
    return `${intent}${String(data.response || '')}`
  }
  if (event.event_type === 'compliance_check') {
    return data.passed ? '合规通过' : `合规未通过 ${JSON.stringify(data.details || {})}`
  }
  if (event.event_type === 'tool_call') {
    return `工具 ${data.tool || ''} ${JSON.stringify(data.arguments || {})}`
  }
  if (event.event_type === 'tool_result') {
    return `工具 ${data.tool || ''} → ${String(data.result || '').slice(0, 200)}`
  }
  if (event.event_type === 'agent_end' && data.intent) {
    return `intent=${data.intent}`
  }
  if (event.event_type === 'error') {
    return String(data.error || '')
  }
  const text = JSON.stringify(data)
  return text === '{}' ? '' : text.slice(0, 240)
}

export function ReplayPage() {
  const [selectedSession, setSelectedSession] = useState<string | null>(null)
  const [currentStep, setCurrentStep] = useState(0)
  const [isPlaying, setIsPlaying] = useState(false)
  const [exporting, setExporting] = useState(false)

  const { data: sessions, isLoading: sessionsLoading, refetch } = useReplaySessions(50)
  const { data: timelineData, isLoading: timelineLoading } = useReplayTimeline(selectedSession)
  const { data: detail } = useReplayDetail(selectedSession)
  const deleteMutation = useDeleteReplaySession()

  const events: TimelineEvent[] = timelineData?.events ?? []

  useEffect(() => {
    if (!isPlaying || events.length === 0) return
    if (currentStep >= events.length - 1) {
      setIsPlaying(false)
      return
    }
    const timer = window.setTimeout(() => {
      setCurrentStep((s) => Math.min(s + 1, events.length - 1))
    }, 900)
    return () => window.clearTimeout(timer)
  }, [isPlaying, currentStep, events.length])

  useEffect(() => {
    setIsPlaying(false)
    setCurrentStep(0)
  }, [selectedSession])

  const handleDelete = (sessionId: string) => {
    deleteMutation.mutate(sessionId, {
      onSuccess: () => {
        message.success('会话已删除')
        if (selectedSession === sessionId) setSelectedSession(null)
      },
    })
  }

  const handleExport = async () => {
    if (!selectedSession) return
    setExporting(true)
    try {
      const res = await replayService.exportSession(selectedSession)
      const blob = new Blob([res.json], { type: 'application/json;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `replay-${selectedSession.slice(0, 12)}.json`
      a.click()
      URL.revokeObjectURL(url)
      message.success('已导出 JSON')
    } catch {
      message.error('导出失败')
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="flex h-[calc(100vh-64px)] -m-6">
      <div className="w-80 border-r border-surface-100 bg-surface-50/50 flex flex-col">
        <div className="p-4 border-b border-surface-100 flex items-center justify-between">
          <h3 className="text-sm font-medium text-surface-700">会话列表</h3>
          <Button type="text" size="small" icon={<ReloadOutlined />} onClick={() => refetch()} />
        </div>
        <div className="flex-1 overflow-auto p-2">
          {sessionsLoading ? (
            <div className="flex items-center justify-center mt-12"><Spin /></div>
          ) : !sessions || sessions.length === 0 ? (
            <Empty description="暂无回放会话（对话后会出现）" className="mt-12" />
          ) : (
            <List
              dataSource={sessions}
              renderItem={(session) => (
                <List.Item
                  onClick={() => setSelectedSession(session.session_id)}
                  className={`!px-3 !py-3 rounded-xl cursor-pointer transition-all mb-1 ${
                    selectedSession === session.session_id
                      ? 'bg-primary-50 border border-primary-200'
                      : 'hover:bg-white border border-transparent'
                  }`}
                >
                  <List.Item.Meta
                    title={
                      <span className="text-sm font-medium text-surface-700 truncate block max-w-[200px]">
                        {session.preview || `${session.session_id.slice(0, 16)}...`}
                      </span>
                    }
                    description={
                      <div className="flex flex-col gap-1 text-xs text-surface-400">
                        <div className="flex items-center gap-2">
                          <span>{session.event_count} 事件</span>
                          <span>·</span>
                          <span>{formatTime(session.duration_ms)}</span>
                          {session.intent && <Tag className="!m-0 !text-[10px]">{session.intent}</Tag>}
                        </div>
                        <span className="font-mono truncate">{session.session_id.slice(0, 18)}</span>
                      </div>
                    }
                  />
                  <Popconfirm title="确认删除？" onConfirm={() => handleDelete(session.session_id)}>
                    <Button
                      type="text"
                      size="small"
                      danger
                      icon={<DeleteOutlined />}
                      onClick={(e) => e.stopPropagation()}
                    />
                  </Popconfirm>
                </List.Item>
              )}
            />
          )}
        </div>
      </div>

      <div className="flex-1 flex flex-col">
        {!selectedSession ? (
          <div className="flex-1 flex items-center justify-center">
            <Empty description="选择一个会话开始回放" />
          </div>
        ) : timelineLoading ? (
          <div className="flex-1 flex items-center justify-center"><Spin /></div>
        ) : events.length === 0 ? (
          <div className="flex-1 flex items-center justify-center">
            <Empty description="该会话暂无事件记录" />
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between px-6 py-3 border-b border-surface-100 bg-white gap-3 flex-wrap">
              <div className="flex items-center gap-2">
                <Button
                  type="text"
                  icon={<StepBackwardOutlined />}
                  onClick={() => {
                    setIsPlaying(false)
                    setCurrentStep(0)
                  }}
                />
                <Button
                  type="primary"
                  icon={isPlaying ? <PauseCircleOutlined /> : <PlayCircleOutlined />}
                  onClick={() => {
                    if (currentStep >= events.length - 1) setCurrentStep(0)
                    setIsPlaying((p) => !p)
                  }}
                  className="!rounded-full !w-10 !h-10 flex items-center justify-center"
                />
                <Button
                  type="text"
                  icon={<StepForwardOutlined />}
                  onClick={() => {
                    setIsPlaying(false)
                    setCurrentStep((s) => Math.min(s + 1, events.length - 1))
                  }}
                />
                <Button
                  type="text"
                  icon={<DownloadOutlined />}
                  loading={exporting}
                  onClick={handleExport}
                >
                  导出
                </Button>
              </div>
              <div className="flex items-center gap-3 flex-wrap">
                <span className="text-sm text-surface-500">
                  步骤 {currentStep + 1} / {events.length}
                </span>
                {detail && (
                  <Space size={4} wrap>
                    <Tag>错误 {detail.error_count}</Tag>
                    <Tag>工具 {detail.tool_call_count}</Tag>
                    {detail.intent && <Tag color="blue">{detail.intent}</Tag>}
                  </Space>
                )}
                <Badge status={isPlaying ? 'processing' : 'default'} text={isPlaying ? '播放中' : '已暂停'} />
              </div>
            </div>

            <div className="flex-1 overflow-auto p-6">
              <Timeline
                mode="left"
                items={events.slice(0, currentStep + 1).map((event, index) => {
                  const config = typeConfig[event.event_type] ?? defaultConfig
                  const body = formatEventData(event)
                  return {
                    color: index === currentStep ? '#3b82f6' : '#94a3b8',
                    dot: (
                      <div className={`w-8 h-8 rounded-full ${config.color} flex items-center justify-center`}>
                        <span className="text-white text-xs">{config.icon}</span>
                      </div>
                    ),
                    children: (
                      <motion.div
                        initial={{ opacity: 0, x: -10 }}
                        animate={{ opacity: 1, x: 0 }}
                        className={`bg-white rounded-xl border p-4 mb-2 ${
                          index === currentStep ? 'border-primary-200 shadow-md' : 'border-surface-100'
                        }`}
                      >
                        <div className="flex items-center gap-2 mb-2">
                          <Tag color="blue" className="!m-0">{config.label}</Tag>
                          {event.agent_name && <Tag className="!m-0">{event.agent_name}</Tag>}
                          <span className="text-xs text-surface-400 ml-auto">
                            +{formatTime(event.relative_time_ms)}
                          </span>
                        </div>
                        {body && (
                          <div className="text-sm text-surface-700 whitespace-pre-wrap break-words">
                            {body}
                          </div>
                        )}
                        {event.duration_ms > 0 && (
                          <div className="mt-2 text-xs text-surface-400">耗时: {formatTime(event.duration_ms)}</div>
                        )}
                      </motion.div>
                    ),
                  }
                })}
              />
            </div>
          </>
        )}
      </div>
    </div>
  )
}
