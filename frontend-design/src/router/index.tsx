import type { ReactNode } from 'react'
import {
  MessageOutlined,
  DashboardOutlined,
  BookOutlined,
  ExperimentOutlined,
  HistoryOutlined,
  ToolOutlined,
  AuditOutlined,
  SettingOutlined,
} from '@ant-design/icons'
import { ChatPage } from '@/pages/Chat'
import { DashboardPage } from '@/pages/Dashboard'
import { KnowledgePage } from '@/pages/Knowledge'
import { ExperimentPage } from '@/pages/Experiment'
import { ReplayPage } from '@/pages/Replay'
import { ToolsPage } from '@/pages/Tools'
import { AuditPage } from '@/pages/Audit'
import { SettingsPage } from '@/pages/Settings'
import { LoginPage } from '@/pages/Login'
import { AuthGuard } from '@/components/AuthGuard'

export interface AppRoute {
  path: string
  name?: string
  icon?: ReactNode
  element?: ReactNode
  children?: AppRoute[]
}

export const routes: AppRoute[] = [
  {
    path: '/',
    name: '对话',
    icon: <MessageOutlined />,
    element: <AuthGuard><ChatPage /></AuthGuard>,
  },
  {
    path: '/dashboard',
    name: '监控面板',
    icon: <DashboardOutlined />,
    element: <AuthGuard><DashboardPage /></AuthGuard>,
  },
  {
    path: '/knowledge',
    name: '知识库',
    icon: <BookOutlined />,
    element: <AuthGuard><KnowledgePage /></AuthGuard>,
  },
  {
    path: '/experiment',
    name: 'A/B 实验',
    icon: <ExperimentOutlined />,
    element: <AuthGuard><ExperimentPage /></AuthGuard>,
  },
  {
    path: '/replay',
    name: '会话回放',
    icon: <HistoryOutlined />,
    element: <AuthGuard><ReplayPage /></AuthGuard>,
  },
  {
    path: '/tools',
    name: 'MCP 工具',
    icon: <ToolOutlined />,
    element: <AuthGuard><ToolsPage /></AuthGuard>,
  },
  {
    path: '/audit',
    name: '审计日志',
    icon: <AuditOutlined />,
    element: <AuthGuard><AuditPage /></AuthGuard>,
  },
  {
    path: '/settings',
    name: '系统设置',
    icon: <SettingOutlined />,
    element: <AuthGuard><SettingsPage /></AuthGuard>,
  },
]

/** 公开路由（无需登录） */
export const publicRoutes: AppRoute[] = [
  {
    path: '/login',
    element: <LoginPage />,
  },
]
