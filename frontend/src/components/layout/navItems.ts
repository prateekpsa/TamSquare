import { Database, LayoutList, PlusCircle, ScrollText, Users, type LucideIcon } from 'lucide-react'

export interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  /** Which paths count as this item being active. */
  match(pathname: string): boolean
  /** Permission needed to see it (usePermissions().has). */
  permission?: string
  adminOnly?: boolean
}

export const NAV_ITEMS: NavItem[] = [
  {
    to: '/',
    label: 'Estimates',
    icon: LayoutList,
    match: (p) => p === '/' || (p.startsWith('/estimates/') && p !== '/estimates/new'),
  },
  { to: '/estimates/new', label: 'New estimate', icon: PlusCircle, permission: 'estimate.create', match: (p) => p === '/estimates/new' },
  { to: '/sources', label: 'Sources', icon: Database, match: (p) => p.startsWith('/sources') },
]

/** Shown under an "Admin" heading. Templates joins here later. */
export const ADMIN_ITEMS: NavItem[] = [
  { to: '/admin/users', label: 'Users', icon: Users, adminOnly: true, match: (p) => p.startsWith('/admin/users') },
  { to: '/admin/audit', label: 'Audit', icon: ScrollText, adminOnly: true, match: (p) => p.startsWith('/admin/audit') },
]
