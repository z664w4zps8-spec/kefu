/** 认证服务 */

import { get, post, put } from '@/api/client'
import type {
  LoginRequest,
  LoginResponse,
  CreateUserRequest,
  User,
  UpdateProfileRequest,
  ChangePasswordRequest,
  RegisterRequest,
  RegisterResponse,
} from '@/types/auth'

export const authService = {
  login(data: LoginRequest): Promise<LoginResponse> {
    return post<LoginResponse>('/auth/login', data)
  },

  register(data: RegisterRequest): Promise<RegisterResponse> {
    return post<RegisterResponse>('/auth/register', data)
  },

  getMe(): Promise<User> {
    return get<User>('/auth/me')
  },

  updateProfile(data: UpdateProfileRequest): Promise<User> {
    return put<User>('/auth/profile', data)
  },

  changePassword(data: ChangePasswordRequest): Promise<{ message: string }> {
    return post<{ message: string }>('/auth/change-password', data)
  },

  createUser(data: CreateUserRequest): Promise<User> {
    return post<User>('/auth/users', data)
  },
}
