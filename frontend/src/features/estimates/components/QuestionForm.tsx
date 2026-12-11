import { zodResolver } from '@hookform/resolvers/zod'
import { Globe, Lock, SendHorizontal, Users } from 'lucide-react'
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Button, Callout, cn, Field, Select, Textarea } from '../../../components/ui'
import { clearQuestionDraft, loadQuestionDraft, saveQuestionDraft } from '../questionDraft'
import { CONFIDENTIALITY_OPTIONS, QUESTION_MAX_LENGTH, questionSchema, type QuestionValues } from '../schemas'

/** The counter turns to a warning from this length. */
const WARN_AT = Math.floor(QUESTION_MAX_LENGTH * 0.9)

const EXAMPLE_QUESTIONS = [
  'What is the market for cloud accounting software for SMEs in Germany?',
  'TAM for veterinary practice-management software in India and the US, 2026',
  'Market size for drone crop-spraying services in India, 2026',
  'SAM for electric two-wheeler charging in Southeast Asia, 2027',
] as const

const CONFIDENTIALITY_ICONS: Record<QuestionValues['confidentiality'], ReactNode> = {
  internal: <Users aria-hidden />,
  public: <Globe aria-hidden />,
  confidential: <Lock aria-hidden />,
}

/** Touch screens: Enter is a newline on the virtual keyboard, so only Ctrl/Cmd+Enter and the button send. */
const isTouchPrimary = () => typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches

/**
 * Question composer. Enter sends, Shift+Enter adds a line, the box grows with its text, and an
 * unsent draft survives navigation when `draftKey` is given. Blocks a second submit until the first settles.
 */
export function QuestionForm({
  onSubmit,
  disabled = false,
  error,
  draftKey,
  autoFocus = false,
}: {
  onSubmit(values: QuestionValues): Promise<unknown>
  disabled?: boolean
  /** A server-side failure to show next to the Send button. */
  error?: string | null
  /** sessionStorage key for the unsent draft. Omit to keep nothing. */
  draftKey?: string
  autoFocus?: boolean
}) {
  const lock = useRef(false)
  const areaRef = useRef<HTMLTextAreaElement | null>(null)
  const examplesId = useId()
  const [touch] = useState(isTouchPrimary)
  const [restored] = useState(() => (draftKey ? loadQuestionDraft(draftKey) : null))
  const [showRestored, setShowRestored] = useState(!!restored)
  const {
    register,
    handleSubmit,
    control,
    setValue,
    reset,
    formState: { errors, isSubmitting, isSubmitted },
  } = useForm<QuestionValues>({
    resolver: zodResolver(questionSchema),
    defaultValues: { question: restored?.question ?? '', confidentiality: restored?.confidentiality ?? 'internal' },
  })
  const busy = disabled || isSubmitting
  const question = useWatch({ control, name: 'question' }) ?? ''
  const confidentiality = useWatch({ control, name: 'confidentiality' })
  const length = question.length
  const status = length > QUESTION_MAX_LENGTH ? 'over' : length >= WARN_AT ? 'near' : 'ok'
  const level = CONFIDENTIALITY_OPTIONS.find((o) => o.value === confidentiality) ?? CONFIDENTIALITY_OPTIONS[0]

  // oxlint-disable-next-line react/refs -- lock is read in the submit handler, not during render
  const submit = handleSubmit(async (values) => {
    if (lock.current) return
    lock.current = true
    try {
      await onSubmit(values)
    } finally {
      lock.current = false
    }
  })

  // Keep the unsent draft; an empty box removes it.
  useEffect(() => {
    if (draftKey) saveQuestionDraft({ question, confidentiality }, draftKey)
  }, [draftKey, question, confidentiality])

  // Grow with the text (CSSOM, not an inline style attribute, so the CSP is fine). The CSS caps the height.
  useLayoutEffect(() => {
    const el = areaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight + el.offsetHeight - el.clientHeight}px`
  }, [question])

  useEffect(() => {
    if (autoFocus && !touch) areaRef.current?.focus({ preventScroll: true })
  }, [autoFocus, touch])

  const fillExample = (text: string) => {
    setValue('question', text, { shouldDirty: true, shouldValidate: isSubmitted })
    setShowRestored(false)
    const el = areaRef.current
    el?.focus()
    el?.setSelectionRange(text.length, text.length)
  }

  const discardDraft = () => {
    if (draftKey) clearQuestionDraft(draftKey)
    reset({ question: '', confidentiality: 'internal' })
    setShowRestored(false)
    areaRef.current?.focus()
  }

  const { ref: registerRef, ...questionField } = register('question')
  const questionError =
    errors.question?.message ?? (status === 'over' ? `Shorten the question: at most ${QUESTION_MAX_LENGTH} characters.` : undefined)

  return (
    <form onSubmit={submit} noValidate className="space-y-5" aria-label="Ask a market-sizing question">
      <div className="space-y-2">
        <Field
          id="question"
          label="Question"
          aside={
            <span
              className={cn(
                'tabular-nums',
                status === 'near' && 'font-medium text-warning-fg',
                status === 'over' && 'font-medium text-danger-fg',
              )}
            >
              {length}/{QUESTION_MAX_LENGTH}
              <span className="sr-only" aria-live="polite">
                {status === 'near' && ' Approaching the character limit.'}
                {status === 'over' && ' Over the character limit.'}
              </span>
            </span>
          }
          hint={
            touch
              ? 'Tap Send when you are ready. Be specific about the product, the buyers, the region and the year.'
              : 'Enter to send, Shift+Enter for a new line. Be specific about the product, the buyers, the region and the year.'
          }
          error={questionError && <span role="alert">{questionError}</span>}
        >
          <Textarea
            rows={4}
            placeholder="e.g. TAM for veterinary practice-management software in India and the US, 2026"
            className="max-h-80 min-h-28 resize-none overflow-y-auto"
            readOnly={busy}
            onKeyDown={(e) => {
              if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return
              // Never send while an input method editor is confirming a candidate (keyCode 229 on Safari).
              if (touch && !(e.ctrlKey || e.metaKey)) return
              e.preventDefault()
              void submit()
            }}
            {...questionField}
            ref={(el) => {
              registerRef(el)
              areaRef.current = el
            }}
          />
        </Field>
        {showRestored && (
          <p role="status" className="text-xs text-fg-muted">
            Restored your unsent draft.{' '}
            <button
              type="button"
              onClick={discardDraft}
              className="rounded-sm text-link underline underline-offset-2 hover:text-link-hover"
            >
              Discard draft
            </button>
          </p>
        )}
      </div>

      <div className="space-y-2">
        <p id={examplesId} className="text-xs font-medium text-fg-muted">
          Try an example
        </p>
        <div role="group" aria-labelledby={examplesId} className="flex flex-wrap gap-2">
          {EXAMPLE_QUESTIONS.map((ex) => (
            <Button
              key={ex}
              variant="ghost"
              size="sm"
              disabled={busy}
              onClick={() => fillExample(ex)}
              className="h-auto max-w-full shrink border border-border bg-surface-muted py-1.5 text-left whitespace-normal"
            >
              {ex}
            </Button>
          ))}
        </div>
      </div>

      <div className="space-y-3 border-t border-border pt-4">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <Field
            id="confidentiality"
            label="Confidentiality"
            hint="Confidential estimates run on the local model and take longer."
            className="min-w-0 flex-1 sm:max-w-sm"
          >
            <Select disabled={busy} {...register('confidentiality')}>
              {CONFIDENTIALITY_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </Select>
          </Field>
          <Button type="submit" loading={busy} aria-label="Send question" className="w-full sm:w-auto">
            {!busy && <SendHorizontal aria-hidden />}
            {busy ? 'Sending…' : 'Send'}
          </Button>
        </div>
        <p aria-live="polite" className="flex items-start gap-2 text-sm text-fg-muted [&_svg]:mt-0.5 [&_svg]:size-4 [&_svg]:shrink-0">
          {CONFIDENTIALITY_ICONS[level.value]}
          <span>{level.description}</span>
        </p>
        {error && (
          <Callout tone="danger" role="alert" title="Could not create the estimate">
            {error}
          </Callout>
        )}
      </div>
    </form>
  )
}
