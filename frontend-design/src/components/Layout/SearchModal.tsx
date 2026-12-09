import { useEffect, useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { Modal, Input, List, Tag, Empty, Spin, Tabs } from 'antd'
import {
  SearchOutlined,
  BookOutlined,
  ToolOutlined,
  MessageOutlined,
  LoadingOutlined,
} from '@ant-design/icons'
import { motion, AnimatePresence } from 'framer-motion'
import { useGlobalSearch } from '@/hooks/useSearch'

interface SearchModalProps {
  open: boolean
  onClose: () => void
}

export function SearchModal({ open, onClose }: SearchModalProps) {
  const [query, setQuery] = useState('')
  const [activeTab, setActiveTab] = useState('all')
  const inputRef = useRef<any>(null)
  const navigate = useNavigate()
  const { data, isLoading } = useGlobalSearch(query)

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 100)
    } else {
      setQuery('')
      setActiveTab('all')
    }
  }, [open])

  const knowledgeResults = data?.knowledge ?? []
  const toolResults = data?.tools ?? []
  const sessionResults = data?.sessions ?? []
  const totalResults = knowledgeResults.length + toolResults.length + sessionResults.length

  const showKnowledge = activeTab === 'all' || activeTab === 'knowledge'
  const showTools = activeTab === 'all' || activeTab === 'tools'
  const showSessions = activeTab === 'all' || activeTab === 'sessions'

  const go = (path: string, state?: Record<string, string>) => {
    onClose()
    navigate(path, state ? { state } : undefined)
  }

  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      closable={false}
      width={560}
      className="search-modal"
      styles={{
        content: { padding: 0, borderRadius: 16, overflow: 'hidden' },
      }}
    >
      <div className="flex items-center gap-3 px-5 py-4 border-b border-surface-100">
        <SearchOutlined className="text-surface-400 text-lg" />
        <Input
          ref={inputRef}
          variant="borderless"
          placeholder="搜索知识库、工具、会话..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="text-base"
        />
        {isLoading && <LoadingOutlined className="text-primary-400" />}
        <kbd className="text-xs text-surface-400 bg-surface-100 px-2 py-1 rounded-md">ESC</kbd>
      </div>

      {query && (
        <div className="px-5 pt-3">
          <Tabs
            size="small"
            activeKey={activeTab}
            onChange={setActiveTab}
            items={[
              { key: 'all', label: `全部 (${totalResults})` },
              { key: 'knowledge', label: `知识 (${knowledgeResults.length})` },
              { key: 'tools', label: `工具 (${toolResults.length})` },
              { key: 'sessions', label: `会话 (${sessionResults.length})` },
            ]}
          />
        </div>
      )}

      <div className="max-h-80 overflow-auto px-2 py-2">
        <AnimatePresence mode="wait">
          {!query ? (
            <motion.div
              key="placeholder"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="py-12 text-center text-surface-400 text-sm"
            >
              输入关键词搜索知识库、工具与会话
            </motion.div>
          ) : isLoading ? (
            <motion.div
              key="loading"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="flex items-center justify-center py-12"
            >
              <Spin />
            </motion.div>
          ) : totalResults === 0 ? (
            <motion.div
              key="empty"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="py-12"
            >
              <Empty description="未找到相关结果" />
            </motion.div>
          ) : (
            <motion.div key="results" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              {showKnowledge && knowledgeResults.length > 0 && (
                <List
                  header={
                    <div className="flex items-center gap-1 px-3 text-xs font-medium text-surface-500">
                      <BookOutlined /> 知识库
                    </div>
                  }
                  dataSource={knowledgeResults}
                  renderItem={(item) => (
                    <List.Item
                      className="!px-3 !py-2.5 rounded-lg cursor-pointer hover:bg-surface-50 transition-colors"
                      onClick={() => go('/knowledge')}
                    >
                      <List.Item.Meta
                        avatar={
                          <div className="w-9 h-9 rounded-lg bg-green-50 flex items-center justify-center">
                            <BookOutlined className="text-green-500" />
                          </div>
                        }
                        title={
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-medium text-surface-800 line-clamp-1">
                              {item.content.slice(0, 60)}
                            </span>
                            <Tag color="green" className="!text-xs !m-0 shrink-0">
                              {(item.score * 100).toFixed(0)}%
                            </Tag>
                          </div>
                        }
                        description={
                          <span className="text-xs text-surface-500">{item.source}</span>
                        }
                      />
                    </List.Item>
                  )}
                />
              )}

              {showTools && toolResults.length > 0 && (
                <List
                  header={
                    <div className="flex items-center gap-1 px-3 text-xs font-medium text-surface-500">
                      <ToolOutlined /> 工具
                    </div>
                  }
                  dataSource={toolResults}
                  renderItem={(item) => (
                    <List.Item
                      className="!px-3 !py-2.5 rounded-lg cursor-pointer hover:bg-surface-50 transition-colors"
                      onClick={() => go('/tools')}
                    >
                      <List.Item.Meta
                        avatar={
                          <div className="w-9 h-9 rounded-lg bg-purple-50 flex items-center justify-center">
                            <ToolOutlined className="text-purple-500" />
                          </div>
                        }
                        title={<span className="text-sm font-medium text-surface-800">{item.name}</span>}
                        description={
                          <span className="text-xs text-surface-500 line-clamp-1">{item.description}</span>
                        }
                      />
                    </List.Item>
                  )}
                />
              )}

              {showSessions && sessionResults.length > 0 && (
                <List
                  header={
                    <div className="flex items-center gap-1 px-3 text-xs font-medium text-surface-500">
                      <MessageOutlined /> 会话
                    </div>
                  }
                  dataSource={sessionResults}
                  renderItem={(item) => (
                    <List.Item
                      className="!px-3 !py-2.5 rounded-lg cursor-pointer hover:bg-surface-50 transition-colors"
                      onClick={() => go('/', { sessionId: item.session_id })}
                    >
                      <List.Item.Meta
                        avatar={
                          <div className="w-9 h-9 rounded-lg bg-blue-50 flex items-center justify-center">
                            <MessageOutlined className="text-blue-500" />
                          </div>
                        }
                        title={
                          <span className="text-sm font-medium text-surface-800 line-clamp-1">
                            {item.title || item.session_id.slice(0, 8)}
                          </span>
                        }
                        description={
                          <span className="text-xs text-surface-500 line-clamp-1">
                            {item.last_message || item.session_id}
                          </span>
                        }
                      />
                    </List.Item>
                  )}
                />
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </Modal>
  )
}
