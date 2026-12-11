import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Toaster, type ToasterProps } from 'sonner'
import { ApiError } from '../api/client'
import { AuthProvider } from '../auth/AuthProvider'
import { TooltipProvider } from '../components/ui/Tooltip'
import { useMediaQuery } from '../lib/media'

/** Toasts drawn entirely with theme tokens (Sonner's own colours are switched off). */
const TOAST_OPTIONS: ToasterProps['toastOptions'] = {
  unstyled: true,
  duration: 5000,
  classNames: {
    toast:
      'flex w-full items-start gap-3 rounded-md border border-border bg-surface p-3 font-sans text-sm text-fg shadow-lg sm:w-(--width) [&_[data-icon]]:mt-0.5 [&_[data-icon]_svg]:size-4',
    title: 'font-semibold',
    description: 'text-fg-muted',
    success: 'border-success-border [&_[data-icon]]:text-success-fg',
    error: 'border-danger-border [&_[data-icon]]:text-danger-fg',
    warning: 'border-warning-border [&_[data-icon]]:text-warning-fg',
    info: 'border-info-border [&_[data-icon]]:text-info-fg',
    actionButton: 'ml-auto shrink-0 rounded-md bg-primary px-2 py-1 text-xs font-medium text-on-primary hover:bg-primary-hover',
    cancelButton: 'shrink-0 rounded-md px-2 py-1 text-xs text-fg-muted hover:bg-neutral-bg',
  },
}

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        // Do not retry client errors (4xx); retry transient ones twice.
        retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2,
      },
    },
  })
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(makeQueryClient)
  // Phones get toasts at the top, so they never cover a form's primary button.
  const narrow = !useMediaQuery('(min-width: 40rem)', false)
  return (
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <AuthProvider>{children}</AuthProvider>
      </TooltipProvider>
      <Toaster position={narrow ? 'top-center' : 'bottom-right'} visibleToasts={4} toastOptions={TOAST_OPTIONS} className="z-(--z-toast)!" />
    </QueryClientProvider>
  )
}
