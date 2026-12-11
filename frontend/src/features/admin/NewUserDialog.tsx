import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useForm, useWatch, type UseFormSetError, type UseFormSetFocus } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { ApiError } from '../../api/client'
import { createUser, type User } from '../../api/users'
import { Button, Callout, Dialog, Field, Input, Select } from '../../components/ui'
import { PASSWORD_MIN_LENGTH, ROLES } from './userRoles'

const schema = z.object({
  email: z.string().trim().min(1, 'Enter an email address.').pipe(z.email('Enter a valid email address.')),
  display_name: z.string().trim().min(1, 'Enter a name.').max(150, 'Use at most 150 characters.'),
  role: z.enum(['viewer', 'analyst', 'admin']),
  password: z.string().min(PASSWORD_MIN_LENGTH, `Use at least ${PASSWORD_MIN_LENGTH} characters.`),
})
type Values = z.infer<typeof schema>
const FIELDS = ['email', 'display_name', 'role', 'password'] as const

const firstMessage = (v: unknown): string => (Array.isArray(v) ? String(v[0] ?? '') : String(v))

/** Puts 400 details on the matching fields. Returns how many were placed. */
function mapServerErrors(details: unknown, setError: UseFormSetError<Values>): number {
  if (!details || typeof details !== 'object') return 0
  let mapped = 0
  for (const [k, v] of Object.entries(details as Record<string, unknown>)) {
    if (!(FIELDS as readonly string[]).includes(k)) continue
    setError(k as keyof Values, { message: firstMessage(v) }, { shouldFocus: mapped === 0 })
    mapped++
  }
  return mapped
}

/** Moves focus to the first field when the dialog opens (the form mounts with the dialog content). */
function FocusOnMount({ setFocus }: { setFocus: UseFormSetFocus<Values> }) {
  useEffect(() => setFocus('email'), [setFocus])
  return null
}

const FORM_ID = 'new-user-form'

function NewUserForm({
  onCreated,
  onClose,
  onPendingChange,
}: {
  onCreated(user: User): void
  onClose(): void
  /** Lets the dialog lock its close controls and show the pending state on the footer button. */
  onPendingChange(pending: boolean): void
}) {
  const lock = useRef(false)
  const [showPassword, setShowPassword] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const {
    register,
    control,
    handleSubmit,
    setError,
    setFocus,
    formState: { errors },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { email: '', display_name: '', role: 'viewer', password: '' },
  })
  const role = useWatch({ control, name: 'role' })

  const m = useMutation({
    mutationFn: createUser,
    onSuccess: (user) => {
      toast.success(`Created ${user.display_name}.`)
      onCreated(user)
      onClose()
    },
    onError: (e: Error) => {
      if (e instanceof ApiError && e.code === 'duplicate') {
        setError('email', { message: 'A user with this email already exists.' }, { shouldFocus: true })
        return
      }
      if (e instanceof ApiError && e.status === 400 && mapServerErrors(e.details, setError)) {
        setFormError(null)
        return
      }
      setFormError(e.message || 'Could not create the user. Try again.')
    },
    onSettled: () => {
      lock.current = false
    },
  })

  useEffect(() => {
    onPendingChange(m.isPending)
    return () => onPendingChange(false)
  }, [m.isPending, onPendingChange])

  // oxlint-disable-next-line react/refs -- lock is read in the submit handler, not during render
  const submit = handleSubmit((values) => {
    if (lock.current) return
    lock.current = true
    setFormError(null)
    m.mutate(values)
  })

  const roleInfo = ROLES.find((r) => r.value === role)

  return (
    <form id={FORM_ID} onSubmit={submit} noValidate aria-label="New user" className="space-y-4">
      <FocusOnMount setFocus={setFocus} />
      <fieldset disabled={m.isPending} className="min-w-0 space-y-4">
        <Field label="Email" id="nu-email" required error={errors.email?.message}>
          <Input type="email" inputMode="email" autoComplete="off" autoCapitalize="none" spellCheck={false} {...register('email')} />
        </Field>
        <Field label="Display name" id="nu-display_name" required error={errors.display_name?.message}>
          <Input autoComplete="off" {...register('display_name')} />
        </Field>
        <Field label="Role" id="nu-role" required error={errors.role?.message} hint={roleInfo?.description}>
          <Select {...register('role')}>
            {ROLES.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field
          label="Initial password"
          id="nu-password"
          required
          error={errors.password?.message}
          hint={`At least ${PASSWORD_MIN_LENGTH} characters. Share the password with them securely; there is no email invite.`}
          aside={
            <button
              type="button"
              onClick={() => setShowPassword((s) => !s)}
              className="-m-2 rounded-sm p-2 text-sm font-medium text-link hover:text-link-hover hover:underline"
            >
              {showPassword ? 'Hide password' : 'Show password'}
            </button>
          }
        >
          <Input
            type={showPassword ? 'text' : 'password'}
            autoComplete="new-password"
            autoCapitalize="none"
            spellCheck={false}
            {...register('password')}
          />
        </Field>
      </fieldset>
      {formError && (
        <Callout tone="danger" role="alert" title="Could not create the user">
          {formError}
        </Callout>
      )}
    </form>
  )
}

export function NewUserDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean
  onOpenChange(open: boolean): void
  onCreated(user: User): void
}) {
  const [pending, setPending] = useState(false)
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New user"
      busy={pending}
      footer={
        <>
          <Button variant="secondary" disabled={pending} onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" form={FORM_ID} loading={pending}>
            {pending ? 'Creating…' : 'Create user'}
          </Button>
        </>
      }
    >
      <NewUserForm onCreated={onCreated} onClose={() => onOpenChange(false)} onPendingChange={setPending} />
    </Dialog>
  )
}
