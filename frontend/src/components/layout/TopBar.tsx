import { Menu } from 'lucide-react'
import { Link } from 'react-router'
import { brand } from '../../theme/brand'
import { Logo } from '../brand/Logo'
import { IconButton } from '../ui/IconButton'
import { UserMenu } from './UserMenu'

export function TopBar({ onOpenNav }: { onOpenNav(): void }) {
  return (
    <header className="sticky top-0 z-(--z-sticky) flex h-topbar items-center gap-3 border-b border-border bg-surface px-3 lg:px-4">
      <IconButton label="Open menu" icon={<Menu />} className="lg:hidden" onClick={onOpenNav} />
      <Link to="/" className="flex min-w-0 items-center gap-3 rounded-md no-underline" aria-label={`${brand.productName} home`}>
        <Logo variant="horizontal" size="md" decorative />
        <span aria-hidden className="h-6 w-px bg-border max-[22rem]:hidden" />
        <span className="truncate font-heading text-lg font-semibold text-fg-heading max-[22rem]:hidden">{brand.productName}</span>
      </Link>
      <div className="ml-auto">
        <UserMenu />
      </div>
    </header>
  )
}
