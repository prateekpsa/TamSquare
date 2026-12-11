import { Check, Copy } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { IconButton } from './IconButton'

/**
 * Small icon button that copies `value` to the clipboard and confirms with a check mark and a toast.
 * `label` is the accessible name, e.g. "Copy request ID". Always rendered: where the clipboard API is
 * missing (insecure context) pressing it says so, rather than the control silently not being there.
 */
export function CopyButton({ value, label }: { value: string; label: string }) {
  const [done, setDone] = useState(false)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const copy = () => {
    if (!navigator.clipboard) return void toast.error('Copying is not available here. Select the text and copy it instead.')
    navigator.clipboard.writeText(value).then(
      () => {
        setDone(true)
        toast.success('Copied to the clipboard.')
        window.clearTimeout(timer.current)
        timer.current = window.setTimeout(() => setDone(false), 1800)
      },
      () => toast.error('Could not copy to the clipboard.'),
    )
  }
  return <IconButton size="sm" label={label} icon={done ? <Check className="text-success-fg" /> : <Copy />} onClick={copy} />
}
