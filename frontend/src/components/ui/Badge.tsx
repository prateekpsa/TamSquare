import type { ReactNode } from 'react'
import { cn } from './cn'

const TONES = {
  neutral: 'bg-slate-100 text-slate-700',
  info: 'bg-blue-100 text-blue-800',
  success: 'bg-green-100 text-green-800',
  warning: 'bg-amber-100 text-amber-800',
  danger: 'bg-red-100 text-red-800',
}
export type BadgeTone = keyof typeof TONES

export function Badge({
  tone = 'neutral',
  children,
  className,
  title,
}: {
  tone?: BadgeTone
  children: ReactNode
  className?: string
  title?: string
}) {
  return (
    <span
      title={title}
      className={cn('inline-flex items-center rounded px-2 py-0.5 text-xs font-medium', TONES[tone], className)}
    >
      {children}
    </span>
  )
}
