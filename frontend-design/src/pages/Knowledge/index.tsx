import { useRef, useState } from 'react'
import {
  Table,
  Button,
  Input,
  Space,
  Tag,
  Modal,
  Form,
  Popconfirm,
  message,
  Empty,
  Alert,
} from 'antd'
import {
  PlusOutlined,
  SearchOutlined,
  EditOutlined,
  DeleteOutlined,
  BookOutlined,
  ReloadOutlined,
  UploadOutlined,
  ClearOutlined,
} from '@ant-design/icons'
import type { ColumnsType } from 'antd/es/table'
import {
  useDocuments,
  useCreateDocument,
  useUpdateDocument,
  useDeleteDocument,
  useSearchKnowledge,
  useUploadDocument,
  useKnowledgeStatus,
  usePublishKnowledge,
  useRollbackKnowledge,
  useDiscardKnowledge,
} from '@/hooks/useKnowledge'
import type { KnowledgeDocument, SearchResult } from '@/types/knowledge'
import { useAuthStore } from '@/store/auth'

const PAGE_SIZE = 10

export function KnowledgePage() {
  const [messageApi, messageContext] = message.useMessage()
  const [page, setPage] = useState(1)
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<KnowledgeDocument | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [searchHits, setSearchHits] = useState<SearchResult[] | null>(null)
  const [form] = Form.useForm()
  const fileInputRef = useRef<HTMLInputElement>(null)

  const offset = (page - 1) * PAGE_SIZE
  const inSearchMode = searchHits !== null
  const { data, isLoading, refetch } = useDocuments(PAGE_SIZE, offset, !inSearchMode)
  const createMutation = useCreateDocument()
  const updateMutation = useUpdateDocument()
  const deleteMutation = useDeleteDocument()
  const searchMutation = useSearchKnowledge()
  const { data: status, isError: statusError } = useKnowledgeStatus()
  const publishMutation = usePublishKnowledge()
  const rollbackMutation = useRollbackKnowledge()
  const discardMutation = useDiscardKnowledge()
  const isAdmin = useAuthStore((s) => s.user?.role === 'admin')
  const uploadMutation = useUploadDocument()

  const documents = data?.documents ?? []
  const tableData: Array<KnowledgeDocument & { score?: number }> = inSearchMode
    ? (searchHits ?? []).map((r) => ({
        id: r.id,
        content: r.content,
        source: r.source,
        score: r.score,
      }))
    : documents

  const openCreate = () => {
    setEditing(null)
    form.resetFields()
    setModalOpen(true)
  }

  const openEdit = (record: KnowledgeDocument) => {
    setEditing(record)
    form.setFieldsValue({ content: record.content, source: record.source })
    setModalOpen(true)
  }

  const handleDelete = (id: string) => {
    const hide = messageApi.loading('正在暂存删除…', 0)
    deleteMutation.mutate(id, {
      onSuccess: () => {
        hide()
        messageApi.success('删除已暂存，发布后生效')
        if (inSearchMode) {
          setSearchHits((prev) => (prev ? prev.filter((x) => x.id !== id) : prev))
        }
      },
      onError: (error) => { hide(); messageApi.error(error.message || '操作失败，请重试') },
    })
  }

  const handleSubmit = () => {
    form.validateFields().then((values) => {
      if (editing) {
        const hide = messageApi.loading('正在暂存更新…', 0)
        updateMutation.mutate(
          {
            id: editing.id,
            data: { content: values.content, source: values.source || '' },
          },
          {
            onSuccess: () => {
              hide()
              messageApi.success('更新已暂存，发布后生效')
              setModalOpen(false)
              form.resetFields()
              setEditing(null)
              if (inSearchMode && searchQuery.trim()) {
                runSemanticSearch(searchQuery.trim())
              }
            },
            onError: (error) => { hide(); messageApi.error(error.message || '操作失败，请重试') },
          },
        )
      } else {
        createMutation.mutate(
          { content: values.content, source: values.source || '' },
          {
            onSuccess: () => {
              messageApi.success('创建已暂存，发布后生效')
              setModalOpen(false)
              form.resetFields()
              setPage(1)
            },
            onError: (error) => messageApi.error(error.message || '暂存失败，请重试'),
          },
        )
      }
    })
  }

  const runSemanticSearch = (query: string) => {
    searchMutation.mutate(
      { query, top_k: 20 },
      {
        onSuccess: (res) => {
          setSearchHits(res.results ?? [])
          messageApi.success(`找到 ${res.total ?? 0} 条相关结果`)
        },
        onError: (error) => messageApi.error(error.message || '检索失败，请重试'),
      },
    )
  }

  const handleSearch = () => {
    const q = searchQuery.trim()
    if (!q) {
      messageApi.warning('请输入检索词')
      return
    }
    runSemanticSearch(q)
  }

  const clearSearch = () => {
    setSearchHits(null)
    setSearchQuery('')
  }

  const handleUploadClick = () => fileInputRef.current?.click()

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    uploadMutation.mutate(file, {
      onSuccess: (res) => {
        messageApi.success(`已暂存 ${res.filename}，共 ${res.chunks} 个分块；发布后生效`)
        setPage(1)
        clearSearch()
      },
      onError: (error) => messageApi.error(error.message || '上传失败，请重试'),
    })
  }

  const columns: ColumnsType<KnowledgeDocument & { score?: number }> = [
    {
      title: '内容',
      dataIndex: 'content',
      render: (text: string) => (
        <div className="flex items-center gap-2">
          <BookOutlined className="text-primary-500 shrink-0" />
          <span className="text-surface-700 truncate max-w-[400px] block" title={text}>
            {text.slice(0, 80)}{text.length > 80 ? '...' : ''}
          </span>
        </div>
      ),
    },
    {
      title: '来源',
      dataIndex: 'source',
      width: 140,
      render: (text: string) => text && <Tag color="blue">{text}</Tag>,
    },
    ...(inSearchMode
      ? [{
          title: '相关度',
          dataIndex: 'score' as const,
          width: 100,
          render: (score: number) => (
            <span className="text-xs text-surface-500 font-mono">
              {typeof score === 'number' ? score.toFixed(2) : '-'}
            </span>
          ),
        }]
      : []),
    ...(!inSearchMode ? [{
      title: '状态',
      width: 100,
      render: (_: unknown, record: KnowledgeDocument) => record.metadata?.pending_delete
        ? <Tag color="red">待删除</Tag>
        : record.metadata?.pending ? <Tag color="orange">待发布</Tag>
        : <Tag color="green">已发布</Tag>,
    }] : []),
    {
      title: 'ID',
      dataIndex: 'id',
      width: 120,
      render: (text: string) => (
        <span className="text-xs text-surface-400 font-mono">{text.slice(0, 8)}...</span>
      ),
    },
    {
      title: '操作',
      width: 100,
      render: (_, record) => (
        <Space>
          <Button
            type="text"
            size="small"
            icon={<EditOutlined />}
            onClick={() => openEdit(record)}
            disabled={inSearchMode || Boolean(record.metadata?.pending_delete)}
          />
          <Popconfirm title="确认暂存删除？发布后才会生效。" onConfirm={() => handleDelete(record.id)} disabled={inSearchMode || Boolean(record.metadata?.pending_delete)}>
            <Button
              type="text"
              size="small"
              danger
              icon={<DeleteOutlined />}
              loading={deleteMutation.isPending}
              disabled={inSearchMode || Boolean(record.metadata?.pending_delete)}
            />
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <div className="space-y-4">
      {messageContext}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-3 flex-wrap">
          <Input
            prefix={<SearchOutlined className="text-surface-400" />}
            placeholder="语义检索知识库..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onPressEnter={handleSearch}
            className="!w-72"
            allowClear
          />
          <Button
            type="primary"
            icon={<SearchOutlined />}
            onClick={handleSearch}
            loading={searchMutation.isPending}
            className="!bg-primary-500"
          >
            语义检索
          </Button>
          {inSearchMode && (
            <Button icon={<ClearOutlined />} onClick={clearSearch}>
              退出检索
            </Button>
          )}
          <Button icon={<ReloadOutlined />} onClick={() => refetch()} disabled={inSearchMode}>
            刷新
          </Button>
          <Button
            icon={<UploadOutlined />}
            onClick={handleUploadClick}
            loading={uploadMutation.isPending}
          >
            上传文件
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.md,.markdown,.txt"
            className="hidden"
            onChange={handleFileChange}
          />
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {isAdmin && !statusError && (
            <>
              <Popconfirm
                title="确认发布所有待发布变更？"
                onConfirm={() => publishMutation.mutate(undefined, { onSuccess: () => { clearSearch(); messageApi.success('知识库已发布') }, onError: (error) => messageApi.error(error.message || '发布失败，请重试') })}
                disabled={!status?.pending}
              >
                <Button type="primary" loading={publishMutation.isPending} disabled={!status?.pending || rollbackMutation.isPending || discardMutation.isPending}>发布知识</Button>
              </Popconfirm>
              <Popconfirm
                title="确认放弃所有待发布变更？"
                onConfirm={() => discardMutation.mutate(undefined, { onSuccess: () => { clearSearch(); messageApi.success('待发布变更已放弃') }, onError: (error) => messageApi.error(error.message || '操作失败，请重试') })}
                disabled={!status?.pending}
              >
                <Button loading={discardMutation.isPending} disabled={!status?.pending || publishMutation.isPending || rollbackMutation.isPending}>放弃草稿</Button>
              </Popconfirm>
              <Popconfirm
                title="确认回滚到上一版本？"
                onConfirm={() => rollbackMutation.mutate(undefined, { onSuccess: () => { clearSearch(); messageApi.success('知识库已回滚') }, onError: (error) => messageApi.error(error.message || '回滚失败，请重试') })}
                disabled={!status?.previous_version || Boolean(status?.pending)}
              >
                <Button loading={rollbackMutation.isPending} disabled={!status?.previous_version || Boolean(status?.pending) || publishMutation.isPending || discardMutation.isPending}>回滚版本</Button>
              </Popconfirm>
            </>
          )}
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={openCreate}
            className="!bg-primary-500"
          >
            新增知识
          </Button>
        </div>
      </div>

      {inSearchMode && (
        <Alert
          type="info"
          showIcon
          message={`已发布知识的检索结果：${searchHits?.length ?? 0} 条（${searchQuery}）。如需编辑，请退出检索后在列表中操作。`}
        />
      )}

      <Table
        columns={columns}
        dataSource={tableData}
        rowKey="id"
        className="!rounded-xl overflow-hidden"
        loading={isLoading || searchMutation.isPending}
        locale={{ emptyText: <Empty description={inSearchMode ? '无相关结果' : '暂无知识文档'} /> }}
        pagination={
          inSearchMode
            ? false
            : {
                current: page,
                pageSize: PAGE_SIZE,
                total: data?.total ?? 0,
                showSizeChanger: false,
                onChange: (p) => setPage(p),
                showTotal: (total) => `共 ${total} 条`,
              }
        }
      />

      <Modal
        title={editing ? '编辑知识' : '新增知识'}
        open={modalOpen}
        onCancel={() => {
          setModalOpen(false)
          setEditing(null)
          form.resetFields()
        }}
        onOk={handleSubmit}
        confirmLoading={createMutation.isPending || updateMutation.isPending}
        destroyOnClose
      >
        <Form form={form} layout="vertical" className="mt-4">
          <Form.Item name="content" label="内容" rules={[{ required: true, message: '请输入知识内容' }]}>
            <Input.TextArea rows={4} placeholder="输入知识内容" />
          </Form.Item>
          <Form.Item name="source" label="来源">
            <Input placeholder="输入来源标识（可选）" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
