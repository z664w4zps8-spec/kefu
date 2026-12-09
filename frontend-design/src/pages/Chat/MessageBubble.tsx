import { memo } from 'react'
import { Avatar, Tag, Tooltip } from 'antd'
import { RobotOutlined, UserOutlined, ThunderboltOutlined, ToolOutlined } from '@ant-design/icons'
import { motion } from 'framer-motion'
import { formatBeijingClock } from '@/utils/format'
import type { Message } from './index'

interface MessageBubbleProps {
  message: Message
}

function safeSourceUrl(value?: string): string | undefined {
  if (!value) return undefined
  try {
    const parsed = new URL(value)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : undefined
  } catch {
    return undefined
  }
}

function MessageBubbleInner({ message }: MessageBubbleProps) {
  const isUser = message.role === 'user'
  const isStreaming = message.isStreaming

  const answerModeLabel = {
    model: 'Agent 回复',
    evidence: '资料说明',
    policy: '规则回复',
  } as const

  const formatTime = (ts: number) => formatBeijingClock(ts).slice(0, 5)

  return (
    <div className={`flex gap-3 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}>
      {/* 头像 */}
      <div className="shrink-0">
        <Avatar
          size={36}
          icon={isUser ? <UserOutlined /> : <RobotOutlined />}
          className={isUser ? 'bg-surface-300' : 'bg-gradient-to-br from-primary-400 to-primary-600'}
        />
      </div>

      {/* 消息内容 */}
      <div className={`flex flex-col ${isUser ? 'items-end' : 'items-start'} max-w-[75%]`}>
        {/* 标签行 */}
        <div className="flex items-center gap-2 mb-1">
          {!isUser && message.agent && (
            <Tag color="blue" className="!text-xs !m-0 flex items-center gap-1">
              <ThunderboltOutlined /> {message.agent}
            </Tag>
          )}
          {!isUser && message.tools && message.tools.length > 0 && (
            <Tooltip title={`调用了工具: ${message.tools.join(', ')}`}>
              <Tag color="purple" className="!text-xs !m-0 flex items-center gap-1 cursor-help">
                <ToolOutlined /> {message.tools.length}
              </Tag>
            </Tooltip>
          )}
          {!isUser && message.answerMode && (
            <Tooltip title="显示本条回复的生成方式；模型连接成功不代表每条回复都会使用模型。">
              <Tag className="!text-xs !m-0">{answerModeLabel[message.answerMode]}</Tag>
            </Tooltip>
          )}
          <span className="text-xs text-surface-400">{formatTime(message.timestamp)}</span>
        </div>

        {/* 气泡 */}
        <div
          className={`rounded-2xl px-4 py-3 ${
            isUser
              ? 'bg-primary-500 text-white rounded-tr-md'
              : 'bg-white border border-surface-200 text-surface-800 rounded-tl-md shadow-sm'
          }`}
        >
          <div className="text-sm leading-relaxed whitespace-pre-wrap break-words">
            {message.content}
            {isStreaming && (
              <motion.span
                animate={{ opacity: [1, 0] }}
                transition={{ duration: 0.6, repeat: Infinity }}
                className="inline-block w-1.5 h-4 bg-primary-400 ml-0.5 align-middle rounded-sm"
              />
            )}
          </div>
        </div>
        {!isUser && (message.citations?.length || message.knowledgeVersion) ? (
          <div className="mt-2 w-full rounded-xl border border-surface-100 bg-surface-50 px-3 py-2 text-xs text-surface-600">
            {Boolean(message.citations?.length) && <div className="font-medium text-surface-700">参考来源</div>}
            {message.citations?.map((citation, index) => {
              const url = safeSourceUrl(citation.url)
              const title = citation.title || citation.source_id || `来源 ${index + 1}`
              return (
                <div key={`${citation.source_id || ''}-${citation.chunk_id || index}`} className="mt-2 break-words">
                  {url ? (
                    <a href={url} target="_blank" rel="noopener noreferrer" className="text-primary-600 hover:text-primary-700">{title}</a>
                  ) : <span>{title}</span>}
                  {citation.section && <span className="text-surface-400"> · {citation.section}</span>}
                  {citation.quote && (
                    <details className="mt-1 text-surface-500">
                      <summary className="cursor-pointer text-primary-600">查看原文</summary>
                      <p className="mb-0 mt-1 whitespace-pre-wrap">{citation.quote}</p>
                    </details>
                  )}
                </div>
              )
            })}
            {message.knowledgeVersion && <div className="mt-2 text-surface-400">知识库版本：{message.knowledgeVersion}</div>}
          </div>
        ) : null}
      </div>
    </div>
  )
}

export const MessageBubble = memo(MessageBubbleInner)
