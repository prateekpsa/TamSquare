import { PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import { memo } from 'react'
import { IconButton } from '../ui/IconButton'
import { cn } from '../ui/cn'
import { Tooltip } from '../ui/Tooltip'
import { NavList } from './NavList'

/**
 * Desktop sidebar (lg and up). Below lg, the TopBar's menu button opens MobileNav instead.
 * The outer column stretches the full page height (so the white panel and its rule never end
 * mid-page); the nav inside it sticks under the top bar and scrolls on its own if it is too tall.
 */
export const Sidebar = memo(function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle(): void }) {
  return (
    <div
      className={cn(
        'hidden shrink-0 border-r border-border bg-surface transition-width duration-(--motion-base) ease-standard lg:block',
        collapsed ? 'w-sidebar-collapsed' : 'w-sidebar',
      )}
    >
      <nav aria-label="Main" className="sticky top-topbar flex h-below-topbar flex-col justify-between overflow-x-hidden overflow-y-auto p-3">
        <NavList collapsed={collapsed} />
        <div className={cn('flex', collapsed ? 'justify-center' : 'justify-end')}>
          <Tooltip content={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} side="right">
            <IconButton
              size="sm"
              label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              aria-expanded={!collapsed}
              icon={collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
              onClick={onToggle}
              title=""
            />
          </Tooltip>
        </div>
      </nav>
    </div>
  )
})
