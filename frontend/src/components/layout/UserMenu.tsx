import { ChevronDown, LogOut } from 'lucide-react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../../auth/AuthProvider'
import { roleLabel } from '../../auth/roles'
import { Badge } from '../ui/Badge'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '../ui/DropdownMenu'

const initials = (name: string) =>
  name
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join('')

export function UserMenu() {
  const { user, signOut } = useAuth()
  const navigate = useNavigate()
  if (!user) return null
  const name = user.display_name || user.email
  // With no display name the email is the name; do not print it twice.
  const showEmail = !!user.display_name && user.display_name !== user.email
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className="group flex h-10 items-center gap-2 rounded-md px-2 text-sm text-fg transition-colors duration-(--motion-fast) hover:bg-surface-muted data-[state=open]:bg-surface-muted pointer-coarse:h-11"
      >
        <span aria-hidden className="inline-flex size-8 items-center justify-center rounded-full bg-surface-brand font-heading text-xs font-semibold text-primary">
          {initials(name)}
        </span>
        <span className="hidden max-w-48 truncate sm:inline">{name}</span>
        <span className="sr-only sm:hidden">{name}</span>
        <ChevronDown aria-hidden className="size-4 text-fg-muted transition-transform duration-(--motion-fast) group-data-[state=open]:rotate-180" />
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-72">
        <DropdownMenuLabel className="flex items-start gap-3 px-3 py-3">
          <span aria-hidden className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-surface-brand font-heading text-sm font-semibold text-primary">
            {initials(name)}
          </span>
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="truncate text-sm font-semibold text-fg" title={name}>
              {name}
            </span>
            {showEmail && (
              <span className="truncate text-xs text-fg-muted" title={user.email}>
                {user.email}
              </span>
            )}
            {user.roles.length > 0 && (
              <span className="mt-2 flex flex-wrap gap-1">
                {user.roles.map((r) => (
                  <Badge key={r} tone="info">
                    {roleLabel(r)}
                  </Badge>
                ))}
              </span>
            )}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          onSelect={async () => {
            try {
              await signOut()
              navigate('/login', { replace: true })
            } catch {
              toast.error('Could not sign out. Check your connection and try again.')
            }
          }}
        >
          <LogOut /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
