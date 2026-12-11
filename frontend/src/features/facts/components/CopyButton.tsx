import { Check, Copy } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { IconButton } from '../../../components/ui'

/** Copies `text` to the clipboard and says so. Renders nothing where the clipboard API is unavailable. */
export function CopyButton({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  if (typeof navigator === 'undefined' || !navigator.clipboard) return null
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setDone(true)
      clearTimeout(timer.current)
      timer.current = setTimeout(() => setDone(false), 1800)
    } catch {
      toast.error('Could not copy to the clipboard.')
    }
  }
  return (
    <>
      <IconButton size="sm" label={label} icon={done ? <Check className="text-success-fg" /> : <Copy />} onClick={() => void copy()} />
      <span role="status" className="sr-only">
        {done ? 'Copied to the clipboard' : ''}
      </span>
    </>
  )
}
