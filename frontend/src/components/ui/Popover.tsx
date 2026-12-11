import { Popover as P } from 'radix-ui'
import type { ComponentProps } from 'react'
import { cn } from './cn'

export const Popover = P.Root
export const PopoverTrigger = P.Trigger
export const PopoverClose = P.Close
export const PopoverAnchor = P.Anchor

export function PopoverContent({ className, sideOffset = 6, align = 'start', collisionPadding = 8, ...props }: ComponentProps<typeof P.Content>) {
  return (
    <P.Portal>
      <P.Content
        sideOffset={sideOffset}
        align={align}
        collisionPadding={collisionPadding}
        className={cn(
          'z-(--z-popover) max-h-(--radix-popover-content-available-height) w-72 max-w-(--radix-popover-content-available-width) origin-(--radix-popover-content-transform-origin) overflow-y-auto rounded-md border border-border bg-surface p-3 text-sm text-fg shadow-lg animate-fade-in focus:outline-none data-[state=closed]:animate-fade-out',
          className,
        )}
        {...props}
      />
    </P.Portal>
  )
}
