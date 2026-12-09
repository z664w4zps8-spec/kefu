import { useState } from 'react'
import { Form, Input, Button, Card, message, Avatar, Segmented } from 'antd'
import { UserOutlined, LockOutlined, RobotOutlined, IdcardOutlined } from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { useLogin, useRegister } from '@/hooks/useAuth'
import { useAuthStore } from '@/store/auth'

type AuthMode = 'login' | 'register'

export function LoginPage() {
  const [messageApi, messageContext] = message.useMessage()
  const [mode, setMode] = useState<AuthMode>('login')
  const [form] = Form.useForm()
  const navigate = useNavigate()
  const loginMutation = useLogin()
  const registerMutation = useRegister()
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  const loading = loginMutation.isPending || registerMutation.isPending

  if (isAuthenticated) {
    navigate('/', { replace: true })
    return null
  }

  const handleFinish = (values: {
    username: string
    password: string
    display_name?: string
    confirm_password?: string
  }) => {
    if (mode === 'login') {
      loginMutation.mutate(
        { username: values.username.trim(), password: values.password },
        {
          onError: (error) => messageApi.error(error.message || '登录失败，请重试'),
          onSuccess: () => {
            messageApi.success('登录成功')
            navigate('/', { replace: true })
          },
        },
      )
      return
    }

    registerMutation.mutate(
      {
        username: values.username.trim(),
        password: values.password,
        display_name: values.display_name?.trim() || undefined,
      },
      {
        onError: (error) => messageApi.error(error.message || '注册失败，请重试'),
        onSuccess: () => {
          messageApi.success('注册成功，已自动登录')
          navigate('/', { replace: true })
        },
      },
    )
  }

  const switchMode = (next: AuthMode) => {
    setMode(next)
    form.resetFields()
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 flex items-center justify-center p-4">
      {messageContext}
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        <div className="absolute -top-40 -right-40 w-80 h-80 bg-cyan-500/10 rounded-full blur-3xl" />
        <div className="absolute -bottom-40 -left-40 w-80 h-80 bg-slate-500/20 rounded-full blur-3xl" />
      </div>

      <Card className="!rounded-2xl !shadow-2xl w-full max-w-md relative z-10">
        <div className="text-center mb-6">
          <Avatar size={64} icon={<RobotOutlined />} className="bg-primary-500 mb-4" />
          <h1 className="text-2xl font-semibold text-surface-800 m-0">客服助手</h1>
          <p className="text-sm text-surface-500 mt-2">
            {mode === 'login' ? '登录后开始使用客服助手' : '注册普通用户账号'}
          </p>
        </div>

        <div className="mb-5 flex justify-center">
          <Segmented
            value={mode}
            onChange={(v) => switchMode(v as AuthMode)}
            options={[
              { label: '登录', value: 'login' },
              { label: '注册', value: 'register' },
            ]}
          />
        </div>

        <Form
          form={form}
          layout="vertical"
          onFinish={handleFinish}
        >
          <Form.Item
            name="username"
            label={mode === 'login' ? '登录名' : '登录名'}
            rules={[
              { required: true, message: '请输入登录名' },
              ...(mode === 'register'
                ? [
                    {
                      pattern: /^[a-zA-Z][a-zA-Z0-9_]{2,31}$/,
                      message: '字母开头，3-32 位，仅字母/数字/下划线',
                    },
                  ]
                : []),
            ]}
          >
            <Input
              prefix={<UserOutlined className="text-surface-400" />}
              placeholder={mode === 'register' ? '例如 demo_user' : '用户名'}
              size="large"
              className="!rounded-lg"
              autoComplete="username"
            />
          </Form.Item>

          {mode === 'register' && (
            <Form.Item
              name="display_name"
              label="显示名称"
              rules={[{ max: 32, message: '最多 32 个字符' }]}
            >
              <Input
                prefix={<IdcardOutlined className="text-surface-400" />}
                placeholder="可选，默认与登录名相同"
                size="large"
                className="!rounded-lg"
              />
            </Form.Item>
          )}

          <Form.Item
            name="password"
            label="密码"
            rules={[
              { required: true, message: '请输入密码' },
              ...(mode === 'register' ? [{ min: 6, message: '至少 6 位' }] : []),
            ]}
          >
            <Input.Password
              prefix={<LockOutlined className="text-surface-400" />}
              placeholder="密码"
              size="large"
              className="!rounded-lg"
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            />
          </Form.Item>

          {mode === 'register' && (
            <Form.Item
              name="confirm_password"
              label="确认密码"
              dependencies={['password']}
              rules={[
                { required: true, message: '请再次输入密码' },
                ({ getFieldValue }) => ({
                  validator(_, value) {
                    if (!value || getFieldValue('password') === value) return Promise.resolve()
                    return Promise.reject(new Error('两次密码不一致'))
                  },
                }),
              ]}
            >
              <Input.Password
                prefix={<LockOutlined className="text-surface-400" />}
                placeholder="再次输入密码"
                size="large"
                className="!rounded-lg"
                autoComplete="new-password"
              />
            </Form.Item>
          )}

          <Form.Item className="!mb-0">
            <Button
              type="primary"
              htmlType="submit"
              loading={loading}
              block
              size="large"
              className="!rounded-lg !bg-primary-500 hover:!bg-primary-600 !h-11"
            >
              {mode === 'login' ? '登录' : '注册并登录'}
            </Button>
          </Form.Item>
        </Form>

        <div className="mt-6 pt-4 border-t border-surface-100 text-center space-y-1">
          {mode === 'login' ? (
            <>
              <button
                type="button"
                className="text-xs text-primary-500 hover:text-primary-600"
                onClick={() => switchMode('register')}
              >
                没有账号？去注册
              </button>
            </>
          ) : (
            <button
              type="button"
              className="text-xs text-primary-500 hover:text-primary-600"
              onClick={() => switchMode('login')}
            >
              已有账号？去登录
            </button>
          )}
        </div>
      </Card>
    </div>
  )
}
