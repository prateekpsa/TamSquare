import { useState } from 'react'

/**
 * Keeps the last non-null value while an overlay closes. Dialogs and drawers are driven by state
 * such as "the user being deactivated"; that state is cleared the moment the overlay starts to
 * close, so without this the title and body flash their fallback text during the fade-out.
 */
export function useLatestWhileOpen<T>(value: T | null | undefined): T | null {
  const [last, setLast] = useState<T | null>(null)
  // Adjusting state while rendering (React's documented pattern for derived state): no extra effect pass.
  if (value != null && value !== last) setLast(value)
  return value ?? last
}
