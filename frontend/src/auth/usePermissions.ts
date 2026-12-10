import { useMemo } from 'react'
import { useAuth } from './AuthProvider'

/** UI shaping only; the backend enforces every check. */
export function usePermissions(): { has(perm: string): boolean; isAdmin: boolean; roles: string[] } {
  const { user } = useAuth()
  return useMemo(() => {
    const roles = user?.roles ?? []
    const perms = new Set(user?.permissions ?? [])
    const isAdmin = roles.includes('admin')
    return { roles, isAdmin, has: (perm: string) => isAdmin || perms.has(perm) }
  }, [user])
}
