import { useMemo, useState } from 'react'
import { Table, Tag, Input, Select, Space, Card, Empty, Button, Popconfirm, message } from 'antd'
import { SearchOutlined, ReloadOutlined, DownloadOutlined, DeleteOutlined } from '@ant-design/icons'
import type { ColumnsType } from 'antd/es/table'
import { useAuditLogs, useClearAuditLogs } from '@/hooks/useSystem'
import { formatBeijingTime } from '@/utils/format'
import type { AuditLog } from '@/types/system'

function parseDetail(text: string | null): Record<string, unknown> | null {
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

export function AuditPage() {
  const [userId, setUserId] = useState('')
  const [actionFilter, setActionFilter] = useState<string | undefined>()
  const [resourceFilter, setResourceFilter] = useState<string | undefined>()
  const [limit, setLimit] = useState(50)
  const [page, setPage] = useState(1)

  const offset = (page - 1) * limit
  const { data, isLoading, refetch } = useAuditLogs({
    limit,
    offset,
    userId: userId.trim() || undefined,
    action: actionFilter,
    resource: resourceFilter,
  })
  const clearMutation = useClearAuditLogs()

  const logs = data?.logs ?? []
  const total = data?.total ?? 0

  const uniqueUsers = useMemo(
    () => new Set(logs.map((l) => l.user_id).filter(Boolean)).size,
    [logs],
  )
  const uniqueIps = useMemo(
    () => new Set(logs.map((l) => l.ip_address).filter(Boolean)).size,
    [logs],
  )

  const handleExport = () => {
    if (!logs.length) {
      message.warning('当前没有可导出的记录')
      return
    }
    const blob = new Blob([JSON.stringify({ total, logs }, null, 2)], {
      type: 'application/json;charset=utf-8',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `audit-logs-page${page}.json`
    a.click()
    URL.revokeObjectURL(url)
    message.success('已导出当前页 JSON')
  }

  const columns: ColumnsType<AuditLog> = [
    {
      title: '时间',
      dataIndex: 'created_at',
      width: 170,
      render: (text: string | null) => (
        <span className="font-mono text-xs text-surface-600">{formatBeijingTime(text)}</span>
      ),
    },
    {
      title: '用户',
      dataIndex: 'user_id',
      width: 100,
      render: (text: string | null) =>
        text ? <Tag color="blue">{text}</Tag> : <Tag>anonymous</Tag>,
    },
    {
      title: '方法',
      dataIndex: 'action',
      width: 90,
      render: (text: string) => {
        const method = text.includes(':') ? text.split(':')[0] : text
        const color =
          method === 'POST' ? 'green' : method === 'DELETE' ? 'red' : method === 'PUT' ? 'orange' : 'blue'
        return <Tag color={color}>{method}</Tag>
      },
    },
    {
      title: '资源',
      dataIndex: 'resource',
      width: 220,
      render: (text: string | null, record) => {
        const detail = parseDetail(record.detail)
        const path = (detail?.path as string) || text || '-'
        return (
          <span className="font-mono text-xs text-surface-700 break-all" title={path}>
            {path}
          </span>
        )
      },
    },
    {
      title: '会话',
      dataIndex: 'session_id',
      width: 120,
      render: (text: string | null) =>
        text ? (
          <span className="font-mono text-xs text-surface-500" title={text}>
            {text.slice(0, 8)}…
          </span>
        ) : (
          <span className="text-xs text-surface-300">-</span>
        ),
    },
    {
      title: 'IP',
      dataIndex: 'ip_address',
      width: 120,
      render: (text: string | null) => (
        <span className="font-mono text-xs text-surface-400">{text || '-'}</span>
      ),
    },
    {
      title: '详情',
      dataIndex: 'detail',
      width: 320,
      ellipsis: false,
      render: (text: string | null) => {
        const data = parseDetail(text)
        if (!data) {
          return text ? (
            <span className="text-xs text-surface-400 break-all" title={text}>
              {text.slice(0, 80)}{text.length > 80 ? '...' : ''}
            </span>
          ) : (
            <span className="text-xs text-surface-300">-</span>
          )
        }
        const status = Number(data.status_code || 0)
        const color = status >= 200 && status < 300 ? 'green' : status >= 400 ? 'red' : 'default'
        const summary = String(
          data.summary ?? data.tool_name ?? data.username ?? data.query ?? '',
        ).trim()
        const duration =
          data.duration_ms != null && data.duration_ms !== ''
            ? `${Number(data.duration_ms).toFixed(Number(data.duration_ms) >= 100 ? 0 : 1)}ms`
            : null
        const tip = [
          status > 0 ? `状态 ${status}` : '',
          duration ? `耗时 ${duration}` : '',
          data.tool_name ? `工具 ${String(data.tool_name)}` : '',
          summary ? `摘要 ${summary}` : '',
          data.path ? `路径 ${String(data.path)}` : '',
        ]
          .filter(Boolean)
          .join(' · ')
        return (
          <div className="flex flex-col gap-0.5 text-xs min-w-0" title={tip || text || undefined}>
            <div className="flex items-center gap-1.5 flex-wrap">
              {status > 0 && <Tag color={color} className="!m-0 !text-[11px]">{status}</Tag>}
              {duration && <span className="text-surface-500 font-mono">{duration}</span>}
              {data.tool_name != null && (
                <Tag color="geekblue" className="!m-0 !text-[11px]">{String(data.tool_name)}</Tag>
              )}
            </div>
            {summary ? (
              <span className="text-surface-600 break-all leading-snug">{summary}</span>
            ) : (
              <span className="text-surface-300">无摘要</span>
            )}
          </div>
        )
      },
    },
  ]

  return (
    <div className="space-y-4">
      <Card className="!rounded-xl !border-surface-200">
        <Space wrap>
          <Input
            prefix={<SearchOutlined className="text-surface-400" />}
            placeholder="按用户 ID 筛选"
            value={userId}
            onChange={(e) => {
              setUserId(e.target.value)
              setPage(1)
            }}
            className="!w-48"
            allowClear
          />
          <Select
            placeholder="HTTP 方法"
            value={actionFilter}
            onChange={(v) => {
              setActionFilter(v)
              setPage(1)
            }}
            allowClear
            className="!w-32"
            options={[
              { value: 'POST', label: 'POST' },
              { value: 'PUT', label: 'PUT' },
              { value: 'PATCH', label: 'PATCH' },
              { value: 'DELETE', label: 'DELETE' },
            ]}
          />
          <Select
            placeholder="资源类型"
            value={resourceFilter}
            onChange={(v) => {
              setResourceFilter(v)
              setPage(1)
            }}
            allowClear
            className="!w-40"
            options={[
              { value: '/api/chat', label: '对话' },
              { value: '/api/tools', label: '工具' },
              { value: '/api/kb', label: '知识库' },
              { value: '/api/auth', label: '认证' },
              { value: '/api/experiments', label: '实验' },
              { value: '/api/replay', label: '回放' },
            ]}
          />
          <Select
            value={limit}
            onChange={(v) => {
              setLimit(v)
              setPage(1)
            }}
            className="!w-28"
            options={[
              { value: 20, label: '20/页' },
              { value: 50, label: '50/页' },
              { value: 100, label: '100/页' },
            ]}
          />
          <Button icon={<ReloadOutlined />} onClick={() => refetch()}>
            刷新
          </Button>
          <Button icon={<DownloadOutlined />} onClick={handleExport}>
            导出
          </Button>
          <Popconfirm
            title="清空全部审计日志？"
            description="历史记录将被永久删除，且不可恢复。"
            okText="清空"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() =>
              clearMutation.mutate(undefined, {
                onSuccess: (res) => {
                  message.success(`已清空 ${res.deleted} 条审计日志`)
                  setPage(1)
                  void refetch()
                },
                onError: (err: Error) => message.error(err.message),
              })
            }
          >
            <Button
              danger
              icon={<DeleteOutlined />}
              loading={clearMutation.isPending}
              disabled={total === 0}
            >
              清空日志
            </Button>
          </Popconfirm>
        </Space>
      </Card>

      <div className="grid grid-cols-3 gap-4">
        <Card className="!rounded-xl text-center">
          <div className="text-xl font-semibold text-blue-500">{total}</div>
          <div className="text-xs text-surface-500 mt-1">匹配总数</div>
        </Card>
        <Card className="!rounded-xl text-center">
          <div className="text-xl font-semibold text-emerald-500">{uniqueUsers}</div>
          <div className="text-xs text-surface-500 mt-1">本页用户数</div>
        </Card>
        <Card className="!rounded-xl text-center">
          <div className="text-xl font-semibold text-purple-500">{uniqueIps}</div>
          <div className="text-xs text-surface-500 mt-1">本页 IP 数</div>
        </Card>
      </div>

      <Table
        columns={columns}
        dataSource={logs}
        rowKey={(record, index) => record.id ?? `audit-${index}`}
        className="!rounded-xl overflow-hidden"
        loading={isLoading}
        scroll={{ x: 1100 }}
        locale={{ emptyText: <Empty description="暂无审计日志（admin 可见；产生对话/工具调用后出现）" /> }}
        pagination={{
          current: page,
          pageSize: limit,
          total,
          showSizeChanger: false,
          onChange: (p) => setPage(p),
          showTotal: (t) => `共 ${t} 条`,
        }}
      />
    </div>
  )
}
