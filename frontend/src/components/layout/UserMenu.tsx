import { ChevronDown, LogOut } from 'lucide-react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../../auth/AuthProvider'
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
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="flex h-10 items-center gap-2 rounded-md px-2 text-sm text-fg transition-colors duration-(--motion-fast) hover:bg-surface-muted data-[state=open]:bg-surface-muted pointer-coarse:h-11">
        <span aria-hidden className="inline-flex size-8 items-center justify-center rounded-full bg-surface-brand font-heading text-xs font-semibold text-primary">
          {initials(name)}
        </span>
        <span className="hidden max-w-48 truncate sm:inline">{name}</span>
        <span className="sr-only sm:hidden">{name}</span>
        <ChevronDown aria-hidden className="size-4 text-fg-muted" />
      </DropdownMenuTrigger>
      <DropdownMenuContent className="max-w-72">
        <DropdownMenuLabel>
          <span className="block text-sm font-semibold text-fg">{name}</span>
          <span className="block truncate">{user.email}</span>
          <span className="block capitalize">{user.roles.join(', ')}</span>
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
