import { useState, useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Layout as AntLayout, Menu, Avatar, Dropdown } from 'antd'
import {
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  BellOutlined,
  UserOutlined,
  LogoutOutlined,
  QuestionCircleOutlined,
  SettingOutlined,
} from '@ant-design/icons'
import { motion, AnimatePresence } from 'framer-motion'
import { routes } from '@/router'
import { useAuthStore } from '@/store/auth'
import { SidebarLogo } from './SidebarLogo'
import { SearchModal } from './SearchModal'
import { HelpModal } from './HelpModal'
import { ProfileModal } from './ProfileModal'
import { NotificationDropdown } from './NotificationDropdown'

const { Header, Sider, Content } = AntLayout

interface LayoutProps {
  children: React.ReactNode
}

export function Layout({ children }: LayoutProps) {
  const [collapsed, setCollapsed] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [helpOpen, setHelpOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const [notificationOpen, setNotificationOpen] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const { user, logout } = useAuthStore()

  const selectedKey = '/' + (location.pathname.split('/')[1] || '')

  // 全局快捷键
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // ⌘K 打开搜索
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        setSearchOpen(true)
      }
      // ⌘/ 打开帮助
      if ((e.metaKey || e.ctrlKey) && e.key === '/') {
        e.preventDefault()
        setHelpOpen(true)
      }
      // Esc 关闭所有弹窗
      if (e.key === 'Escape') {
        setSearchOpen(false)
        setHelpOpen(false)
        setProfileOpen(false)
        setNotificationOpen(false)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [])

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true })
  }

  const userMenuItems = [
    {
      key: 'profile',
      icon: <UserOutlined />,
      label: '个人资料',
      onClick: () => setProfileOpen(true),
    },
    {
      key: 'settings',
      icon: <SettingOutlined />,
      label: '系统设置',
      onClick: () => navigate('/settings'),
    },
    { type: 'divider' as const },
    {
      key: 'logout',
      icon: <LogoutOutlined />,
      label: '退出登录',
      onClick: handleLogout,
    },
  ]

  return (
    <AntLayout className="min-h-screen">
      {/* ── 侧边栏 ── */}
      <Sider
        trigger={null}
        collapsible
        collapsed={collapsed}
        width={240}
        className="!fixed left-0 top-0 bottom-0 z-50 overflow-auto"
        style={{
          background: 'linear-gradient(180deg, #0f172a 0%, #1e293b 100%)',
          boxShadow: '4px 0 24px rgba(0,0,0,0.08)',
        }}
      >
        <SidebarLogo collapsed={collapsed} />

        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[selectedKey]}
          items={routes.map((route) => ({
            key: route.path,
            icon: route.icon,
            label: route.name,
            onClick: () => {
              window.history.pushState({}, '', route.path)
              window.dispatchEvent(new PopStateEvent('popstate'))
            },
          }))}
          className="!bg-transparent !border-none mt-4 px-3"
        />
      </Sider>

      {/* ── 主内容区 ── */}
      <AntLayout className="transition-all duration-300" style={{ marginLeft: collapsed ? 80 : 240 }}>
        {/* 顶栏 */}
        <Header
          className="!px-6 !h-16 flex items-center justify-between sticky top-0 z-40"
          style={{
            background: 'rgba(255,255,255,0.85)',
            backdropFilter: 'blur(12px)',
            borderBottom: '1px solid rgba(0,0,0,0.06)',
          }}
        >
          <div className="flex items-center gap-4">
            <button
              onClick={() => setCollapsed(!collapsed)}
              className="w-9 h-9 flex items-center justify-center rounded-lg hover:bg-surface-100 transition-colors"
            >
              {collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            </button>

            {/* 搜索框 */}
            <div
              onClick={() => setSearchOpen(true)}
              className="hidden md:flex items-center gap-2 px-4 py-2 rounded-lg bg-surface-100 cursor-pointer hover:bg-surface-200 transition-colors w-72"
            >
              <span className="text-surface-400 text-sm">搜索知识库、工具、会话...</span>
              <kbd className="ml-auto text-xs text-surface-400 bg-white px-1.5 py-0.5 rounded border">⌘K</kbd>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {/* 通知 */}
            <button
              className="w-9 h-9 flex items-center justify-center rounded-lg hover:bg-surface-100 transition-colors"
              onClick={() => setNotificationOpen(true)}
            >
              <BellOutlined className="text-surface-600" />
            </button>

            {/* 帮助 */}
            <button
              className="w-9 h-9 flex items-center justify-center rounded-lg hover:bg-surface-100 transition-colors"
              onClick={() => setHelpOpen(true)}
            >
              <QuestionCircleOutlined className="text-surface-600" />
            </button>

            {/* 用户菜单 */}
            <Dropdown menu={{ items: userMenuItems }}>
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg hover:bg-surface-100 cursor-pointer transition-colors">
                <Avatar size={32} icon={<UserOutlined />} className="bg-primary-500" />
                <span className="hidden md:block text-sm font-medium text-surface-700">
                  {user?.name || '管理员'}
                </span>
              </div>
            </Dropdown>
          </div>
        </Header>

        {/* 页面内容 */}
        <Content className="p-6 min-h-[calc(100vh-64px)]">
          <AnimatePresence mode="wait">
            <motion.div
              key={location.pathname}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.2 }}
            >
              {children}
            </motion.div>
          </AnimatePresence>
        </Content>
      </AntLayout>

      {/* 搜索弹窗 */}
      <SearchModal open={searchOpen} onClose={() => setSearchOpen(false)} />

      {/* 帮助弹窗 */}
      <HelpModal open={helpOpen} onClose={() => setHelpOpen(false)} />

      {/* 个人资料弹窗 */}
      <ProfileModal open={profileOpen} onClose={() => setProfileOpen(false)} />

      {/* 通知中心 */}
      <NotificationDropdown open={notificationOpen} onClose={() => setNotificationOpen(false)} />
    </AntLayout>
  )
}
