import type { InputHTMLAttributes, Ref } from 'react'
import { cn } from './cn'
import { controlClass } from './controlStyles'
import { useFieldControl } from './fieldContext'

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  ref?: Ref<HTMLInputElement>
}

export function Input({ className, type = 'text', ...props }: InputProps) {
  const p = useFieldControl(props)
  return <input type={type} className={cn(controlClass, 'h-10 pointer-coarse:h-11', className)} {...p} />
}
