import { Drawer } from '../ui/Drawer'
import { NavList } from './NavList'

/** Below lg: the navigation as a sheet from the left (Radix Dialog: focus trap, Escape). */
export function MobileNav({ open, onOpenChange }: { open: boolean; onOpenChange(open: boolean): void }) {
  return (
    <Drawer open={open} onOpenChange={onOpenChange} side="left" title="Menu" className="w-sidebar max-w-full">
      <nav aria-label="Main">
        <NavList onNavigate={() => onOpenChange(false)} />
      </nav>
    </Drawer>
  )
}
