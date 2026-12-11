import { keepPreviousData, useInfiniteQuery, useMutation, useMutationState, useQueryClient } from '@tanstack/react-query'
import { Search, SearchX, UserPlus, Users } from 'lucide-react'
import { useId, useRef, useState } from 'react'
import { toast } from 'sonner'
import { ApiError, errorMessage } from '../../../api/client'
import { listUsers, updateUser, type User, type UserChanges, type UserRole } from '../../../api/users'
import { useAuth } from '../../../auth/AuthProvider'
import { usePermissions } from '../../../auth/usePermissions'
import { PageHeader } from '../../../components/layout/PageHeader'
import {
  Badge,
  Button,
  Callout,
  cn,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  Field,
  FilterBar,
  Input,
  Select,
  Skeleton,
  Spinner,
  Switch,
  Table,
  TBody,
  Td,
  Th,
  THead,
  Tr,
  useLatestWhileOpen,
} from '../../../components/ui'
import { formatDate } from '../../../lib/format'
import { timeAgo, useDebouncedInput, useIsWide } from '../lib'
import { NewUserDialog } from '../NewUserDialog'
import { RoleHelp } from '../RoleHelp'
import { ROLES, roleLabel } from '../userRoles'

const UPDATE_KEY = ['users', 'update'] as const

type Change = { user: User; changes: UserChanges }
type RolePick = { user: User; role: UserRole }

/** "a Viewer", "an Admin". */
const withArticle = (label: string) => `${/^[aeiou]/i.test(label) ? 'an' : 'a'} ${label}`

function StatusBadge({ user }: { user: User }) {
  return user.is_active ? <Badge tone="success">Active</Badge> : <Badge tone="neutral">Deactivated</Badge>
}

function LastSignIn({ iso, className }: { iso: string | null; className?: string }) {
  if (!iso) return <span className={cn('text-fg-muted', className)}>Never</span>
  return (
    <time dateTime={iso} className={cn('block whitespace-nowrap', className)}>
      {timeAgo(iso)}
      <span className="block text-xs text-fg-subtle">{formatDate(iso)}</span>
    </time>
  )
}

/** Name, email and status in one cell, so the table needs no separate Status column. */
function NameCell({ user }: { user: User }) {
  return (
    <div className="min-w-0 space-y-1">
      <p className="font-medium wrap-break-word">{user.display_name}</p>
      <p className="text-xs break-all text-fg-muted">{user.email}</p>
      <StatusBadge user={user} />
    </div>
  )
}

/**
 * The role control. Picking an option does not save: it asks for confirmation first, so a stray
 * arrow key on a closed select cannot change anyone's access. Your own role is plain text.
 */
function RoleCell({
  user,
  self,
  busy,
  className,
  onChange,
}: {
  user: User
  self: boolean
  busy: boolean
  className?: string
  onChange(role: UserRole): void
}) {
  const noteId = useId()
  if (self)
    return (
      <div className="max-w-56">
        <p className="font-medium" aria-describedby={noteId}>
          {roleLabel(user.role)} <span className="font-normal text-fg-muted">(your account)</span>
        </p>
        <p id={noteId} className="mt-0.5 text-xs text-fg-muted">
          Another admin can change your role or deactivate you.
        </p>
      </div>
    )
  return (
    <div className="flex items-center gap-2">
      <Select
        aria-label={`Role for ${user.display_name}`}
        value={user.role}
        aria-busy={busy || undefined}
        onChange={(e) => !busy && e.target.value !== user.role && onChange(e.target.value as UserRole)}
        className={cn('w-40', className)}
      >
        {ROLES.map((r) => (
          <option key={r.value} value={r.value}>
            {r.label}
          </option>
        ))}
      </Select>
      {/* Fixed-width slot: the spinner appears without moving the select or changing the row height. */}
      <span className="inline-flex size-5 shrink-0 items-center justify-center">{busy && <Spinner label={`Saving ${user.display_name}…`} />}</span>
    </div>
  )
}

function ActionCell({ user, self, busy, onDeactivate, onReactivate }: { user: User; self: boolean; busy: boolean; onDeactivate(): void; onReactivate(): void }) {
  if (self) return null // the role cell explains why there is nothing to press
  return user.is_active ? (
    <Button variant="secondary" size="sm" loading={busy} data-user-action={user.id} onClick={onDeactivate} aria-label={`Deactivate ${user.display_name}`}>
      Deactivate
    </Button>
  ) : (
    <Button variant="secondary" size="sm" loading={busy} data-user-action={user.id} onClick={onReactivate} aria-label={`Reactivate ${user.display_name}`}>
      Reactivate
    </Button>
  )
}

function UsersSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div role="status" className="overflow-hidden rounded-md border border-border bg-surface">
      <span className="sr-only">Loading users…</span>
      <div className="h-10 bg-table-header" />
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-6 border-b border-border px-3 py-3 last:border-b-0">
          <Skeleton className="h-14 w-44" />
          <Skeleton className="hidden h-10 w-40 sm:block" />
          <Skeleton className="hidden h-8 w-24 lg:block" />
          <Skeleton className="ml-auto h-8 w-24" />
        </div>
      ))}
    </div>
  )
}

export default function UsersPage() {
  const { isAdmin } = usePermissions()
  const { user: me } = useAuth()
  const wide = useIsWide('lg')
  const qc = useQueryClient()

  const search = useDebouncedInput()
  const q = search.value
  const [role, setRole] = useState<UserRole | ''>('')
  const [showDeactivated, setShowDeactivated] = useState(false)
  const [creating, setCreating] = useState(false)
  const [deactivating, setDeactivating] = useState<User | null>(null)
  const [rolePick, setRolePick] = useState<RolePick | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  // Dialog text comes from state that is cleared as the dialog starts to close; keep it for the fade-out.
  const shownDeactivating = useLatestWhileOpen(deactivating)
  const shownRolePick = useLatestWhileOpen(rolePick)

  const statusRef = useRef<HTMLParagraphElement>(null)
  const newUserRef = useRef<HTMLButtonElement>(null)
  /** Row actions to try, in order, when the deactivate dialog closes (the row is about to leave the list). */
  const focusAfterClose = useRef<string[] | null>(null)

  const filters = { q, role, active: showDeactivated ? undefined : true }
  const filtered = !!(q || role || showDeactivated)
  const query = useInfiniteQuery({
    queryKey: ['users', filters],
    queryFn: ({ pageParam, signal }) => listUsers(filters, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    placeholderData: keepPreviousData,
    enabled: isAdmin,
    retry: (n, e) => !(e instanceof ApiError && (e.status === 403 || e.status === 400)) && n < 2,
  })

  // Not optimistic: the row shows a pending state, then the list is refetched. A refusal is shown and the old value stays.
  const m = useMutation({
    mutationKey: UPDATE_KEY,
    mutationFn: ({ user, changes }: Change) => updateUser(user.id, changes),
    onMutate: () => setActionError(null),
    onSuccess: (_d, { user, changes }) => {
      if (changes.role) toast.success(`${user.display_name} is now ${roleLabel(changes.role)}.`)
      else if (changes.is_active === false) toast.success(`${user.display_name} was deactivated and signed out.`)
      else if (changes.is_active) toast.success(`${user.display_name} was reactivated.`)
    },
    onError: (e: unknown, { user }) => {
      focusAfterClose.current = null
      setActionError(`Could not update ${user.display_name}. ${errorMessage(e)}`)
    },
    onSettled: (_d, _e, { user }) => {
      setDeactivating((cur) => (cur?.id === user.id ? null : cur))
      setRolePick((cur) => (cur?.user.id === user.id ? null : cur))
      void qc.invalidateQueries({ queryKey: ['users'] })
    },
  })
  // Every save in flight, not just the latest: two rows can be saving at once.
  const pending = new Set(
    useMutationState({
      filters: { mutationKey: UPDATE_KEY, status: 'pending' },
      select: (mu) => (mu.state.variables as Change).user.id,
    }),
  )

  const items = query.data?.pages.flatMap((p) => p.results) ?? []
  const stale = query.isPlaceholderData
  const showSkeleton = query.isPending || (stale && items.length === 0)
  const clearFilters = () => {
    search.reset()
    setRole('')
    setShowDeactivated(false)
  }

  if (!isAdmin || (query.error instanceof ApiError && query.error.status === 403))
    return (
      <div>
        <PageHeader title="Users" />
        <Callout tone="warning" role="alert">Only administrators can manage users.</Callout>
      </div>
    )

  const change = (user: User, changes: UserChanges) => m.mutate({ user, changes })
  const deactivate = (user: User) => {
    if (!showDeactivated) {
      // The row leaves the list once this is saved: send focus to the next row's action instead.
      const at = items.findIndex((u) => u.id === user.id)
      const order = [...items.slice(at + 1), ...items.slice(0, at).reverse()]
      focusAfterClose.current = order.filter((u) => u.id !== me?.id).map((u) => u.id)
    }
    change(user, { is_active: false })
  }
  const placeFocusAfterDeactivate = (e: Event) => {
    const plan = focusAfterClose.current
    if (!plan) return
    focusAfterClose.current = null
    e.preventDefault()
    const actions = [...document.querySelectorAll<HTMLElement>('[data-user-action]')]
    const target = plan.map((id) => actions.find((el) => el.dataset.userAction === id)).find(Boolean)
    ;(target ?? statusRef.current)?.focus()
  }
  // Keep the "New user" button as the focus return point: the empty state's own button disappears once a user exists.
  const openFromEmptyState = () => {
    newUserRef.current?.focus()
    setCreating(true)
  }

  const rowProps = (u: User) => ({ user: u, self: u.id === me?.id, busy: pending.has(u.id) })
  const pickRole = (u: User) => (r: UserRole) => r !== u.role && setRolePick({ user: u, role: r })
  const roleInfo = shownRolePick && ROLES.find((r) => r.value === shownRolePick.role)

  return (
    <div className="space-y-4">
      <PageHeader
        title="Users"
        description="Who can sign in, and what they can do."
        className="mb-2"
        actions={
          <Button ref={newUserRef} onClick={() => setCreating(true)}>
            <UserPlus aria-hidden />
            New user
          </Button>
        }
      />

      <FilterBar label="Filter users" filtered={filtered} onClear={clearFilters}>
        <Field label="Search" className="min-w-48 grow basis-full sm:basis-0 sm:max-w-72">
          <div className="relative">
            <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-fg-subtle" />
            <Input
              type="search"
              placeholder="Name or email"
              value={search.input}
              onChange={(e) => search.setInput(e.target.value)}
              className="pl-9"
              autoComplete="off"
            />
          </div>
        </Field>
        <Field label="Role" aside={wide ? undefined : <RoleHelp />} className="min-w-40 grow basis-0 sm:w-44 sm:grow-0 sm:basis-auto">
          <Select value={role} onChange={(e) => setRole(e.target.value as UserRole | '')}>
            <option value="">All roles</option>
            {ROLES.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex h-10 items-center pointer-coarse:h-11">
          <Switch checked={showDeactivated} onCheckedChange={setShowDeactivated} label="Show deactivated" />
        </div>
      </FilterBar>

      <p ref={statusRef} tabIndex={-1} aria-live="polite" className="min-h-5 rounded-sm text-sm text-fg-muted">
        {!showSkeleton && !query.isError && items.length > 0 && (query.hasNextPage ? `${items.length} loaded` : `Showing ${items.length} ${items.length === 1 ? 'user' : 'users'}`)}
        {!showSkeleton && !query.isError && items.length === 0 && 'No users found'}
      </p>

      {actionError && (
        <Callout
          tone="danger"
          role="alert"
          title="Change not saved"
          action={
            <Button variant="secondary" size="sm" onClick={() => setActionError(null)}>
              Dismiss
            </Button>
          }
        >
          {actionError}
        </Callout>
      )}

      {showSkeleton && !query.isError ? (
        <UsersSkeleton />
      ) : query.isError && items.length === 0 ? (
        <ErrorState title="Could not load users" error={query.error} onRetry={() => void query.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={filtered ? <SearchX /> : <Users />}
          title={filtered ? 'No users match these filters' : 'No users yet'}
          description={filtered ? 'Try a different search, or clear the filters.' : 'Create the first account to get started.'}
          action={
            filtered ? undefined : (
              <Button onClick={openFromEmptyState}>
                <UserPlus aria-hidden />
                New user
              </Button>
            )
          }
        />
      ) : (
        <div aria-busy={stale || undefined} className={cn('transition-opacity duration-(--motion-fast)', stale && 'opacity-60')}>
          {wide ? (
            <Table caption="Users" captionHidden>
              <THead>
                <tr>
                  <Th>Name</Th>
                  <Th>
                    <span className="inline-flex items-center gap-1">
                      Role
                      <RoleHelp className="-my-1 text-table-header-fg hover:bg-surface-inverse hover:text-fg-inverse focus-visible:outline-fg-inverse" />
                    </span>
                  </Th>
                  <Th>Last sign-in</Th>
                  <Th>Actions</Th>
                </tr>
              </THead>
              <TBody>
                {items.map((u) => {
                  const p = rowProps(u)
                  return (
                    <Tr key={u.id} className={cn(!u.is_active && 'bg-surface-muted')}>
                      <Td className="min-w-48"><NameCell user={u} /></Td>
                      <Td><RoleCell {...p} onChange={pickRole(u)} /></Td>
                      <Td><LastSignIn iso={u.last_login} /></Td>
                      <Td>
                        <ActionCell {...p} onDeactivate={() => setDeactivating(u)} onReactivate={() => change(u, { is_active: true })} />
                      </Td>
                    </Tr>
                  )
                })}
              </TBody>
            </Table>
          ) : (
            <ul aria-label="Users" className="space-y-3">
              {items.map((u) => {
                const p = rowProps(u)
                return (
                  <li key={u.id} className={cn('space-y-3 rounded-lg border border-border bg-surface p-4 shadow-xs', !u.is_active && 'bg-surface-muted')}>
                    <NameCell user={u} />
                    <RoleCell {...p} className="w-full max-w-64" onChange={pickRole(u)} />
                    <div className="flex items-baseline justify-between gap-3 text-sm">
                      <span className="text-fg-muted">Last sign-in</span>
                      <LastSignIn iso={u.last_login} className="text-right" />
                    </div>
                    {!p.self && <ActionCell {...p} onDeactivate={() => setDeactivating(u)} onReactivate={() => change(u, { is_active: true })} />}
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}

      {query.isError && items.length > 0 && (
        <Callout
          tone="danger"
          role="alert"
          title={query.isFetchNextPageError ? 'Could not load more users' : 'Could not refresh the list'}
          action={
            <Button variant="secondary" size="sm" onClick={() => (query.isFetchNextPageError ? query.fetchNextPage() : query.refetch())}>
              Try again
            </Button>
          }
        >
          {errorMessage(query.error)}
        </Callout>
      )}

      {query.hasNextPage && !query.isFetchNextPageError && (
        <div className="flex justify-center">
          <Button variant="secondary" loading={query.isFetchingNextPage} onClick={() => query.fetchNextPage()}>
            Load more
          </Button>
        </div>
      )}

      <ConfirmDialog
        open={!!deactivating}
        onOpenChange={(o) => !o && setDeactivating(null)}
        title={`Deactivate ${shownDeactivating?.display_name ?? 'this user'}?`}
        description="Deactivating signs them out everywhere straight away and stops them signing in. Their estimates are kept. You can reactivate the account later."
        confirmLabel="Deactivate"
        tone="danger"
        loading={!!shownDeactivating && pending.has(shownDeactivating.id)}
        onConfirm={() => deactivating && deactivate(deactivating)}
        onCloseAutoFocus={placeFocusAfterDeactivate}
      />
      <ConfirmDialog
        open={!!rolePick}
        onOpenChange={(o) => !o && setRolePick(null)}
        title={shownRolePick && roleInfo ? `Make ${shownRolePick.user.display_name} ${withArticle(roleInfo.label)}?` : 'Change role?'}
        description={roleInfo?.description}
        confirmLabel="Change role"
        loading={!!shownRolePick && pending.has(shownRolePick.user.id)}
        onConfirm={() => rolePick && change(rolePick.user, { role: rolePick.role })}
      />
      <NewUserDialog
        open={creating}
        onOpenChange={setCreating}
        onCreated={() => void qc.invalidateQueries({ queryKey: ['users'] })}
      />
    </div>
  )
}
