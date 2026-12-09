/** 认证相关类型 */

import type { Role } from './common'

export interface User {
  user_id: string
  username: string
  role: Role
  login_name?: string
  permissions?: string[]
  created_at?: string | null
  updated_at?: string | null
}

export interface LoginRequest {
  username: string
  password: string
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user: User
}

export interface CreateUserRequest {
  username: string
  password: string
  role: Role
}

export interface RegisterRequest {
  username: string
  password: string
  display_name?: string
}

export interface RegisterResponse extends LoginResponse {
  message?: string
}

export interface UpdateProfileRequest {
  username: string
}

export interface ChangePasswordRequest {
  old_password: string
  new_password: string
}
