import { Popover as P } from 'radix-ui'
import type { ComponentProps } from 'react'
import { cn } from './cn'

export const Popover = P.Root
export const PopoverTrigger = P.Trigger
export const PopoverClose = P.Close
export const PopoverAnchor = P.Anchor

export function PopoverContent({ className, sideOffset = 6, align = 'start', ...props }: ComponentProps<typeof P.Content>) {
  return (
    <P.Portal>
      <P.Content
        sideOffset={sideOffset}
        align={align}
        className={cn(
          'z-(--z-dropdown) w-72 rounded-md border border-border bg-surface p-3 text-sm text-fg shadow-lg animate-fade-in focus:outline-none',
          className,
        )}
        {...props}
      />
    </P.Portal>
  )
}
