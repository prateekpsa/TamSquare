import { Skeleton } from '../../ui/Skeleton'

/** Same outer size as RangeChart (caption, plot, "show as table" line) so the page does not jump when the chart code arrives. */
export function RangeChartSkeleton() {
  return (
    <div role="status" className="rounded-lg border border-border bg-surface p-4 shadow-xs">
      <span className="sr-only">Loading chart…</span>
      <Skeleton className="mb-2 h-5 w-3/4 max-w-md" />
      <Skeleton className="h-64 sm:h-56" />
      <Skeleton className="mt-3 h-5 w-44" />
    </div>
  )
}
