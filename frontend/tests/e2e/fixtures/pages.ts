import { expect as baseExpect, type Page } from '@playwright/test'
import { ESTIMATE_COMPLETED } from './mockApi.ts'

// Shared by the axe and visual specs: every main page with a "ready" check that proves
// the data has rendered (so a scan or screenshot never sees a skeleton).

// The dev server compiles lazy route chunks on first hit, which can take a while when several
// runs share it; generous assertion timeout so these specs wait instead of flaking.
export const expect = baseExpect.configure({ timeout: 20_000 })

export type PageCase = {
  name: string
  path: string
  signedIn?: boolean
  ready: (p: Page) => Promise<void>
}

export const PAGES: PageCase[] = [
  { name: 'login', path: '/login', signedIn: false, ready: (p) => expect(p.getByRole('heading', { name: /sign in to tamsquare/i })).toBeVisible() },
  { name: 'estimate-list', path: '/', ready: (p) => expect(p.getByText(/cloud accounting software for SMEs/i).first()).toBeVisible() },
  { name: 'new-estimate', path: '/estimates/new', ready: (p) => expect(p.getByRole('textbox', { name: 'Question' })).toBeVisible() },
  { name: 'estimate-detail-overview', path: '/estimates/est-completed?tab=overview', ready: (p) => expect(p.getByRole('button', { name: /35% cloud adoption share/i })).toBeVisible() },
  { name: 'estimate-detail-calculation', path: '/estimates/est-completed?tab=calculation', ready: (p) => expect(p.getByText('TAM (bottom-up)').first()).toBeVisible() },
  { name: 'estimate-detail-assumptions', path: '/estimates/est-completed?tab=assumptions', ready: (p) => expect(p.getByText('Average spend per SME').first()).toBeVisible() },
  { name: 'estimate-detail-sources', path: '/estimates/est-completed?tab=sources', ready: (p) => expect(p.getByText('SMEs in Germany').first()).toBeVisible() },
  { name: 'estimate-detail-activity', path: '/estimates/est-completed?tab=activity', ready: (p) => expect(p.getByRole('table', { name: 'Pipeline step log' })).toBeVisible() },
  { name: 'estimate-detail-awaiting', path: '/estimates/est-awaiting', ready: (p) => expect(p.getByText('C28.25').first()).toBeVisible() },
  { name: 'sources', path: '/sources', ready: (p) => expect(p.getByText('Eurostat SBS').first()).toBeVisible() },
  { name: 'audit', path: '/admin/audit', ready: (p) => expect(p.getByText('assumption.updated').first()).toBeVisible() },
  { name: 'not-found', path: '/does-not-exist', ready: (p) => expect(p.getByText(/page not found/i)).toBeVisible() },
]

/** Fonts loaded and every finite CSS animation/transition finished: a stable page to scan or capture.
 *  Infinite ones (spinners, skeleton pulse, the live dot) never finish and are left running. */
export async function settle(page: Page) {
  await page.evaluate(async () => {
    await document.fonts.ready
    await Promise.all(document
        .getAnimations()
        .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => undefined)))
  })
}

/** A failed estimate (the mock has no failed detail, only a list row), added on top of mockApi. */
export const ESTIMATE_FAILED = {
  ...ESTIMATE_COMPLETED,
  id: 'est-failed',
  question: 'Size the market for drone crop spraying in Brazil',
  status: 'failed',
  current_revision: null,
  error_code: 'insufficient_data',
  results: [],
  narrative: null,
  published_comparisons: [],
  completed_at: null,
  steps: [
    ...ESTIMATE_COMPLETED.steps.slice(0, 4),
    { step: 'fetch_official', status: 'failed', started_at: '2026-10-28T08:20:00Z', finished_at: '2026-10-28T08:21:00Z', detail: { message: 'No matching series for this geography.' } },
  ],
}

/** A running estimate, for the progress timeline and the cancel dialog. */
export const ESTIMATE_RUNNING = {
  ...ESTIMATE_COMPLETED,
  id: 'est-running',
  question: 'What is the UK market for veterinary practice management software?',
  status: 'running',
  current_revision: null,
  results: [],
  narrative: null,
  published_comparisons: [],
  completed_at: null,
  steps: [
    ...ESTIMATE_COMPLETED.steps.slice(0, 4),
    { step: 'fetch_official', status: 'running', started_at: '2026-11-04T14:35:00Z', finished_at: null, detail: null },
  ],
}

/** Serve extra estimate detail bodies; call after mockApi so these routes take precedence. */
export async function mockExtraEstimates(page: Page) {
  const extras: Record<string, unknown> = { 'est-failed': ESTIMATE_FAILED, 'est-running': ESTIMATE_RUNNING }
  await page.route('**/api/v1/estimates/est-*', (route) => {
    const path = new URL(route.request().url()).pathname
    const body = extras[path.replace('/api/v1/estimates/', '')]
    if (route.request().method() !== 'GET' || !body) return route.fallback()
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  })
}
