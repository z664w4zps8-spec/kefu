import { useEffect, useMemo, useState } from 'react'
import {
  Modal,
  Tabs,
  Form,
  Input,
  Button,
  Tag,
  Spin,
  Avatar,
  message,
  Space,
  Divider,
} from 'antd'
import {
  UserOutlined,
  SafetyOutlined,
  LockOutlined,
  IdcardOutlined,
  CheckCircleOutlined,
  KeyOutlined,
} from '@ant-design/icons'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { authService } from '@/services/auth.service'
import { useAuthStore } from '@/store/auth'
import { formatBeijingTime } from '@/utils/format'
import type { User } from '@/types/auth'

interface ProfileModalProps {
  open: boolean
  onClose: () => void
}

const roleLabels: Record<string, { color: string; label: string; desc: string }> = {
  admin: { color: 'red', label: '管理员', desc: '系统全部权限' },
  agent: { color: 'blue', label: '坐席', desc: '客服业务处理' },
  user: { color: 'green', label: '用户', desc: '基础会话权限' },
}

function initials(name: string): string {
  const t = (name || '').trim()
  if (!t) return '?'
  if (/^[a-zA-Z]/.test(t)) return t.slice(0, 2).toUpperCase()
  return t.slice(0, 1)
}

export function ProfileModal({ open, onClose }: ProfileModalProps) {
  const [tab, setTab] = useState('profile')
  const qc = useQueryClient()
  const updateStoreUser = useAuthStore((s) => s.login)
  const token = useAuthStore((s) => s.token)
  const storeUser = useAuthStore((s) => s.user)

  const { data: user, isLoading, refetch } = useQuery({
    queryKey: ['current-user'],
    queryFn: () => authService.getMe(),
    enabled: open,
    staleTime: 30_000,
  })

  useEffect(() => {
    if (open) {
      setTab('profile')
      void refetch()
    }
  }, [open, refetch])

  const profileMutation = useMutation({
    mutationFn: (username: string) => authService.updateProfile({ username }),
    onSuccess: (profile) => {
      message.success('资料已保存')
      qc.setQueryData(['current-user'], profile)
      qc.invalidateQueries({ queryKey: ['me'] })
      if (token && storeUser) {
        updateStoreUser(token, {
          ...storeUser,
          name: profile.username,
          id: profile.user_id,
          role: profile.role,
        })
      }
    },
  })

  const passwordMutation = useMutation({
    mutationFn: (data: { old_password: string; new_password: string }) =>
      authService.changePassword(data),
    onSuccess: (res) => {
      message.success(res.message || '密码已更新')
      setTab('profile')
    },
  })

  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      width={560}
      centered
      styles={{
        content: { padding: 0, borderRadius: 20, overflow: 'hidden' },
        body: { padding: 0 },
      }}
      closable
    >
      {isLoading || !user ? (
        <div className="flex items-center justify-center py-20">
          <Spin />
        </div>
      ) : (
        <div className="profile-shell">
          <ProfileHero user={user} />
          <div className="px-6 pb-6">
            <Tabs
              activeKey={tab}
              onChange={setTab}
              items={[
                {
                  key: 'profile',
                  label: (
                    <span className="flex items-center gap-1.5">
                      <IdcardOutlined /> 基本资料
                    </span>
                  ),
                  children: (
                    <ProfileTab
                      user={user}
                      saving={profileMutation.isPending}
                      onSave={(name) => profileMutation.mutate(name)}
                    />
                  ),
                },
                {
                  key: 'security',
                  label: (
                    <span className="flex items-center gap-1.5">
                      <LockOutlined /> 安全与密码
                    </span>
                  ),
                  children: (
                    <PasswordTab
                      loading={passwordMutation.isPending}
                      onSubmit={(old_password, new_password) =>
                        passwordMutation.mutate({ old_password, new_password })
                      }
                    />
                  ),
                },
              ]}
            />
          </div>
        </div>
      )}
    </Modal>
  )
}

function ProfileHero({ user }: { user: User }) {
  const roleConfig = roleLabels[user.role] ?? { color: 'default', label: user.role, desc: '' }
  return (
    <div className="relative overflow-hidden px-6 pt-8 pb-6">
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 80% 120% at 10% -20%, rgba(14, 116, 144, 0.22), transparent 55%), linear-gradient(135deg, #0f172a 0%, #164e63 48%, #0e7490 100%)',
        }}
      />
      <div
        className="absolute inset-0 opacity-[0.12]"
        style={{
          backgroundImage:
            'linear-gradient(rgba(255,255,255,.35) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,.35) 1px, transparent 1px)',
          backgroundSize: '24px 24px',
        }}
      />
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
        className="relative flex items-center gap-4"
      >
        <Avatar
          size={72}
          className="!bg-cyan-400/90 !text-slate-900 !text-xl !font-semibold !border-2 !border-white/40 !shadow-lg"
        >
          {initials(user.username)}
        </Avatar>
        <div className="min-w-0 text-white">
          <div className="text-xl font-semibold tracking-tight truncate">{user.username}</div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-cyan-50/85">
            <span className="font-mono text-xs opacity-90">@{user.login_name || user.user_id}</span>
            <Tag color={roleConfig.color} className="!m-0 !border-0">
              {roleConfig.label}
            </Tag>
          </div>
          {roleConfig.desc && (
            <div className="mt-1 text-xs text-cyan-100/70">{roleConfig.desc}</div>
          )}
        </div>
      </motion.div>
    </div>
  )
}

function ProfileTab({
  user,
  saving,
  onSave,
}: {
  user: User
  saving: boolean
  onSave: (username: string) => void
}) {
  const [form] = Form.useForm()
  const roleConfig = roleLabels[user.role] ?? { color: 'default', label: user.role, desc: '' }
  const permissions = user.permissions?.length
    ? user.permissions
    : roleLabels[user.role]
      ? []
      : []

  useEffect(() => {
    form.setFieldsValue({ username: user.username })
  }, [user.username, form])

  const meta = useMemo(
    () => [
      { label: '用户 ID', value: user.user_id },
      { label: '登录名', value: user.login_name || user.user_id },
      { label: '创建时间', value: formatBeijingTime(user.created_at) },
      { label: '最近更新', value: formatBeijingTime(user.updated_at) },
    ],
    [user],
  )

  return (
    <div className="space-y-5 pt-1">
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        onFinish={(v) => onSave(String(v.username || '').trim())}
      >
        <Form.Item
          name="username"
          label="显示名称"
          rules={[
            { required: true, message: '请输入显示名称' },
            { max: 32, message: '最多 32 个字符' },
          ]}
        >
          <Input prefix={<UserOutlined className="text-surface-400" />} placeholder="对外展示的名称" maxLength={32} />
        </Form.Item>
        <div className="flex justify-end">
          <Button type="primary" htmlType="submit" loading={saving} className="!bg-cyan-700 hover:!bg-cyan-800">
            保存资料
          </Button>
        </div>
      </Form>

      <Divider className="!my-2" />

      <div className="grid grid-cols-2 gap-3">
        {meta.map((item) => (
          <div key={item.label} className="rounded-xl bg-surface-50 border border-surface-100 px-3 py-2.5">
            <div className="text-[11px] uppercase tracking-wide text-surface-400">{item.label}</div>
            <div className="mt-0.5 text-sm text-surface-700 font-mono truncate" title={item.value}>
              {item.value || '-'}
            </div>
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-surface-100 p-4">
        <div className="flex items-center gap-2 text-sm font-medium text-surface-700 mb-3">
          <SafetyOutlined className="text-cyan-700" />
          角色权限
          <Tag color={roleConfig.color} className="!m-0">{roleConfig.label}</Tag>
        </div>
        {permissions.length > 0 ? (
          <div className="flex flex-wrap gap-2">
            {permissions.map((p) => (
              <span
                key={p}
                className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-full bg-cyan-50 text-cyan-800 border border-cyan-100"
              >
                <CheckCircleOutlined />
                {p}
              </span>
            ))}
          </div>
        ) : (
          <div className="text-xs text-surface-400">暂无权限明细</div>
        )}
      </div>
    </div>
  )
}

function PasswordTab({
  loading,
  onSubmit,
}: {
  loading: boolean
  onSubmit: (oldPassword: string, newPassword: string) => void
}) {
  const [form] = Form.useForm()

  return (
    <div className="pt-1">
      <div className="mb-4 rounded-xl bg-amber-50 border border-amber-100 px-3 py-2.5 text-xs text-amber-800">
        修改成功后请牢记新密码；下次登录使用新密码。演示账号默认曾为 admin123 / agent123。
      </div>
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        onFinish={(v) => {
          onSubmit(v.old_password, v.new_password)
          form.resetFields()
        }}
      >
        <Form.Item
          name="old_password"
          label="原密码"
          rules={[{ required: true, message: '请输入原密码' }]}
        >
          <Input.Password prefix={<KeyOutlined className="text-surface-400" />} placeholder="当前登录密码" />
        </Form.Item>
        <Form.Item
          name="new_password"
          label="新密码"
          rules={[
            { required: true, message: '请输入新密码' },
            { min: 6, message: '至少 6 位' },
            { max: 72, message: '密码过长' },
          ]}
        >
          <Input.Password prefix={<LockOutlined className="text-surface-400" />} placeholder="至少 6 位" />
        </Form.Item>
        <Form.Item
          name="confirm_password"
          label="确认新密码"
          dependencies={['new_password']}
          rules={[
            { required: true, message: '请再次输入新密码' },
            ({ getFieldValue }) => ({
              validator(_, value) {
                if (!value || getFieldValue('new_password') === value) return Promise.resolve()
                return Promise.reject(new Error('两次输入不一致'))
              },
            }),
          ]}
        >
          <Input.Password prefix={<LockOutlined className="text-surface-400" />} placeholder="再次输入新密码" />
        </Form.Item>
        <Space className="w-full justify-end">
          <Button onClick={() => form.resetFields()}>清空</Button>
          <Button type="primary" htmlType="submit" loading={loading} className="!bg-cyan-700 hover:!bg-cyan-800">
            更新密码
          </Button>
        </Space>
      </Form>
    </div>
  )
}
