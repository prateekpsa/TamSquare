import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, BookOpen, Calculator, LayoutDashboard, SlidersHorizontal, XCircle } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { ApiError } from '../../../api/client'
import { retryEstimate } from '../../../api/estimates'
import { cancelEstimate, getMethodTree } from '../../../api/results'
import type { Confidentiality, Estimate, Tier } from '../../../api/types'
import { useAuth } from '../../../auth/AuthProvider'
import { usePermissions } from '../../../auth/usePermissions'
import { KeyValueList, StatusBadge } from '../../../components/data'
import RangeChart from '../../../components/data/charts/RangeChart'
import { PageHeader, PageSkeleton } from '../../../components/layout'
import {
  Badge,
  type BadgeTone,
  Button,
  Callout,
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
import { estimateKeys } from '../queryKeys'

const CANCELLABLE = new Set(['queued', 'parsing', 'awaiting_confirmation', 'running'])
const LIVE = new Set(['queued', 'parsing', 'running'])

const TABS = ['overview', 'calculation', 'assumptions', 'sources', 'activity'] as const
type Tab = (typeof TABS)[number]
const isTab = (v: string | null): v is Tab => !!v && (TABS as readonly string[]).includes(v)

const CONFIDENTIALITY: Record<Confidentiality, [string, BadgeTone]> = {
  public: ['Public', 'neutral'],
  internal: ['Internal', 'info'],
  confidential: ['Confidential', 'warning'],
}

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

/** Scroll to and focus an element by id; false when it is not rendered yet. */
function focusEl(id: string): boolean {
  const el = document.getElementById(id)
  if (!el) return false
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.focus({ preventScroll: true })
  return true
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
  const setTab = (v: string) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p)
        next.set('tab', v)
        return next
      },
      { replace: true },
    )
  // Switching tabs from far down a long tab would leave the new panel scrolled out of view.
  // Focus stays on the tab so arrow-key navigation keeps working.
  const tabsTop = useRef<HTMLDivElement>(null)
  const onTabChange = (v: string) => {
    setTab(v)
    const top = tabsTop.current
    if (top && top.getBoundingClientRect().top < 0) top.scrollIntoView?.({ block: 'start' })
  }

  // Focus waits until the target tab has rendered (and loaded its data).
  const [pendingFocus, setPendingFocus] = useState<string | null>(null)
  useEffect(() => {
    if (!pendingFocus) return
    let tries = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    const attempt = () => {
      if (focusEl(pendingFocus) || ++tries >= 40) setPendingFocus(null)
      else timer = setTimeout(attempt, 75)
    }
    const raf = requestAnimationFrame(attempt)
    return () => {
      cancelAnimationFrame(raf)
      clearTimeout(timer)
    }
  }, [pendingFocus, tab])

  const goTo = (target: Tab, elementId: string) => {
    if (tab !== target) setTab(target)
    setPendingFocus(elementId)
  }
  const openAssumption = (id: string) => goTo('assumptions', `assumption-${id}`)
  const onRef = (ref: string) => {
    const [kind, rest = ''] = ref.split(':', 2)
    if (kind === 'fact') onOpenFact(rest)
    else if (kind === 'result') goTo('overview', `result-${rest.split('.')[0]}`)
    else if (kind === 'assumption') openAssumption(rest)
  }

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
        <RangeChart results={results} />
        <Narrative html={e.narrative?.html} stale={e.narrative?.stale} gaveUp={gaveUp} onRef={onRef} factTiers={factTiers} />
        <KeyAssumptions estimateId={e.id} onOpen={openAssumption} />
        <PublishedComparison comparisons={e.published_comparisons} tam={results.find((r) => r.measure === 'TAM')} onOpenFact={onOpenFact} />
        <SpecDetails spec={e.spec} />
      </TabsContent>

      <TabsContent value="calculation">
        <MethodTree estimateId={e.id} revision={revision} onOpenFact={onOpenFact} onOpenAssumption={openAssumption} />
      </TabsContent>

      <TabsContent value="assumptions" className="space-y-8">
        {e.narrative?.stale && (
          <Callout role="status" tone={gaveUp ? 'warning' : 'info'}>
            {gaveUp
              ? 'The report is out of date and has not been regenerated yet. Reload the page to check again.'
              : 'The report is out of date and is being regenerated for the latest revision.'}
          </Callout>
        )}
        <AssumptionEditor estimateId={e.id} canEdit={canEdit} />
        {canEdit && <SamSomSettings estimateId={e.id} currency={results[0]?.currency ?? 'USD'} />}
      </TabsContent>

      <TabsContent value="sources">
        <SourceLedger estimateId={e.id} revision={revision} onOpenFact={onOpenFact} />
      </TabsContent>

      <TabsContent value="activity">
        <ActivityLog steps={e.steps} />
      </TabsContent>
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
  const [focusProgress, setFocusProgress] = useState(false)
  const retry = useMutation({
    mutationFn: () => retryEstimate(id, retryKey.current),
    onMutate: () => setRetryError(null),
    onSuccess: async () => {
      retryKey.current = newKey()
      await q.refetch()
      void qc.invalidateQueries({ queryKey: estimateKeys.all })
      toast.success('Retry started.')
      setFocusProgress(true)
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
  // Move focus to the progress heading once the page has switched from the failure to the run.
  const status = q.data?.status
  useEffect(() => {
    if (!focusProgress || !status || !LIVE.has(status)) return
    const raf = requestAnimationFrame(() => {
      focusEl('progress-h')
      setFocusProgress(false)
    })
    return () => cancelAnimationFrame(raf)
  }, [focusProgress, status])
  const cancel = useMutation({
    mutationFn: () => cancelEstimate(id),
    onSuccess: () => {
      toast.success('Estimate cancelled.')
      void q.refetch()
    },
    onError: (e: Error) => toast.error(e.message || 'Could not cancel.'),
    onSettled: () => setConfirmCancel(false),
  })

  if (q.isPending) return <PageSkeleton label="Loading estimate…" />
  if (q.isError) return <ErrorState title="Could not load this estimate" error={q.error} onRetry={() => void q.refetch()} />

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
  const [confLabel, confTone] = CONFIDENTIALITY[e.confidentiality] ?? [e.confidentiality, 'neutral']
  const metaLine = [
    e.created_by?.display_name,
    e.created_at ? `Created ${formatDate(e.created_at)}` : null,
    e.current_revision != null ? `Revision ${e.current_revision}` : null,
  ].filter(Boolean)

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: 'Estimates', to: '/' }, { label: e.question }]}
        title={e.question}
        meta={
          <>
            <StatusBadge status={e.status} />
            <Badge tone={confTone}>{confLabel}</Badge>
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
      {e.status === 'awaiting_confirmation' && <CodeConfirmation estimateId={id} onConfirmed={() => void q.refetch()} />}
      {(e.status === 'failed' || e.status === 'cancelled') && (
        <>
          <FailedCallout
            status={e.status}
            errorCode={e.error_code}
            steps={e.steps}
            retry={e.status === 'failed' && canEdit ? retryProps : undefined}
          />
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
      />
    </div>
  )
}
