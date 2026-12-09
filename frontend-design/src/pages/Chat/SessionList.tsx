import { memo } from 'react'
import { List, Avatar, Button, Empty, Input, Spin } from 'antd'
import { MessageOutlined, PlusOutlined, SearchOutlined } from '@ant-design/icons'
import type { Session } from './index'

interface SessionListProps {
  sessions: Session[]
  activeId: string | null
  onSelect: (id: string) => void
  onNew: () => void
  loading?: boolean
  disabled?: boolean
  filter?: string
  onFilterChange?: (value: string) => void
}

function formatTime(ts: number): string {
  const diff = Date.now() - ts
  if (diff < 60_000) return '刚刚'
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`
  return `${Math.floor(diff / 86_400_000)} 天前`
}

function SessionListInner({
  sessions,
  activeId,
  onSelect,
  onNew,
  loading,
  disabled,
  filter = '',
  onFilterChange,
}: SessionListProps) {
  return (
    <div className="w-72 border-r border-surface-100 bg-surface-50/50 flex flex-col">
      <div className="p-4 space-y-3">
        <Button
          type="primary"
          icon={<PlusOutlined />}
          onClick={onNew}
          disabled={disabled}
          block
          className="!rounded-xl !h-10 !bg-primary-500 hover:!bg-primary-600"
        >
          新建会话
        </Button>
        <Input
          prefix={<SearchOutlined className="text-surface-400" />}
          placeholder="搜索会话..."
          className="!rounded-lg"
          allowClear
          value={filter}
          onChange={(e) => onFilterChange?.(e.target.value)}
        />
      </div>

      <div className="flex-1 overflow-auto px-2">
        {loading ? (
          <div className="flex items-center justify-center mt-12">
            <Spin />
          </div>
        ) : sessions.length === 0 ? (
          <Empty description="暂无会话" className="mt-12" />
        ) : (
          <List
            dataSource={sessions}
            renderItem={(session) => (
              <List.Item
                onClick={() => { if (!disabled) onSelect(session.id) }}
                className={`!px-3 !py-3 rounded-xl transition-all duration-200 mb-1 ${disabled ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'} ${
                  activeId === session.id
                    ? 'bg-primary-50 border border-primary-200 shadow-sm'
                    : 'hover:bg-white border border-transparent'
                }`}
              >
                <List.Item.Meta
                  avatar={
                    <Avatar
                      size={36}
                      icon={<MessageOutlined />}
                      className={activeId === session.id ? 'bg-primary-500' : 'bg-surface-200'}
                    />
                  }
                  title={
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium text-surface-800 truncate max-w-[140px]">
                        {session.title}
                      </span>
                      <span className="text-xs text-surface-400 shrink-0">
                        {formatTime(session.updatedAt)}
                      </span>
                    </div>
                  }
                  description={
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-surface-500 truncate max-w-[160px]">
                        {session.lastMessage || '暂无消息'}
                      </span>
                      <span className="text-xs text-surface-400 bg-surface-100 px-1.5 py-0.5 rounded-full shrink-0">
                        {session.messageCount}
                      </span>
                    </div>
                  }
                />
              </List.Item>
            )}
          />
        )}
      </div>
    </div>
  )
}

export const SessionList = memo(SessionListInner)
