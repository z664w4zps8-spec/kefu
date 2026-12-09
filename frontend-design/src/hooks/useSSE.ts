/** SSE (Server-Sent Events) Hook — 解析后端 event:/data: 协议 */

import { useState, useEffect, useRef, useCallback } from 'react'
import { useAuthStore } from '@/store/auth'
import type { SSEEventType } from '@/types/chat'

export interface ParsedSSEEvent {
  event: SSEEventType | string
  data: Record<string, unknown>
}

interface SSEOptions {
  onToken?: (text: string) => void
  onAgentStart?: (agentName: string) => void
  onAgentEnd?: (agentName: string) => void
  onSession?: (sessionId: string) => void
  onFinal?: (data: Record<string, unknown>) => void
  onDone?: (data: Record<string, unknown>) => void
  onError?: (error: string) => void
  onClose?: () => void
}

interface SSEResult {
  isConnected: boolean
  isStreaming: boolean
  currentAgent: string | null
  connect: (url: string, body?: unknown) => void
  disconnect: () => void
}

/**
 * SSE Hook — 解析后端 `event:`/`data:` 格式
 *
 * 后端事件类型：
 * - session: { session_id } — 新会话创建
 * - token: { text } — LLM 流式 token
 * - agent_start: { agent_name } — Agent 开始处理
 * - agent_end: { agent_name, duration_ms } — Agent 完成
 * - final: { response, session_id, intent, compliance_passed } — 最终响应
 * - error: { message } — 错误
 * - done: {} — 流结束
 */
export function useSSE(options: SSEOptions = {}): SSEResult {
  const [isConnected, setIsConnected] = useState(false)
  const [isStreaming, setIsStreaming] = useState(false)
  const [currentAgent, setCurrentAgent] = useState<string | null>(null)
  const abortControllerRef = useRef<AbortController | null>(null)
  const token = useAuthStore((state) => state.token)

  const disconnect = useCallback(() => {
    abortControllerRef.current?.abort()
    abortControllerRef.current = null
    setIsConnected(false)
    setIsStreaming(false)
    setCurrentAgent(null)
  }, [])

  const connect = useCallback(
    async (url: string, body?: unknown) => {
      disconnect()

      const controller = new AbortController()
      abortControllerRef.current = controller
      setIsStreaming(true)

      try {
        const response = await fetch(url, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          body: body ? JSON.stringify(body) : undefined,
          signal: controller.signal,
        })

        if (!response.ok) {
          throw new Error(`SSE error: ${response.status}`)
        }

        const reader = response.body?.getReader()
        if (!reader) throw new Error('No response body')

        setIsConnected(true)
        setIsStreaming(true)

        const decoder = new TextDecoder()
        let buffer = ''
        let currentEvent = ''

        while (true) {
          const { done, value } = await reader.read()
          if (done) break

          buffer += decoder.decode(value, { stream: true })
          const lines = buffer.split('\n')
          buffer = lines.pop() ?? ''

          for (const line of lines) {
            if (line === '') {
              // 空行 = 事件结束，处理当前事件
              currentEvent = ''
              continue
            }

            if (line.startsWith('event: ')) {
              currentEvent = line.slice(7).trim()
            } else if (line.startsWith('data: ')) {
              const dataStr = line.slice(6).trim()
              try {
                const data = JSON.parse(dataStr) as Record<string, unknown>

                switch (currentEvent) {
                  case 'session':
                    options.onSession?.((data.session_id as string) ?? '')
                    break
                  case 'token':
                    // 后端发送 { content: string }
                    options.onToken?.((data.content as string) ?? (data.text as string) ?? '')
                    break
                  case 'agent_start':
                    // 后端发送 { agent: string }
                    setCurrentAgent((data.agent as string) ?? (data.agent_name as string) ?? null)
                    options.onAgentStart?.((data.agent as string) ?? (data.agent_name as string) ?? '')
                    break
                  case 'agent_end':
                    options.onAgentEnd?.((data.agent as string) ?? (data.agent_name as string) ?? '')
                    break
                  case 'final':
                    options.onFinal?.(data)
                    break
                  case 'error':
                    options.onError?.((data.message as string) ?? 'Unknown error')
                    break
                  case 'done':
                    options.onDone?.(data)
                    break
                }
              } catch {
                // JSON 解析失败，忽略
              }
            }
          }
        }

        options.onClose?.()
      } catch (error: unknown) {
        if (error instanceof Error && error.name !== 'AbortError') {
          options.onError?.(error.message)
        }
      } finally {
        setIsConnected(false)
        setIsStreaming(false)
        setCurrentAgent(null)
      }
    },
    [token, disconnect, options],
  )

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort()
    }
  }, [])

  return { isConnected, isStreaming, currentAgent, connect, disconnect }
}
