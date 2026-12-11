import { useEffect } from 'react'

/**
 * Scrolls to and focuses the element with this id once it is rendered (a tab or a status
 * switch may still be loading), trying for about three seconds. `done` is called either way so
 * the caller can clear its request. With `onlyIfIdle`, focus is left alone when the user has
 * already moved it somewhere on the page.
 */
export function useFocusWhenReady(target: string | null, done: () => void, { onlyIfIdle = false } = {}) {
  useEffect(() => {
    if (!target) return
    let tries = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    const attempt = () => {
      const el = document.getElementById(target)
      if (el) {
        const active = document.activeElement
        if (!onlyIfIdle || !active || active === document.body || active === document.documentElement) {
          el.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
          el.focus({ preventScroll: true })
        }
        done()
      } else if (++tries >= 40) done()
      else timer = setTimeout(attempt, 75)
    }
    const raf = requestAnimationFrame(attempt)
    return () => {
      cancelAnimationFrame(raf)
      clearTimeout(timer)
    }
  }, [target, done, onlyIfIdle])
}
