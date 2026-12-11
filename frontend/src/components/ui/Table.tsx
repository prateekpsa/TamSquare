import type { HTMLAttributes, ReactNode, TdHTMLAttributes, ThHTMLAttributes } from 'react'
import { cn } from './cn'
import { useScrollEdges } from './useScrollEdges'

/*
 * Brand table: petrol header row with white text, no row fills, hairline rules.
 * Numbers: pass `numeric` to Th/Td to right-align with tabular figures.
 */

export function Table({ caption, captionHidden = false, className, children, ...props }: HTMLAttributes<HTMLTableElement> & {
  caption?: ReactNode
  /** Keep the caption for screen readers only. */
  captionHidden?: boolean
}) {
  const scroll = useScrollEdges<HTMLDivElement>()
  return (
    // Focusable only while it scrolls, so keyboard users can reach the hidden columns; the edge fades hint at them.
    <div
      ref={scroll.ref}
      tabIndex={scroll.scrollable ? 0 : undefined}
      {...scroll.attrs}
      className="scroll-fade w-full overflow-x-auto rounded-md border border-border bg-surface"
    >
      <table className={cn('w-full border-collapse text-sm', className)} {...props}>
        {caption && (
          <caption className={cn('px-3 py-2 text-left text-sm text-fg-muted', captionHidden && 'sr-only')}>{caption}</caption>
        )}
        {children}
      </table>
    </div>
  )
}

export const THead = (p: HTMLAttributes<HTMLTableSectionElement>) => (
  <thead {...p} className={cn('bg-table-header text-table-header-fg', p.className)} />
)
export const TBody = (p: HTMLAttributes<HTMLTableSectionElement>) => <tbody {...p} />

export function Tr({ interactive = false, className, ...props }: HTMLAttributes<HTMLTableRowElement> & { interactive?: boolean }) {
  return (
    <tr
      className={cn(
        'border-b border-border last:border-b-0',
        interactive && 'cursor-pointer transition-colors duration-(--motion-fast) hover:bg-surface-muted',
        className,
      )}
      {...props}
    />
  )
}

export function Th({ numeric = false, className, scope = 'col', ...props }: ThHTMLAttributes<HTMLTableCellElement> & { numeric?: boolean }) {
  return (
    <th
      scope={scope}
      className={cn('px-3 py-2 text-left font-heading font-semibold whitespace-nowrap', numeric && 'text-right', className)}
      {...props}
    />
  )
}

export function Td({ numeric = false, className, ...props }: TdHTMLAttributes<HTMLTableCellElement> & { numeric?: boolean }) {
  return <td className={cn('px-3 py-2 align-top text-fg', numeric && 'text-right tabular-nums', className)} {...props} />
}
