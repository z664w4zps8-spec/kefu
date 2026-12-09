/** 认证 Hooks */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { authService } from '@/services/auth.service'
import { useAuthStore } from '@/store/auth'
import type { LoginRequest, RegisterRequest } from '@/types/auth'

function applyAuthSession(
  loginStore: (token: string, user: { id: string; name: string; email: string; role: string }) => void,
  qc: ReturnType<typeof useQueryClient>,
  res: { access_token: string; user: { user_id: string; username: string; role: string } },
) {
  loginStore(res.access_token, {
    id: res.user.user_id,
    name: res.user.username,
    email: '',
    role: res.user.role,
  })
  qc.invalidateQueries({ queryKey: ['me'] })
  qc.invalidateQueries({ queryKey: ['current-user'] })
}

export function useLogin() {
  const qc = useQueryClient()
  const loginStore = useAuthStore((s) => s.login)

  return useMutation({
    mutationFn: (data: LoginRequest) => authService.login(data),
    onSuccess: (res) => applyAuthSession(loginStore, qc, res),
  })
}

export function useRegister() {
  const qc = useQueryClient()
  const loginStore = useAuthStore((s) => s.login)

  return useMutation({
    mutationFn: (data: RegisterRequest) => authService.register(data),
    onSuccess: (res) => applyAuthSession(loginStore, qc, res),
  })
}

export function useCurrentUser() {
  return useQuery({
    queryKey: ['me'],
    queryFn: () => authService.getMe(),
    enabled: !!useAuthStore.getState().token,
    retry: 1,
  })
}
