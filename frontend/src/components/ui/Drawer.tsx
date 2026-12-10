import { Dialog as D } from 'radix-ui'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from './cn'

export interface DrawerProps {
  open: boolean
  onOpenChange(open: boolean): void
  title: ReactNode
  description?: ReactNode
  children?: ReactNode
  side?: 'right' | 'left'
  className?: string
}

/** Side panel built on Radix Dialog (focus trap, Escape, focus restore). */
export function Drawer({ open, onOpenChange, title, description, children, side = 'right', className }: DrawerProps) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-slate-900/30" />
        <D.Content
          className={cn(
            'fixed top-0 z-50 flex h-full w-[min(36rem,100vw)] flex-col bg-white shadow-xl focus:outline-none',
            side === 'right' ? 'right-0' : 'left-0',
            className,
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-slate-200 p-4">
            <div>
              <D.Title className="text-lg font-semibold">{title}</D.Title>
              <D.Description className={description ? 'text-sm text-slate-600' : 'sr-only'}>
                {description ?? title}
              </D.Description>
            </div>
            <D.Close aria-label="Close" className="rounded p-1 text-slate-500 hover:bg-slate-100">
              <X className="size-4" />
            </D.Close>
          </div>
          <div className="flex-1 overflow-y-auto p-4">{children}</div>
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}
