import { useState, useRef, useEffect, useCallback } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  SendOutlined,
  MoreOutlined,
  CopyOutlined,
  ReloadOutlined,
  RobotOutlined,
} from '@ant-design/icons'
import { Input, Button, Dropdown, Tooltip, Spin, Empty, Avatar, Tag, message } from 'antd'
import { motion, AnimatePresence } from 'framer-motion'
import { useQueryClient } from '@tanstack/react-query'
import { useSSE } from '@/hooks/useSSE'
import { useChatHistory, useChatSessions, useDeleteSession, useRuntimeInfo } from '@/hooks/useChat'
import { useAuthStore } from '@/store/auth'
import { MessageBubble } from './MessageBubble'
import { parseAnswerMode, parseCitations, type AnswerMode, type Citation } from '@/types/chat'
import { SessionList } from './SessionList'

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: number
  agent?: string
  tools?: string[]
  isStreaming?: boolean
  citations?: Citation[]
  knowledgeVersion?: string
  answerMode?: AnswerMode
}

export interface Session {
  id: string
  title: string
  lastMessage: string
  updatedAt: number
  messageCount: number
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api'

function parseTs(value?: string): number {
  if (!value) return Date.now()
  const t = Date.parse(value)
  return Number.isNaN(t) ? Date.now() : t
}

export function ChatPage() {
  const [messageApi, messageContext] = message.useMessage()
  const [activeSession, setActiveSession] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [inputValue, setInputValue] = useState('')
  const [sessionFilter, setSessionFilter] = useState('')
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const streamingRef = useRef(false)
  const streamSessionRef = useRef<string | null>(null)
  const streamMessageRef = useRef<string | null>(null)
  const location = useLocation()
  const navigate = useNavigate()
  const user = useAuthStore((s) => s.user)
  const qc = useQueryClient()
  const userId = user?.id || 'anonymous'

  const { data: sessionsData, isLoading: sessionsLoading, refetch: refetchSessions } = useChatSessions(userId)
  const { data: historyData, isLoading: historyLoading, refetch: refetchHistory } = useChatHistory(activeSession)
  const { data: runtime, isError: runtimeError } = useRuntimeInfo()
  const deleteSessionMutation = useDeleteSession()

  // 全局搜索跳转会话：navigate('/', { state: { sessionId } })
  useEffect(() => {
    const sid = (location.state as { sessionId?: string } | null)?.sessionId
    if (sid) {
      setActiveSession(sid)
      window.history.replaceState({}, document.title)
    }
  }, [location.state])

  const sessions: Session[] = (sessionsData?.sessions ?? []).map((s) => ({
    id: s.session_id,
    title: s.title || '新会话',
    lastMessage: s.last_message || '',
    updatedAt: parseTs(s.updated_at),
    messageCount: s.message_count || 0,
  }))

  const filteredSessions = sessionFilter.trim()
    ? sessions.filter(
        (s) =>
          s.title.includes(sessionFilter.trim()) ||
          s.lastMessage.includes(sessionFilter.trim()),
      )
    : sessions

  useEffect(() => {
    if (!activeSession || streamingRef.current) return
    if (historyData?.messages) {
      const msgs = historyData.messages
        .filter((m) => m.role === 'user' || m.role === 'assistant')
        .map((m, i) => ({
          id: `hist-${activeSession}-${i}`,
          role: m.role as 'user' | 'assistant',
          content: m.content,
          timestamp: m.timestamp
            ? typeof m.timestamp === 'number'
              ? m.timestamp
              : parseTs(String(m.timestamp))
            : Date.now() - (historyData.messages.length - i) * 60_000,
          agent: m.agent_name,
          tools: m.tool_calls,
          citations: parseCitations(m.citations),
          knowledgeVersion: m.knowledge_version,
          answerMode: parseAnswerMode(m.answer_mode),
        }))
      setMessages(msgs)
    }
  }, [historyData, activeSession])

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  useEffect(() => {
    scrollToBottom()
  }, [messages, scrollToBottom])

  const { isStreaming, currentAgent, connect: sseConnect, disconnect: sseDisconnect } = useSSE({
    onSession: (sessionId) => {
      streamSessionRef.current = sessionId
      setActiveSession(sessionId)
    },
    onToken: (text) => {
      const messageId = streamMessageRef.current
      setMessages((prev) => {
        return prev.map((m) => m.id === messageId && m.isStreaming
          ? { ...m, content: m.content + text }
          : m)
      })
    },
    onAgentStart: (agentName) => {
      const messageId = streamMessageRef.current
      setMessages((prev) => {
        return prev.map((m) => m.id === messageId && m.isStreaming
          ? { ...m, agent: agentName }
          : m)
      })
    },
    onFinal: (data) => {
      const messageId = streamMessageRef.current
      setMessages((prev) =>
        prev.map((m) =>
          m.id === messageId && m.isStreaming
            ? {
                ...m,
                isStreaming: false,
                content: typeof data.response === 'string' ? data.response : m.content,
                citations: parseCitations(data.citations),
                knowledgeVersion: typeof data.knowledge_version === 'string' ? data.knowledge_version : undefined,
                answerMode: parseAnswerMode(data.answer_mode),
              }
            : m,
        ),
      )
    },
    onDone: (data) => {
      streamingRef.current = false
      void qc.invalidateQueries({ queryKey: ['sessions'] })
      const sessionId = typeof data.session_id === 'string' ? data.session_id : streamSessionRef.current
      if (sessionId) void qc.invalidateQueries({ queryKey: ['history', sessionId] })
      if (!Array.isArray(data.citations) && typeof data.knowledge_version !== 'string' && !parseAnswerMode(data.answer_mode)) return
      const messageId = streamMessageRef.current
      setMessages((prev) => prev.map((m) => m.id === messageId ? {
        ...m,
        citations: Array.isArray(data.citations) ? parseCitations(data.citations) : m.citations,
        knowledgeVersion: typeof data.knowledge_version === 'string' ? data.knowledge_version : m.knowledgeVersion,
        answerMode: parseAnswerMode(data.answer_mode) ?? m.answerMode,
      } : m))
    },
    onError: (error) => {
      streamingRef.current = false
      messageApi.error(`流式响应错误: ${error}`)
      const messageId = streamMessageRef.current
      setMessages((prev) => prev.filter((m) => m.id !== messageId || !m.isStreaming))
    },
    onClose: () => {
      if (streamingRef.current) {
        streamingRef.current = false
        setMessages((prev) => prev.map((m) => m.isStreaming ? { ...m, isStreaming: false } : m))
        messageApi.warning('连接已中断，请重试')
      }
      void refetchSessions()
    },
  })

  const handleSend = async () => {
    if (!inputValue.trim() || isStreaming || streamingRef.current) return

    const text = inputValue.trim()
    const userMessage: Message = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: text,
      timestamp: Date.now(),
    }

    const assistantMessage: Message = {
      id: `assistant-${Date.now()}`,
      role: 'assistant',
      content: '',
      timestamp: Date.now(),
      isStreaming: true,
    }

    setMessages((prev) => [...prev, userMessage, assistantMessage])
    setInputValue('')

    streamingRef.current = true
    streamSessionRef.current = activeSession
    streamMessageRef.current = assistantMessage.id
    sseConnect(`${BASE_URL}/chat/stream`, {
      message: text,
      user_id: userId,
      session_id: activeSession,
    })
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void handleSend()
    }
  }

  const handleNewSession = () => {
    setActiveSession(null)
    setMessages([])
  }

  const handleCopy = async () => {
    const text = messages
      .filter((m) => m.role === 'user' || m.role === 'assistant')
      .map((m) => `${m.role === 'user' ? '用户' : '助手'}: ${m.content}`)
      .join('\n\n')
    if (!text) {
      messageApi.warning('暂无对话可复制')
      return
    }
    try {
      await navigator.clipboard.writeText(text)
      messageApi.success('已复制对话')
    } catch {
      messageApi.error('复制失败')
    }
  }

  const handleExport = () => {
    if (!messages.length) {
      messageApi.warning('暂无对话可导出')
      return
    }
    const payload = {
      session_id: activeSession,
      exported_at: new Date().toISOString(),
      messages: messages.map(({ role, content, timestamp, agent, citations, knowledgeVersion, answerMode }) => ({
        role,
        content,
        timestamp,
        agent,
        citations,
        knowledge_version: knowledgeVersion,
        answer_mode: answerMode,
      })),
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `chat-${activeSession || 'draft'}-${Date.now()}.json`
    a.click()
    URL.revokeObjectURL(url)
    messageApi.success('已导出')
  }

  const handleClear = () => {
    if (!activeSession) {
      setMessages([])
      return
    }
    deleteSessionMutation.mutate(
      { sessionId: activeSession, userId },
      {
        onSuccess: () => {
          setMessages([])
          setActiveSession(null)
          messageApi.success('会话已清空')
          void refetchSessions()
        },
      },
    )
  }

  const statusText = isStreaming
    ? currentAgent
      ? '正在查找并整理答案...'
      : '生成中...'
    : runtime?.status === 'ready'
      ? '在线'
      : runtime?.status || '连接中'

  const modelLabel = runtimeError
    ? '模型状态不可用'
    : runtime?.model_configured === false
      ? '未配置模型'
      : runtime?.model_name || '模型状态加载中'
  const modelConfigured = runtime?.model_configured === true

  return (
    <div className="flex h-[calc(100vh-64px)] -m-6">
      {messageContext}
      <SessionList
        sessions={filteredSessions}
        activeId={activeSession}
        onSelect={setActiveSession}
        onNew={handleNewSession}
        loading={sessionsLoading}
        disabled={isStreaming}
        filter={sessionFilter}
        onFilterChange={setSessionFilter}
      />

      <div className="flex-1 flex flex-col bg-white">
        <div className="flex items-center justify-between px-6 h-14 border-b border-surface-100">
          <div className="flex items-center gap-3">
            <Avatar size={32} icon={<RobotOutlined />} className="bg-primary-500" />
            <div>
              <div className="text-sm font-medium text-surface-800">
                {activeSession
                  ? sessions.find((s) => s.id === activeSession)?.title || '对话'
                  : '新会话'}
              </div>
              <div className="text-xs text-surface-400">
                {isStreaming ? (
                  <span className="text-primary-500">{statusText}</span>
                ) : (
                  statusText
                )}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-1">
            <Tooltip title="复制对话">
              <Button type="text" icon={<CopyOutlined />} onClick={() => void handleCopy()} />
            </Tooltip>
            <Tooltip title="刷新历史">
              <Button
                type="text"
                icon={<ReloadOutlined />}
                onClick={() => {
                  void refetchSessions()
                  if (activeSession) void refetchHistory()
                }}
              />
            </Tooltip>
            <Dropdown
              menu={{
                items: [
                  { key: 'export', label: '导出对话', onClick: handleExport },
                  { key: 'clear', label: '清空对话', onClick: handleClear },
                ],
              }}
            >
              <Button type="text" icon={<MoreOutlined />} />
            </Dropdown>
          </div>
        </div>

        <div className="flex-1 overflow-auto px-6 py-4 space-y-4">
          {historyLoading && activeSession && messages.length === 0 ? (
            <div className="flex items-center justify-center h-full">
              <Spin />
            </div>
          ) : messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center gap-4">
              <Empty description="向客服助手提问" />
              <div className="flex flex-wrap gap-2 justify-center max-w-md">
                {['如何创建订单？', '如何处理售后退款？', '如何设置商品库存？', '如何查询物流信息？'].map((q) => (
                  <Button
                    key={q}
                    size="small"
                    className="!rounded-full !border-primary-200 !text-primary-600 hover:!border-primary-400"
                    onClick={() => setInputValue(q)}
                  >
                    {q}
                  </Button>
                ))}
              </div>
            </div>
          ) : (
            <AnimatePresence initial={false}>
              {messages.map((msg) => (
                <motion.div
                  key={msg.id}
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.2 }}
                >
                  <MessageBubble message={msg} />
                </motion.div>
              ))}
            </AnimatePresence>
          )}
          <div ref={messagesEndRef} />
        </div>

        <div className="px-6 py-4 border-t border-surface-100 bg-surface-50/50">
          <div className="flex items-end gap-3">
            <div className="flex-1 relative">
              <Input.TextArea
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="输入使用问题，Enter 发送，Shift+Enter 换行..."
                autoSize={{ minRows: 1, maxRows: 6 }}
                className="!rounded-2xl !px-4 !py-3 !pr-12 !border-surface-200 !bg-white focus:!border-primary-400"
              />
              {isStreaming && <Spin size="small" className="!absolute right-3 top-3" />}
            </div>

            {isStreaming ? (
              <Button
                icon={<SendOutlined />}
                onClick={() => {
                  streamingRef.current = false
                  sseDisconnect()
                  setMessages((prev) => prev.map((m) => m.isStreaming ? { ...m, isStreaming: false } : m))
                }}
                className="!w-10 !h-10 !rounded-xl !bg-red-500 hover:!bg-red-600 !text-white flex items-center justify-center"
              />
            ) : (
              <Button
                type="primary"
                icon={<SendOutlined />}
                onClick={() => void handleSend()}
                disabled={!inputValue.trim()}
                className="!w-10 !h-10 !rounded-xl !bg-primary-500 hover:!bg-primary-600 flex items-center justify-center"
              />
            )}
          </div>

          <div className="flex items-center justify-between mt-2 px-1">
            <div className="flex items-center gap-2">
              <Tag color={modelConfigured ? 'blue' : undefined} className="!text-xs !m-0">{modelLabel}</Tag>
              {modelConfigured && <span className="text-xs text-surface-400">已配置模型</span>}
              {runtime?.model_configured === false && user?.role === 'admin' && (
                <Button type="link" size="small" className="!px-1 !text-xs" onClick={() => navigate('/settings')}>
                  前往系统设置
                </Button>
              )}
            </div>
            <span className="text-xs text-surface-400">{inputValue.length} 字</span>
          </div>
        </div>
      </div>
    </div>
  )
}
