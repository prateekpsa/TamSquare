import { useId } from 'react'
import { Link, useLocation } from 'react-router'
import { usePermissions } from '../../auth/usePermissions'
import { cn } from '../ui/cn'
import { Tooltip } from '../ui/Tooltip'
import { ADMIN_ITEMS, NAV_ITEMS, type NavItem } from './navItems'

function Item({ item, active, collapsed, onNavigate }: { item: NavItem; active: boolean; collapsed: boolean; onNavigate?: () => void }) {
  const Icon = item.icon
  const link = (
    <Link
      to={item.to}
      onClick={onNavigate}
      aria-current={active ? 'page' : undefined}
      aria-label={collapsed ? item.label : undefined}
      className={cn(
        'relative flex h-10 items-center gap-3 pointer-coarse:h-11 rounded-md px-3 font-heading text-sm text-fg no-underline transition-colors duration-(--motion-fast) hover:bg-surface-muted hover:text-fg',
        collapsed && 'justify-center px-0',
        active && 'bg-surface-brand font-semibold before:absolute before:inset-y-2 before:left-0 before:w-1 before:rounded-full before:bg-accent hover:bg-surface-brand',
      )}
    >
      <Icon aria-hidden className="size-5 shrink-0" />
      {!collapsed && <span className="truncate">{item.label}</span>}
    </Link>
  )
  return <li>{collapsed ? <Tooltip content={item.label} side="right">{link}</Tooltip> : link}</li>
}

/** Main navigation items, filtered by the user's permissions. Shared by the sidebar and the mobile sheet. */
export function NavList({ collapsed = false, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const { pathname } = useLocation()
  const { has, isAdmin } = usePermissions()
  const visible = (i: NavItem) => (!i.permission || has(i.permission)) && (!i.adminOnly || isAdmin)
  const admin = ADMIN_ITEMS.filter(visible)
  const adminId = useId()
  return (
    <div className="flex flex-col gap-4">
      <ul className="flex flex-col gap-1">
        {NAV_ITEMS.filter(visible).map((i) => (
          <Item key={i.to} item={i} active={i.match(pathname)} collapsed={collapsed} onNavigate={onNavigate} />
        ))}
      </ul>
      {admin.length > 0 && (
        <div className="flex flex-col gap-1">
          {collapsed ? (
            <hr className="mx-2 border-border" />
          ) : (
            <p id={adminId} className="px-3 text-xs font-semibold tracking-wide text-fg-subtle uppercase">
              Admin
            </p>
          )}
          <ul aria-labelledby={collapsed ? undefined : adminId} aria-label={collapsed ? 'Admin' : undefined} className="flex flex-col gap-1">
            {admin.map((i) => (
              <Item key={i.to} item={i} active={i.match(pathname)} collapsed={collapsed} onNavigate={onNavigate} />
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
