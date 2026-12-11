import { zodResolver } from '@hookform/resolvers/zod'
import { BadgeCheck, FileSearch, SlidersHorizontal } from 'lucide-react'
import { useEffect, useState, type KeyboardEvent } from 'react'
import { useForm } from 'react-hook-form'
import { Navigate, useNavigate, useSearchParams } from 'react-router'
import { z } from 'zod'
import { ApiError } from '../../../api/client'
import { useAuth } from '../../../auth/AuthProvider'
import { AccentRule } from '../../../components/brand/AccentRule'
import { Logo } from '../../../components/brand/Logo'
import { Button, Callout, Field, Input, Spinner } from '../../../components/ui'
import { brand } from '../../../theme/brand'

const schema = z.object({
  email: z.email('Enter a valid email address.'),
  password: z.string().min(1, 'Enter your password.'),
})
type Values = z.infer<typeof schema>

/** Only same-origin relative paths are accepted as `next` (no open redirect). */
function safeNext(next: string | null): string {
  return next && next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/login') ? next : '/'
}

const HIGHLIGHTS = [
  { icon: FileSearch, text: 'Every figure traces back to a cited source' },
  { icon: SlidersHorizontal, text: 'Low, base and high ranges, never a single guess' },
  { icon: BadgeCheck, text: 'Each result graded for confidence' },
]

export default function LoginPage() {
  const { user, loading, signIn } = useAuth()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const [showPassword, setShowPassword] = useState(false)
  const [capsLock, setCapsLock] = useState(false)
  const next = safeNext(params.get('next'))
  // `reason=expired` is added by whatever sends a signed-in user back here after a 401.
  const notice =
    params.get('reason') === 'expired'
      ? 'Your session expired. Sign in again to pick up where you left off.'
      : next !== '/'
        ? 'Sign in to continue to the page you asked for.'
        : null
  const {
    register,
    handleSubmit,
    setFocus,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema) })

  // Start in the email field, except on touch devices where it would pop the keyboard over the page.
  const ready = !loading && !user
  useEffect(() => {
    if (ready && window.matchMedia?.('(pointer: fine)').matches) setFocus('email')
  }, [ready, setFocus])

  if (loading)
    return (
      <main className="flex min-h-dvh items-center justify-center bg-surface-muted">
        <Spinner label="Checking your session…" />
      </main>
    )
  if (user) return <Navigate to={next} replace />

  const onSubmit = handleSubmit(async ({ email, password }) => {
    setError(null)
    try {
      await signIn(email, password)
      navigate(next, { replace: true })
    } catch (e) {
      // One generic message: never reveal which accounts exist.
      setError(
        e instanceof ApiError && e.status === 429
          ? 'Too many attempts. Wait a minute and try again.'
          : e instanceof ApiError && (e.status === 401 || e.status === 400)
            ? 'Email or password is incorrect.'
            : e instanceof TypeError
              ? 'Could not reach TamSquare. Check your connection and try again.'
              : 'Sign-in failed. Try again later.',
      )
      setFocus('password', { shouldSelect: true })
    }
  })

  const trackCapsLock = (e: KeyboardEvent<HTMLInputElement>) => setCapsLock(e.getModifierState('CapsLock'))
  const password = register('password', { onBlur: () => setCapsLock(false) })

  return (
    <main className="grid min-h-dvh bg-surface lg:grid-cols-2">
      <section aria-label={brand.companyName} className="hidden flex-col justify-between bg-surface-inverse p-12 text-fg-inverse lg:flex">
        {/* The logomark sits on a white tile: the brand guide keeps the logo full colour on a light ground. */}
        <span className="inline-flex size-16 items-center justify-center rounded-xl bg-surface">
          <Logo variant="markSmall" size="md" />
        </span>
        <div className="space-y-6">
          <div className="space-y-4">
            <p className="max-w-md font-heading text-4xl leading-tight font-light">{brand.tagline}</p>
            <AccentRule />
            <p className="max-w-md text-sm">
              {brand.productName} sizes markets from official statistics and cited evidence, with every figure traceable to its source.
            </p>
          </div>
          <ul className="max-w-md space-y-3 text-sm">
            {HIGHLIGHTS.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-3">
                <Icon aria-hidden className="size-5 shrink-0" />
                {text}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs">{brand.companyName}</p>
      </section>

      <div className="flex min-h-dvh flex-col lg:min-h-0">
        {/* Below lg the brand panel is hidden; keep a slim band so the page still reads as Preferred Square. */}
        <p className="bg-surface-inverse px-6 py-4 font-heading text-lg leading-snug font-light text-fg-inverse lg:hidden">
          {brand.tagline}
        </p>
        <div className="flex flex-1 items-center justify-center p-6">
          <form onSubmit={onSubmit} noValidate className="w-full max-w-sm space-y-5">
            <Logo variant="horizontal" size="md" className="-ml-1" />
            <div className="space-y-1">
              <h1 className="text-2xl">Sign in to TamSquare</h1>
              <p className="text-sm text-fg-muted">Accounts are created by an administrator.</p>
            </div>
            {notice && !error && (
              <Callout tone="info" role="status">
                {notice}
              </Callout>
            )}
            {error && (
              <Callout tone="danger" role="alert">
                {error}
              </Callout>
            )}
            <Field label="Email" error={errors.email?.message}>
              <Input type="email" autoComplete="username" inputMode="email" autoCapitalize="none" spellCheck={false} {...register('email')} />
            </Field>
            {/* The visible hint is not a live region; this one tells screen-reader users when Caps Lock turns on. */}
            <span role="status" className="sr-only">
              {capsLock ? 'Caps Lock is on.' : ''}
            </span>
            <Field
              label="Password"
              error={errors.password?.message}
              hint={capsLock ? 'Caps Lock is on.' : undefined}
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
                autoComplete="current-password"
                autoCapitalize="none"
                spellCheck={false}
                onKeyDown={trackCapsLock}
                onKeyUp={trackCapsLock}
                {...password}
              />
            </Field>
            <Button type="submit" className="w-full" loading={isSubmitting}>
              {isSubmitting ? 'Signing in…' : 'Sign in'}
            </Button>
            {/* Reserved: "Sign in with Microsoft" (Entra SSO) goes here, below a divider, when SSO ships. */}
          </form>
        </div>
        <p className="px-6 pb-6 text-center text-xs text-fg-subtle">{brand.companyName}</p>
      </div>
    </main>
  )
}
