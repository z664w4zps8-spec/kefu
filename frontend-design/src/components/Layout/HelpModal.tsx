import { Modal, Typography, Divider, Space, Button } from 'antd'
import { useNavigate } from 'react-router-dom'
import {
  KeyOutlined,
  BookOutlined,
  QuestionCircleOutlined,
  LinkOutlined,
  DashboardOutlined,
  ToolOutlined,
  SettingOutlined,
} from '@ant-design/icons'

const { Paragraph, Text } = Typography

interface HelpModalProps {
  open: boolean
  onClose: () => void
}

const shortcuts = [
  { keys: ['⌘/Ctrl', 'K'], description: '打开全局搜索' },
  { keys: ['⌘/Ctrl', '/'], description: '打开帮助中心' },
  { keys: ['Esc'], description: '关闭当前弹窗' },
]

const REPO_URL = 'https://github.com/z664w4zps8-spec/kefu'

export function HelpModal({ open, onClose }: HelpModalProps) {
  const navigate = useNavigate()

  const goPage = (path: string) => {
    onClose()
    navigate(path)
  }

  return (
    <Modal
      title={
        <span className="flex items-center gap-2">
          <QuestionCircleOutlined className="text-primary-500" />
          帮助中心
        </span>
      }
      open={open}
      onCancel={onClose}
      footer={null}
      width={520}
      styles={{ content: { borderRadius: 16, overflow: 'hidden' } }}
    >
      <div className="py-2 space-y-5">
        <section>
          <h4 className="flex items-center gap-2 text-sm font-semibold text-surface-700 mb-3">
            <KeyOutlined /> 快捷键
          </h4>
          <div className="space-y-2">
            {shortcuts.map((s) => (
              <div key={s.keys.join('+')} className="flex items-center justify-between">
                <span className="text-sm text-surface-600">{s.description}</span>
                <Space>
                  {s.keys.map((key) => (
                    <kbd
                      key={key}
                      className="text-xs text-surface-500 bg-surface-100 px-2 py-1 rounded-md border border-surface-200 min-w-[28px] text-center"
                    >
                      {key}
                    </kbd>
                  ))}
                </Space>
              </div>
            ))}
          </div>
        </section>

        <Divider className="!my-4" />

        <section>
          <h4 className="flex items-center gap-2 text-sm font-semibold text-surface-700 mb-3">
            <BookOutlined /> 常用入口
          </h4>
          <div className="flex flex-wrap gap-2">
            <Button size="small" icon={<DashboardOutlined />} onClick={() => goPage('/dashboard')}>
              仪表盘
            </Button>
            <Button size="small" icon={<BookOutlined />} onClick={() => goPage('/knowledge')}>
              知识库
            </Button>
            <Button size="small" icon={<ToolOutlined />} onClick={() => goPage('/tools')}>
              工具
            </Button>
            <Button size="small" icon={<SettingOutlined />} onClick={() => goPage('/settings')}>
              系统设置
            </Button>
          </div>
          <Paragraph className="!text-xs !text-surface-400 !mt-3 !mb-0">
            在对话页输入使用问题，助手会结合已发布的知识库回答。
          </Paragraph>
        </section>

        <Divider className="!my-4" />

        <section>
          <h4 className="flex items-center gap-2 text-sm font-semibold text-surface-700 mb-3">
            <LinkOutlined /> 项目仓库
          </h4>
          <a
            href={REPO_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="text-sm text-primary-500 hover:text-primary-600 break-all"
          >
            {REPO_URL}
          </a>
        </section>

        <Divider className="!my-4" />

        <section>
          <Text className="text-xs text-surface-400">客服助手 v1.1.1</Text>
        </section>
      </div>
    </Modal>
  )
}
