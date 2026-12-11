import { useCallback, useState } from 'react'

export const DISCARD_TITLE = 'Discard your changes?'
export const DISCARD_DESCRIPTION = 'You have edits that are not saved. If you leave now they will be lost.'

/**
 * Which forms on the page hold unsaved edits. Each form reports under its own key and must report
 * `false` when it goes away, so a tab that unmounts never leaves the page marked dirty.
 */
export function useDirtyRegistry() {
  const [keys, setKeys] = useState<ReadonlySet<string>>(new Set())
  const report = useCallback((key: string, dirty: boolean) => {
    setKeys((prev) => {
      if (prev.has(key) === dirty) return prev
      const next = new Set(prev)
      if (dirty) next.add(key)
      else next.delete(key)
      return next
    })
  }, [])
  return { dirty: keys.size > 0, report }
}
