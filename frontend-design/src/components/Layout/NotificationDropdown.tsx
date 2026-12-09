import { Drawer, List, Tag, Spin, Empty, Button } from 'antd'
import { BellOutlined, ReloadOutlined, CheckCircleOutlined, CloseCircleOutlined } from '@ant-design/icons'
import { useNotifications } from '@/hooks/useNotifications'
import { formatBeijingTime } from '@/utils/format'
import type { AuditLog } from '@/types/system'

interface NotificationDropdownProps {
  open: boolean
  onClose: () => void
}

export function NotificationDropdown({ open, onClose }: NotificationDropdownProps) {
  const { data, isLoading, refetch } = useNotifications(20)
  const logs = data?.logs ?? []

  return (
    <Drawer
      title={
        <div className="flex items-center gap-2">
          <BellOutlined className="text-primary-500" />
          <span>通知中心</span>
        </div>
      }
      placement="right"
      onClose={onClose}
      open={open}
      width={400}
      styles={{ body: { padding: 0 } }}
    >
      <div className="flex items-center justify-between px-4 py-2 border-b border-surface-100">
        <span className="text-xs text-surface-400">最近 {logs.length} 条系统事件</span>
        <Button
          type="text"
          size="small"
          icon={<ReloadOutlined />}
          onClick={() => refetch()}
          loading={isLoading}
        >
          刷新
        </Button>
      </div>

      <div className="overflow-auto h-[calc(100vh-110px)]">
        {isLoading ? (
          <div className="flex items-center justify-center py-12">
            <Spin />
          </div>
        ) : logs.length === 0 ? (
          <div className="py-12">
            <Empty description="暂无通知" />
          </div>
        ) : (
          <List
            dataSource={logs}
            renderItem={(item) => <NotificationItem key={item.id} item={item} />}
          />
        )}
      </div>
    </Drawer>
  )
}

function NotificationItem({ item }: { item: AuditLog }) {
  const method = item.action.includes(':') ? item.action.split(':')[0] : item.action
  let status = 0
  let summary = ''
  try {
    const detail = item.detail ? JSON.parse(item.detail) : null
    if (detail && typeof detail === 'object') {
      status = Number(detail.status_code || 0)
      summary = String(detail.summary || detail.tool_name || detail.username || '')
    }
  } catch {
    /* ignore */
  }
  const isError = status >= 400 || method === 'DELETE' || item.action.includes('error')

  return (
    <List.Item className="!px-4 !py-3 hover:bg-surface-50 transition-colors cursor-default">
      <List.Item.Meta
        avatar={
          <div className={`w-8 h-8 rounded-full flex items-center justify-center ${isError ? 'bg-red-50' : 'bg-green-50'}`}>
            {isError ? (
              <CloseCircleOutlined className="text-red-500" />
            ) : (
              <CheckCircleOutlined className="text-green-500" />
            )}
          </div>
        }
        title={
          <div className="flex items-center gap-2">
            <Tag className="!m-0 !text-xs">{method}</Tag>
            <span className="text-sm text-surface-700 font-medium truncate">{item.resource || '-'}</span>
            {item.user_id && <Tag color="blue" className="!text-xs !m-0">{item.user_id}</Tag>}
          </div>
        }
        description={
          <div className="text-xs text-surface-400 space-y-0.5">
            {summary && <div className="truncate">{summary}</div>}
            <div>{formatBeijingTime(item.created_at)}</div>
          </div>
        }
      />
    </List.Item>
  )
}
