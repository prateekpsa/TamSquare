import { DropdownMenu } from 'radix-ui'
import { ChevronDown } from 'lucide-react'
import { Suspense } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router'
import { useAuth } from '../auth/AuthProvider'
import { usePermissions } from '../auth/usePermissions'
import { Spinner } from '../components/ui/Spinner'

const link = ({ isActive }: { isActive: boolean }) =>
  `rounded px-3 py-1.5 text-sm ${isActive ? 'bg-slate-900 text-white' : 'text-slate-700 hover:bg-slate-100'}`

export function Layout() {
  const { user, signOut } = useAuth()
  const { isAdmin, has } = usePermissions()
  const navigate = useNavigate()

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <nav aria-label="Main" className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-2">
          <NavLink to="/" className="mr-4 font-semibold tracking-tight">
            TamSquare
          </NavLink>
          <NavLink to="/" end className={link}>
            Estimates
          </NavLink>
          {has('estimate.create') && (
            <NavLink to="/estimates/new" className={link}>
              New estimate
            </NavLink>
          )}
          <NavLink to="/sources" className={link}>
            Sources
          </NavLink>
          {isAdmin && (
            <NavLink to="/admin/audit" className={link}>
              Audit
            </NavLink>
          )}
          <div className="ml-auto">
            <DropdownMenu.Root>
              <DropdownMenu.Trigger className="flex items-center gap-1 rounded px-2 py-1.5 text-sm hover:bg-slate-100">
                {user?.display_name || user?.email}
                <ChevronDown className="size-4" aria-hidden />
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content
                  align="end"
                  sideOffset={4}
                  className="z-50 min-w-48 rounded-md border border-slate-200 bg-white p-1 text-sm shadow-md"
                >
                  <DropdownMenu.Label className="px-2 py-1.5 text-xs text-slate-500">
                    {user?.email} · {user?.roles.join(', ')}
                  </DropdownMenu.Label>
                  <DropdownMenu.Item
                    className="cursor-pointer rounded px-2 py-1.5 outline-none data-[highlighted]:bg-slate-100"
                    onSelect={async () => {
                      await signOut()
                      navigate('/login', { replace: true })
                    }}
                  >
                    Sign out
                  </DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          </div>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Suspense fallback={<Spinner />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}
