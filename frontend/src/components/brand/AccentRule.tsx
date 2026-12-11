import { cn } from '../ui/cn'

/** The brand's magenta accent bar, placed under page titles. Decorative. */
export function AccentRule({ className }: { className?: string }) {
  return <span aria-hidden className={cn('block h-1 w-10 rounded-full bg-accent', className)} />
}
