import type { Ref, TextareaHTMLAttributes } from 'react'
import { cn } from './cn'
import { controlClass } from './controlStyles'
import { useFieldControl } from './fieldContext'

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  ref?: Ref<HTMLTextAreaElement>
}

export function Textarea({ className, rows = 3, ...props }: TextareaProps) {
  const p = useFieldControl(props)
  return <textarea rows={rows} className={cn(controlClass, 'py-2 leading-relaxed', className)} {...p} />
}
