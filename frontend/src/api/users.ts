import type { Page } from './audit'
import { apiFetch } from './client'

export type UserRole = 'viewer' | 'analyst' | 'admin'

export type User = {
  id: string
  email: string
  display_name: string
  role: UserRole
  is_active: boolean
  last_login: string | null
  created_at: string
}

export type UserFilters = {
  q?: string
  role?: UserRole | ''
  /** Omit to list everyone; `true` for active accounts only. */
  active?: boolean
}

export type NewUser = { email: string; display_name: string; role: UserRole; password: string }
export type UserChanges = Partial<Pick<User, 'display_name' | 'role' | 'is_active'>>

export const listUsers = (filters: UserFilters, cursor?: string | null, signal?: AbortSignal) => {
  const q = new URLSearchParams({ page_size: '50' })
  if (filters.q) q.set('q', filters.q)
  if (filters.role) q.set('role', filters.role)
  if (filters.active !== undefined) q.set('active', String(filters.active))
  if (cursor) q.set('cursor', cursor)
  return apiFetch<Page<User>>(`/users?${q}`, { signal })
}

export const createUser = (body: NewUser) => apiFetch<User>('/users', { method: 'POST', body })

export const updateUser = (id: string, changes: UserChanges) =>
  apiFetch<User>(`/users/${encodeURIComponent(id)}`, { method: 'PATCH', body: changes })
