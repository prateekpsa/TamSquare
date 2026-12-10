import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Navigate, useNavigate, useSearchParams } from 'react-router'
import { z } from 'zod'
import { ApiError } from '../../../api/client'
import { useAuth } from '../../../auth/AuthProvider'
import { Button } from '../../../components/ui/Button'
import { Spinner } from '../../../components/ui/Spinner'

const schema = z.object({
  email: z.email('Enter a valid email address.'),
  password: z.string().min(1, 'Enter your password.'),
})
type Values = z.infer<typeof schema>

/** Only same-origin relative paths are accepted as `next` (no open redirect). */
function safeNext(next: string | null): string {
  return next && next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/login') ? next : '/'
}

export default function LoginPage() {
  const { user, loading, signIn } = useAuth()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const next = safeNext(params.get('next'))
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema) })

  if (loading) return <Spinner />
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
            : 'Sign-in failed. Try again later.',
      )
    }
  })

  const field = 'mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:outline-2 focus:outline-slate-900'
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
      <form
        onSubmit={onSubmit}
        noValidate
        className="w-full max-w-sm space-y-4 rounded-lg border border-slate-200 bg-white p-6 shadow-sm"
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Sign in to TamSquare</h1>
          <p className="mt-1 text-sm text-slate-600">Accounts are created by an administrator.</p>
        </div>
        {error && (
          <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            {error}
          </p>
        )}
        <label className="block text-sm font-medium">
          Email
          <input type="email" autoComplete="username" className={field} aria-invalid={!!errors.email} {...register('email')} />
          {errors.email && <span className="text-xs text-red-600">{errors.email.message}</span>}
        </label>
        <label className="block text-sm font-medium">
          Password
          <input
            type="password"
            autoComplete="current-password"
            className={field}
            aria-invalid={!!errors.password}
            {...register('password')}
          />
          {errors.password && <span className="text-xs text-red-600">{errors.password.message}</span>}
        </label>
        <Button type="submit" className="w-full" loading={isSubmitting}>
          Sign in
        </Button>
      </form>
    </main>
  )
}
