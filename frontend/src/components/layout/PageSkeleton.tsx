import { Skeleton } from '../ui/Skeleton'

/**
 * Placeholder while a page's code or first data loads. Announced once as a status.
 * `detail` adds the breadcrumb and tab strip of an estimate page; `list` a table of rows.
 */
export function PageSkeleton({ label = 'Loading page…', variant = 'default' }: { label?: string; variant?: 'default' | 'list' | 'detail' }) {
  return (
    <div role="status" className="space-y-6">
      <span className="sr-only">{label}</span>
      <div className="space-y-3">
        {variant === 'detail' && <Skeleton className="h-4 w-56 max-w-full" />}
        <Skeleton className="h-8 w-72 max-w-full" />
        <Skeleton className="h-1 w-10" />
        <Skeleton className="w-96 max-w-full" />
      </div>
      {variant === 'detail' && (
        <div className="flex gap-3 border-b border-border pb-3">
          <Skeleton className="h-5 w-20" />
          <Skeleton className="h-5 w-24" />
          <Skeleton className="h-5 w-24" />
          <Skeleton className="hidden h-5 w-20 sm:block" />
        </div>
      )}
      {variant === 'list' ? (
        <div className="space-y-2 rounded-lg border border-border bg-surface p-4">
          <Skeleton className="h-9 rounded-md" />
          {Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} className="h-10" />
          ))}
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <Skeleton className="h-28 rounded-lg" />
            <Skeleton className="h-28 rounded-lg" />
            <Skeleton className="h-28 rounded-lg" />
          </div>
          <Skeleton className="h-64 rounded-lg" />
        </>
      )}
    </div>
  )
}
