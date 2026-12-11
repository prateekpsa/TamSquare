import { Check, Copy } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { IconButton } from '../../components/ui'

/** Small icon button that copies `value` to the clipboard and confirms with a check mark and a toast. */
export function CopyButton({ value, what }: { value: string; what: string }) {
  const [done, setDone] = useState(false)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const copy = () => {
    if (!navigator.clipboard) return void toast.error('Copying is not available in this browser.')
    navigator.clipboard.writeText(value).then(
      () => {
        setDone(true)
        toast.success(`Copied ${what}.`)
        window.clearTimeout(timer.current)
        timer.current = window.setTimeout(() => setDone(false), 1500)
      },
      () => toast.error('Could not copy to the clipboard.'),
    )
  }
  return <IconButton size="sm" label={`Copy ${what}`} icon={done ? <Check /> : <Copy />} onClick={copy} className="size-6 [&_svg]:size-3.5" />
}
