import { cn } from './cn'

/** Loading placeholder. Hidden from assistive tech: pair it with a role="status" message. */
export function Skeleton({ className }: { className?: string }) {
  return <span aria-hidden className={cn('block h-4 animate-pulse rounded-sm bg-neutral-bg', className)} />
}
