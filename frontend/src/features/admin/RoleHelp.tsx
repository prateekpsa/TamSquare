import { CircleHelp } from 'lucide-react'
import { IconButton, Popover, PopoverContent, PopoverTrigger, cn } from '../../components/ui'
import { ROLES } from './userRoles'

/**
 * One legend for the three roles, opened from a help button beside the Role heading or filter.
 * A popover and not a tooltip: it holds information people need to choose a role, so it must be
 * reachable by keyboard and touch and stay open while it is read.
 */
export function RoleHelp({ className }: { className?: string }) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <IconButton label="What can each role do?" icon={<CircleHelp />} size="sm" className={cn('size-6 pointer-coarse:size-8', className)} />
      </PopoverTrigger>
      <PopoverContent aria-label="What each role can do" className="w-80">
        <dl className="space-y-3">
          {ROLES.map((r) => (
            <div key={r.value}>
              <dt className="font-semibold text-fg-heading">{r.label}</dt>
              <dd className="text-fg-muted">{r.summary}</dd>
            </div>
          ))}
        </dl>
      </PopoverContent>
    </Popover>
  )
}
