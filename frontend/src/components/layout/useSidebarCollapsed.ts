import { useCallback, useState } from 'react'

const KEY = 'tamsquare.sidebar.collapsed'

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === '1'
  } catch {
    return false
  }
}

/** Sidebar collapsed state, remembered across visits in localStorage. */
export function useSidebarCollapsed() {
  const [collapsed, setCollapsed] = useState(read)
  const toggle = useCallback(() => {
    setCollapsed((c) => {
      try {
        localStorage.setItem(KEY, c ? '0' : '1')
      } catch {
        // Storage can be unavailable (private mode); the toggle still works for this visit.
      }
      return !c
    })
  }, [])
  return [collapsed, toggle] as const
}
