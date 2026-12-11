import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, BookOpen, Calculator, LayoutDashboard, SlidersHorizontal, XCircle } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { ApiError, errorMessage } from '../../../api/client'
import { retryEstimate } from '../../../api/estimates'
import { cancelEstimate, getMethodTree } from '../../../api/results'
import type { Estimate, Tier } from '../../../api/types'
import { useAuth } from '../../../auth/AuthProvider'
import { usePermissions } from '../../../auth/usePermissions'
import { KeyValueList, StatusBadge } from '../../../components/data'
import { RangeChartSkeleton } from '../../../components/data/charts/RangeChartSkeleton'
import { PageHeader, PageSkeleton } from '../../../components/layout'
import {
  Button,
  ConfirmDialog,
  ErrorState,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from '../../../components/ui'
import { formatDate } from '../../../lib/format'
import ExportMenu from '../../exports/components/ExportMenu'
import FactDrawer from '../../facts/components/FactDrawer'
import ConfidentialityBadge from '../components/ConfidentialityBadge'
import StaleReportNotice from '../components/StaleReportNotice'
import ActivityLog from '../components/ActivityLog'
import AssumptionEditor from '../components/AssumptionEditor'
import { CodeConfirmation } from '../components/CodeConfirmation'
import FailedCallout, { RETRY_BUTTON_ID } from '../components/FailedCallout'
import { collectFactInputs } from '../components/factInputs'
import KeyAssumptions from '../components/KeyAssumptions'
import MethodTree from '../components/MethodTree'
import Narrative from '../components/Narrative'
import { ProgressTimeline, StepTimeline } from '../components/ProgressTimeline'
import PublishedComparison from '../components/PublishedComparison'
import ResultCards from '../components/ResultCards'
import SamSomSettings from '../components/SamSomSettings'
import SourceLedger from '../components/SourceLedger'
import { useEstimate } from '../hooks/useEstimate'
import { useFocusWhenReady } from '../hooks/useFocusWhenReady'
import { DISCARD_DESCRIPTION, DISCARD_TITLE, useDirtyRegistry } from '../hooks/useDirtyRegistry'
import { LeaveGuard } from '../hooks/useUnsavedChanges'
import { estimateKeys } from '../queryKeys'

// The chart library is large and only the Overview tab needs it: load it on demand.
const RangeChart = lazy(() => import('../../../components/data/charts/RangeChart'))

const OUTCOME_ID = 'estimate-outcome'
const CANCELLABLE = new Set(['queued', 'parsing', 'awaiting_confirmation', 'running'])
const LIVE = new Set(['queued', 'parsing', 'running'])

const TABS = ['overview', 'calculation', 'assumptions', 'sources', 'activity'] as const
type Tab = (typeof TABS)[number]
const isTab = (v: string | null): v is Tab => !!v && (TABS as readonly string[]).includes(v)

const newKey = () =>
  globalThis.crypto?.randomUUID?.() ??
  'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })

function retryErrorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.code === 'retry_limit_reached') return 'This estimate has been retried the maximum number of times. Start a new estimate instead.'
    if (e.status === 409) return 'This estimate can no longer be retried. Reload the page to see where it stands.'
    if (e.status === 429) return 'Too many requests right now. Wait a moment and try again.'
    if (e.status === 403 || e.status === 404) return 'You cannot retry this estimate.'
    return e.message
  }
  if (e instanceof TypeError) return 'Could not reach the server. Check your connection and try again.'
  return e instanceof Error && e.message ? e.message : 'Could not retry the estimate.'
}

/**
 * The question as the page title, at most three lines. `onOverflow` tells the page whether the
 * text is cut, so it can offer "Show full question".
 */
function QuestionTitle({ text, expanded, onOverflow }: { text: string; expanded: boolean; onOverflow: (overflowing: boolean) => void }) {
  const ref = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el || expanded) return
    const measure = () => onOverflow(el.scrollHeight > el.clientHeight + 1)
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [text, expanded, onOverflow])
  return (
    <span ref={ref} className={expanded ? undefined : 'line-clamp-3'}>
      {text}
    </span>
  )
}

const BUYER: Record<string, string> = { b2b: 'Businesses (B2B)', b2c: 'Consumers (B2C)', b2g: 'Government (B2G)' }
const BASIS: Record<string, string> = { annual_revenue: 'Annual revenue', annual_units: 'Annual units' }
const humanise = (v: string) => v.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

/** The market definition the agent worked from: a readable summary, with the raw JSON one click away. */
function SpecDetails({ spec }: { spec: Estimate['spec'] }) {
  if (!spec) return null
  const segments = spec.sam_segments ?? []
  return (
    <details className="rounded-md border border-border bg-surface p-3 text-sm">
      <summary className="cursor-pointer font-medium text-fg">Market specification</summary>
      <KeyValueList
        className="mt-2"
        items={[
          { label: 'Product', value: spec.product },
          { label: 'Buyers', value: [BUYER[spec.buyer_type] ?? spec.buyer_type, spec.buyer_description].filter(Boolean).join(': ') },
          { label: 'Geographies', value: spec.geographies?.join(', ') },
          { label: 'Target year', value: spec.target_year },
          { label: 'Currency and basis', value: `${spec.currency}, ${BASIS[spec.value_basis] ?? spec.value_basis}` },
          {
            label: 'SAM segments',
            value: segments.length ? segments.map((g) => `${humanise(g.dimension)}: ${g.values.join(', ')}`).join('; ') : 'None',
          },
          { label: 'SOM horizon', value: spec.som?.horizon_years ? `${spec.som.horizon_years} years` : undefined },
        ]}
      />
      <details className="mt-2">
        <summary className="cursor-pointer text-xs text-fg-muted">Show raw JSON</summary>
        <pre className="mt-2 overflow-x-auto rounded-sm bg-surface-muted p-2 font-mono text-xs text-fg">{JSON.stringify(spec, null, 2)}</pre>
      </details>
    </details>
  )
}

/** Completed estimate: tabs kept in `?tab=` so other clients can deep-link to a tab. */
function CompletedBody({ e, canEdit, gaveUp, onOpenFact }: { e: Estimate; canEdit: boolean; gaveUp: boolean; onOpenFact: (id: string) => void }) {
  const [params, setParams] = useSearchParams()
  const raw = params.get('tab')
  const tab: Tab = isTab(raw) ? raw : 'overview'
  const setTab = useCallback(
    (v: string) =>
      setParams(
        (p) => {
          const next = new URLSearchParams(p)
          next.set('tab', v)
          return next
        },
        { replace: true },
      ),
    [setParams],
  )

  // Unsaved edits in the assumption or SAM/SOM forms: leaving the tab or the page asks first.
  const { dirty, report } = useDirtyRegistry()
  const reportAssumptions = useCallback((d: boolean) => report('assumptions', d), [report])
  const reportSamSom = useCallback((d: boolean) => report('samsom', d), [report])
  const [pendingTab, setPendingTab] = useState<string | null>(null)
  // Tabs activate on focus, so focus must not return to the tab that was refused: it would ask again.
  const focusTabAfterDialog = useRef<string>(tab)

  // Switching tabs from far down a long tab would leave the new panel scrolled out of view.
  // Focus stays on the tab so arrow-key navigation keeps working.
  const tabsTop = useRef<HTMLDivElement>(null)
  const switchTab = (v: string) => {
    setTab(v)
    const top = tabsTop.current
    if (!top) return
    // Scrolled past the top of the tabs when the marker sits behind the top bar (its scroll margin is the bar's height).
    const barHeight = Number.parseFloat(getComputedStyle(top).scrollMarginTop) || 0
    if (top.getBoundingClientRect().top < barHeight) top.scrollIntoView?.({ block: 'start' })
  }
  const onTabChange = (v: string) => {
    if (v === tab) return
    if (dirty) {
      focusTabAfterDialog.current = tab
      setPendingTab(v)
    } else switchTab(v)
  }

  // Focus waits until the target tab has rendered (and loaded its data).
  const [pendingFocus, setPendingFocus] = useState<string | null>(null)
  const clearPendingFocus = useCallback(() => setPendingFocus(null), [])
  useFocusWhenReady(pendingFocus, clearPendingFocus)

  const goTo = (target: Tab, elementId: string) => {
    if (tab !== target) setTab(target)
    setPendingFocus(elementId)
  }
  const goToRef = useRef(goTo)
  useEffect(() => {
    goToRef.current = goTo
  })
  // Stable callbacks: the calculation tree and the report are memoised on them.
  const openAssumption = useCallback((id: string) => goToRef.current('assumptions', `assumption-${id}`), [])
  const onRef = useCallback(
    (ref: string) => {
      const [kind, rest = ''] = ref.split(':', 2)
      if (kind === 'fact') onOpenFact(rest)
      else if (kind === 'result') goToRef.current('overview', `result-${rest.split('.')[0]}`)
      else if (kind === 'assumption') openAssumption(rest)
    },
    [onOpenFact, openAssumption],
  )

  const revision = e.current_revision ?? undefined
  // Same query as MethodTree and SourceLedger: tiers for the narrative's fact figures.
  const tree = useQuery({
    queryKey: ['method-tree', e.id, revision],
    queryFn: ({ signal }) => getMethodTree(e.id, revision, signal),
  })
  const factTiers = useMemo(() => {
    const map: Record<string, Tier> = {}
    if (tree.data) for (const f of collectFactInputs(tree.data)) if (f.tier) map[f.id] = f.tier
    return map
  }, [tree.data])

  const results = e.results ?? []
  return (
    <Tabs value={tab} onValueChange={onTabChange}>
      <div ref={tabsTop} aria-hidden className="scroll-mt-topbar" />
      {/* Sticky under the top bar so the sections stay one click away while reading a long tab. */}
      <TabsList
        aria-label="Estimate sections"
        className="sticky top-topbar z-(--z-sticky) -mx-4 bg-surface-muted px-4 lg:-mx-8 lg:px-8"
      >
        <TabsTrigger value="overview">
          <LayoutDashboard aria-hidden />
          Overview
        </TabsTrigger>
        <TabsTrigger value="calculation">
          <Calculator aria-hidden />
          Calculation
        </TabsTrigger>
        <TabsTrigger value="assumptions">
          <SlidersHorizontal aria-hidden />
          Assumptions
        </TabsTrigger>
        <TabsTrigger value="sources">
          <BookOpen aria-hidden />
          Sources
        </TabsTrigger>
        <TabsTrigger value="activity">
          <Activity aria-hidden />
          Activity
        </TabsTrigger>
      </TabsList>

      <TabsContent value="overview" className="space-y-8">
        <ResultCards results={results} />
        {results.length > 0 && (
          <Suspense fallback={<RangeChartSkeleton />}>
            <RangeChart results={results} />
          </Suspense>
        )}
        <Narrative html={e.narrative?.html} stale={e.narrative?.stale} gaveUp={gaveUp} onRef={onRef} factTiers={factTiers} />
        <KeyAssumptions estimateId={e.id} onOpen={openAssumption} />
        <PublishedComparison
          estimateId={e.id}
          comparisons={e.published_comparisons}
          tam={results.find((r) => r.measure === 'TAM')}
          onOpenFact={onOpenFact}
        />
        <SpecDetails spec={e.spec} />
      </TabsContent>

      <TabsContent value="calculation">
        <MethodTree estimateId={e.id} revision={revision} onOpenFact={onOpenFact} onOpenAssumption={openAssumption} />
      </TabsContent>

      <TabsContent value="assumptions" className="space-y-8">
        {e.narrative?.stale && <StaleReportNotice gaveUp={gaveUp} />}
        <AssumptionEditor estimateId={e.id} canEdit={canEdit} onDirtyChange={reportAssumptions} />
        {canEdit && <SamSomSettings estimateId={e.id} currency={results[0]?.currency ?? 'USD'} onDirtyChange={reportSamSom} />}
      </TabsContent>

      <TabsContent value="sources">
        <SourceLedger estimateId={e.id} revision={revision} onOpenFact={onOpenFact} />
      </TabsContent>

      <TabsContent value="activity">
        <ActivityLog steps={e.steps} />
      </TabsContent>

      <LeaveGuard dirty={dirty} />
      <ConfirmDialog
        open={pendingTab !== null}
        onOpenChange={(open) => !open && setPendingTab(null)}
        title={DISCARD_TITLE}
        description={DISCARD_DESCRIPTION}
        confirmLabel="Discard changes"
        cancelLabel="Keep editing"
        tone="danger"
        onConfirm={() => {
          const next = pendingTab
          setPendingTab(null)
          if (next) {
            focusTabAfterDialog.current = next
            switchTab(next)
          }
        }}
        onCloseAutoFocus={(ev) => {
          ev.preventDefault()
          document.querySelector<HTMLElement>(`[role="tab"][id$="-trigger-${focusTabAfterDialog.current}"]`)?.focus()
        }}
      />
    </Tabs>
  )
}

export default function EstimateDetailPage() {
  const { id = '' } = useParams()
  const q = useEstimate(id)
  const { isAdmin, roles } = usePermissions()
  const { user } = useAuth()
  const [factId, setFactId] = useState<string | null>(null)
  const [confirmCancel, setConfirmCancel] = useState(false)
  const qc = useQueryClient()
  // One key per intent: a repeat of the same click (double click, lost response) cannot start
  // a second run. A new key is made after the retry is accepted.
  const retryKey = useRef(newKey())
  const [retryError, setRetryError] = useState<string | null>(null)

  // Focus requests: after a retry or a code confirmation the progress heading, when a run finishes
  // the results heading (only if the user has not moved focus themselves).
  const [focusReq, setFocusReq] = useState<{ id: string; idleOnly: boolean } | null>(null)
  const clearFocusReq = useCallback(() => setFocusReq(null), [])
  useFocusWhenReady(focusReq?.id ?? null, clearFocusReq, { onlyIfIdle: focusReq?.idleOnly })

  // A page-level live region: the progress card's own announcements disappear with the card when the run ends.
  const status = q.data?.status
  const [announcement, setAnnouncement] = useState('')
  const [seenStatus, setSeenStatus] = useState(status)
  if (status !== seenStatus) {
    setSeenStatus(status)
    const wasRunning = !!seenStatus && (LIVE.has(seenStatus) || seenStatus === 'awaiting_confirmation')
    if (wasRunning && status === 'completed') {
      setAnnouncement('The estimate is complete. The results are ready.')
      setFocusReq({ id: 'results-h', idleOnly: true })
    } else if (wasRunning && status === 'failed') setAnnouncement('The estimate failed.')
    else if (wasRunning && status === 'cancelled') setAnnouncement('The estimate was cancelled.')
  }

  const retry = useMutation({
    mutationFn: () => retryEstimate(id, retryKey.current),
    onMutate: () => setRetryError(null),
    onSuccess: async () => {
      retryKey.current = newKey()
      await q.refetch()
      void qc.invalidateQueries({ queryKey: estimateKeys.all })
      toast.success('Retry started.')
      setFocusReq({ id: 'progress-h', idleOnly: false })
    },
    onError: (err: unknown) => {
      setRetryError(retryErrorMessage(err))
      if (err instanceof ApiError && err.status === 409) void q.refetch()
      requestAnimationFrame(() => document.getElementById(RETRY_BUTTON_ID)?.focus())
    },
  })
  const startRetry = () => {
    if (!retry.isPending) retry.mutate()
  }
  // The "Cancel estimate" button disappears with the run, so focus goes to the outcome message instead.
  const focusOutcome = useRef(false)
  const cancel = useMutation({
    mutationFn: () => cancelEstimate(id),
    onSuccess: async () => {
      toast.success('Estimate cancelled.')
      await q.refetch()
      focusOutcome.current = true
    },
    onError: (e: Error) => toast.error(errorMessage(e) || 'Could not cancel the estimate.'),
    onSettled: () => setConfirmCancel(false),
  })

  // The question may be long: three lines, and a way to read the rest.
  const [titleExpanded, setTitleExpanded] = useState(false)
  const [titleOverflows, setTitleOverflows] = useState(false)

  if (q.isPending) return <PageSkeleton variant="detail" label="Loading estimate…" />
  if (q.isError || !q.data) return <ErrorState title="Could not load this estimate" error={q.error} onRetry={() => void q.refetch()} />

  const e = q.data
  // UI shaping only; the server enforces ownership (403).
  const isOwner = !!user && (!e.created_by || e.created_by.id === user.id)
  const canEdit = isAdmin || (roles.includes('analyst') && isOwner)
  // UI shaping only; the server enforces who may retry and the cap (403 / 404 / 409).
  const retriesLeft = e.max_retries == null || (e.retry_count ?? 0) < e.max_retries
  const retryProps = {
    onRetry: retriesLeft ? startRetry : undefined,
    pending: retry.isPending,
    error: retryError,
    exhausted: !retriesLeft,
  }
  const metaLine = [
    e.created_by?.display_name,
    e.created_at ? `Created ${formatDate(e.created_at)}` : null,
    e.current_revision != null ? `Revision ${e.current_revision}` : null,
  ].filter(Boolean)

  return (
    <div className="space-y-6">
      <p role="status" className="sr-only">
        {announcement}
      </p>
      <PageHeader
        breadcrumbs={[{ label: 'Estimates', to: '/' }, { label: 'Estimate' }]}
        title={<QuestionTitle text={e.question} expanded={titleExpanded} onOverflow={setTitleOverflows} />}
        description={
          titleOverflows || titleExpanded ? (
            <button
              type="button"
              aria-expanded={titleExpanded}
              onClick={() => setTitleExpanded((v) => !v)}
              className="rounded-sm text-sm text-link underline underline-offset-2 hover:text-link-hover"
            >
              {titleExpanded ? 'Show less' : 'Show full question'}
            </button>
          ) : undefined
        }
        meta={
          <>
            <StatusBadge status={e.status} />
            <ConfidentialityBadge value={e.confidentiality} />
            {metaLine.length > 0 && <span>{metaLine.join(' · ')}</span>}
          </>
        }
        actions={
          <>
            {e.status === 'completed' && <ExportMenu estimateId={id} revision={e.current_revision ?? undefined} />}
            {canEdit && CANCELLABLE.has(e.status) && (
              <Button variant="secondary" onClick={() => setConfirmCancel(true)}>
                <XCircle aria-hidden />
                Cancel estimate
              </Button>
            )}
          </>
        }
      />

      {e.status !== 'completed' && <SpecDetails spec={e.spec} />}

      {LIVE.has(e.status) && <ProgressTimeline estimateId={id} />}
      {e.status === 'awaiting_confirmation' && (
        <CodeConfirmation
          estimateId={id}
          onConfirmed={() => {
            void q.refetch()
            setFocusReq({ id: 'progress-h', idleOnly: false })
          }}
        />
      )}
      {(e.status === 'failed' || e.status === 'cancelled') && (
        <>
          <div id={OUTCOME_ID} tabIndex={-1} className="scroll-mt-topbar rounded-md focus:outline-2 focus:outline-offset-2 focus:outline-focus">
            <FailedCallout
              status={e.status}
              errorCode={e.error_code}
              steps={e.steps}
              retry={e.status === 'failed' && canEdit ? retryProps : undefined}
            />
          </div>
          <section aria-labelledby="steps-h" className="space-y-3 rounded-lg border border-border bg-surface p-4 shadow-xs">
            <h2 id="steps-h" className="text-lg">
              Steps
            </h2>
            <StepTimeline steps={e.steps ?? []} />
          </section>
        </>
      )}
      {e.status === 'completed' && <CompletedBody e={e} canEdit={canEdit} gaveUp={q.narrativeGaveUp} onOpenFact={setFactId} />}

      <FactDrawer factId={factId} onClose={() => setFactId(null)} />
      <ConfirmDialog
        open={confirmCancel}
        onOpenChange={setConfirmCancel}
        tone="danger"
        title="Cancel this estimate?"
        description="Work in progress stops and cannot be resumed."
        confirmLabel="Cancel estimate"
        cancelLabel="Keep running"
        loading={cancel.isPending}
        onConfirm={() => cancel.mutate()}
        onCloseAutoFocus={(ev) => {
          if (!focusOutcome.current) return
          focusOutcome.current = false
          const outcome = document.getElementById(OUTCOME_ID)
          if (outcome) {
            ev.preventDefault()
            outcome.focus()
          }
        }}
      />
    </div>
  )
}
