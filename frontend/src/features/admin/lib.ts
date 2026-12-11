import { useCallback, useEffect, useState } from 'react'

export { useIsWide } from '../../lib/media'
export { ageHours, timeAgo } from '../../lib/format'
export { ROLES, roleLabel } from '../../auth/roles'

export const SEARCH_DEBOUNCE_MS = 300

/**
 * A search box that types freely while the query it drives follows after a pause, so a list does
 * not refetch (or announce a new count) on every keystroke. `value` is the trimmed, settled text;
 * `reset` clears both at once so "Clear filters" takes effect immediately.
 */
export function useDebouncedInput(ms = SEARCH_DEBOUNCE_MS) {
  const [input, setInput] = useState('')
  const [value, setValue] = useState('')
  useEffect(() => {
    const next = input.trim()
    if (next === value) return
    const t = setTimeout(() => setValue(next), ms)
    return () => clearTimeout(t)
  }, [input, value, ms])
  const reset = useCallback(() => {
    setInput('')
    setValue('')
  }, [])
  return { input, setInput, value, reset }
}
