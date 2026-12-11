import type { Page, Route } from '@playwright/test'

// Deterministic /api/v1 responses so e2e screenshots don't need the Django backend.
// Shapes follow src/api/types.ts (docs/api_contracts.md). Values are decimal strings.

export const ME_ADMIN = {
  id: 'u1',
  email: 'analyst@example.com',
  display_name: 'Asha Analyst',
  roles: ['analyst', 'admin'],
  permissions: ['estimate.create', 'estimate.edit', 'source.manage', 'audit.read'],
}

const range = (low: string, base: string, high: string) => ({ low, base, high })
const user = { id: 'u1', display_name: 'Asha Analyst' }

const spec = {
  product: 'Cloud accounting software',
  buyer_type: 'b2b',
  buyer_description: 'Small and medium enterprises',
  geographies: ['DE'],
  target_year: 2026,
  currency: 'USD',
  value_basis: 'annual_revenue',
  sam_segments: [{ dimension: 'size_class', values: ['10-49', '50-249'] }],
  som: { horizon_years: 5 },
}

const doneSteps = [
  'parse_question',
  'map_codes',
  'await_confirmation',
  'plan_methods',
  'fetch_official',
  'propose_assumptions',
  'calculate',
  'triangulate_and_grade',
  'write_report',
].map((step, i) => ({
  step,
  status: 'succeeded',
  started_at: `2026-11-02T10:${String(i * 2).padStart(2, '0')}:00Z`,
  finished_at: `2026-11-02T10:${String(i * 2 + 1).padStart(2, '0')}:00Z`,
  detail: null,
}))

const results = [
  { measure: 'TAM', range: range('121400000', '158600000', '204900000'), currency: 'USD', grade: 'B', divergence_flag: false },
  { measure: 'SAM', range: range('48200000', '63100000', '81700000'), currency: 'USD', grade: 'B' },
  { measure: 'SOM', range: range('2100000', '3800000', '6200000'), currency: 'USD', grade: 'C', horizon_years: 5 },
]

export const ESTIMATE_COMPLETED = {
  id: 'est-completed',
  question: 'What is the market for cloud accounting software for SMEs in Germany?',
  spec,
  status: 'completed',
  confidentiality: 'internal',
  current_revision: 2,
  steps: doneSteps,
  results,
  narrative: {
    html:
      '<p>The total addressable market is <span data-ref="result:TAM.base">USD 158.6M</span>, ' +
      'built from <span data-ref="fact:f1">2.4M SMEs</span> and an assumed ' +
      '<span data-ref="assumption:a1">35% cloud adoption share</span>.</p>' +
      '<p>Published estimates sit within the range.</p>',
    stale: false,
  },
  published_comparisons: [
    { fact_id: 'f2', publisher: 'Example Research', title: 'DACH accounting software 2025', value: '172000000', currency: 'USD', tier: 'D', scope_match: 'partial' },
  ],
  created_by: user,
  created_at: '2026-11-02T10:00:00Z',
  completed_at: '2026-11-02T10:18:00Z',
}

export const ESTIMATE_AWAITING = {
  ...ESTIMATE_COMPLETED,
  id: 'est-awaiting',
  question: 'How large is the market for industrial heat pumps in France?',
  status: 'awaiting_confirmation',
  current_revision: null,
  steps: [
    ...doneSteps.slice(0, 2),
    { step: 'await_confirmation', status: 'running', started_at: '2026-11-03T09:04:00Z', finished_at: null, detail: null },
  ],
  results: [],
  narrative: null,
  published_comparisons: [],
}

const CODE_MAPPINGS = [
  { id: 'cm1', geography: 'FR', system: 'NACE', code: 'C28.25', title: 'Manufacture of non-domestic cooling and ventilation equipment', confidence: '0.82', is_niche: true, confirmed: false },
  { id: 'cm2', geography: 'FR', system: 'PRODCOM', code: '28.25.13.80', title: 'Heat pumps other than air conditioning machines', confidence: '0.67', is_niche: false, confirmed: false },
]

const assumption = (id: string, key: string, label: string, r: [string, string, string], rationale: string) => ({
  id, key, label, unit: 'percent', range: range(...r), rationale, origin: 'agent', version: 2, supporting_fact_ids: ['f1'],
})

const ASSUMPTIONS = [
  assumption('a1', 'adoption_rate', 'Cloud adoption share', ['25.000000', '35.000000', '50.000000'], 'Vendor survey reports 31% current cloud use.'),
  assumption('a2', 'arpa', 'Average spend per SME', ['540.000000', '660.000000', '800.000000'], 'List prices of the three leading vendors, mid tier.'),
]

const node = (node_id: string, label: string, expression: string, r: [string, string, string], inputs: unknown[]) => ({
  node_id, label, expression, range: range(...r), inputs,
})

const METHOD_TREE = {
  revision: 2,
  measures: [
    {
      measure: 'TAM',
      methods: [
        {
          method: 'bottom_up',
          formula_id: 'count_x_adoption_x_arpa',
          status: 'ok',
          range: results[0].range,
          weight: '0.7',
          grade: 'B',
          root: node('n1', 'TAM (bottom-up)', 'firms × adoption × spend', ['121400000', '158600000', '204900000'], [
            { role: 'firms', kind: 'fact', id: 'f1', label: 'SMEs in Germany', value: '2400000', tier: 'A' },
            { role: 'adoption', kind: 'assumption', id: 'a1', label: 'Cloud adoption share', range: range('25', '35', '50'), version: 2 },
            { role: 'spend', kind: 'assumption', id: 'a2', label: 'Average spend per SME', range: range('540', '660', '800'), version: 2 },
          ]),
        },
        { method: 'top_down', formula_id: 'industry_revenue_x_share', status: 'ok', range: range('130000000', '165000000', '210000000'), weight: '0.3', grade: 'C', root: null },
      ],
    },
  ],
}

const FACT = {
  id: 'f1', label: 'SMEs in Germany', value: '2400000', unit: 'enterprises', currency: null,
  period: { label: '2024', start: '2024-01-01', end: '2024-12-31' }, geography: 'DE',
  industry_code: null, tier: 'A',
  source: { slug: 'eurostat', name: 'Eurostat SBS', publisher: 'Eurostat', licence_name: 'CC BY 4.0', attribution_text: '© European Union' },
  dataset: { external_id: 'sbs_sc_ovw', title: 'Enterprises by size class' }, series_id: 'DE.TOTAL.SME', source_url: 'https://ec.europa.eu/eurostat',
  citation: {
    text: 'Eurostat. Enterprises by size class. Available at https://ec.europa.eu/eurostat (accessed 2026-11-02). © European Union. Licence: CC BY 4.0.',
    url: 'https://ec.europa.eu/eurostat',
  },
  extraction: { method: 'api', path: '$.value[0]', quote: null, page_ref: null },
  release_date: '2025-06-30', retrieved_at: '2026-11-02T10:06:00Z',
  snapshot: { id: 's1', content_sha256: 'ab12', retrieved_at: '2026-11-02T10:06:00Z' }, report: null, status: 'active',
}

const listItem = (id: string, question: string, status: string, headline: unknown, created_at: string) => ({
  id, question, status, confidentiality: 'internal', current_revision: headline ? 1 : null, headline,
  created_by: user, created_at, completed_at: headline ? created_at : null,
})

const ESTIMATE_LIST = {
  results: [
    listItem('est-completed', ESTIMATE_COMPLETED.question, 'completed', { measure: 'TAM', base: '158600000', currency: 'USD', grade: 'B' }, '2026-11-02T10:00:00Z'),
    listItem('est-awaiting', ESTIMATE_AWAITING.question, 'awaiting_confirmation', null, '2026-11-03T09:00:00Z'),
    listItem('est-running', 'What is the UK market for veterinary practice management software?', 'running', null, '2026-11-04T14:30:00Z'),
    listItem('est-failed', 'Size the market for drone crop spraying in Brazil', 'failed', null, '2026-10-28T08:15:00Z'),
  ],
  next_cursor: 'c2',
  previous_cursor: null,
}

const SOURCES = {
  results: [
    { slug: 'eurostat', name: 'Eurostat SBS', publisher: 'Eurostat', default_tier: 'A', enabled: true, health: 'ok', last_health_check_at: '2026-12-09T06:00:00Z', licence_name: 'CC BY 4.0' },
    { slug: 'world_bank', name: 'World Bank WDI', publisher: 'World Bank', default_tier: 'A', enabled: true, health: 'degraded', last_health_check_at: '2026-12-09T06:00:00Z', licence_name: 'CC BY 4.0' },
    { slug: 'published', name: 'Published reports', publisher: 'Various', default_tier: 'D', enabled: false, health: 'down', last_health_check_at: null, licence_name: 'Fair use quote' },
  ],
}

const AUDIT = {
  results: [
    { id: 1, occurred_at: '2026-12-09T11:02:00Z', actor: user, action: 'assumption.updated', object_type: 'assumption', object_id: 'a1', request_id: 'req-1', data: { before: { base: '30' }, after: { base: '35' } } },
    { id: 2, occurred_at: '2026-12-09T10:40:00Z', actor: user, action: 'source.disabled', object_type: 'source', object_id: 'published', request_id: 'req-2', data: { enabled: false } },
    { id: 3, occurred_at: '2026-12-08T16:12:00Z', actor: null, action: 'estimate.completed', object_type: 'estimate', object_id: 'est-completed', request_id: null, data: {} },
  ],
  next_cursor: null,
  previous_cursor: null,
}

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })

export interface MockApiOptions {
  /** `false` makes /auth/me return 401 (the login page) until POST /auth/login succeeds. */
  signedIn?: boolean
  /** Stateful write handlers (sign-in, create, confirm codes, edit assumption, export). Default: read-only. */
  writable?: boolean
}

export interface RecordedRequest {
  method: string
  path: string
  headers: Record<string, string>
  body: unknown
}

export interface MockApiHandle {
  /** Every non-GET request the page made, in order (only populated when `writable`). */
  requests: RecordedRequest[]
}

const unauth = { error: { code: 'not_authenticated', message: 'Sign in required.' } }

/**
 * Install the mock API. With `writable: true` the write calls the user flows need are stateful for
 * the lifetime of this page: sign-in, POST /estimates, code confirmation, PATCH assumption, exports.
 */
export async function mockApi(page: Page, { signedIn = true, writable = false }: MockApiOptions = {}): Promise<MockApiHandle> {
  const handle: MockApiHandle = { requests: [] }
  let authed = signedIn
  let confirmed = false
  let revision = ESTIMATE_COMPLETED.current_revision
  let assumptions = ASSUMPTIONS.map((a) => ({ ...a }))
  let created: { id: string; question: string; confidentiality: string } | null = null
  const exportJobs = new Map<string, { id: string; format: string; polls: number }>()

  const currentEstimate = () => ({ ...ESTIMATE_COMPLETED, current_revision: revision, narrative: { ...ESTIMATE_COMPLETED.narrative, stale: revision !== ESTIMATE_COMPLETED.current_revision } })

  await page.context().addCookies([{ name: 'csrftoken', value: 'e2e', url: 'http://127.0.0.1:5173' }])
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.replace(/^\/api\/v1/, '')
    const method = route.request().method()

    if (path === '/auth/me') return authed ? json(route, ME_ADMIN) : json(route, unauth, 401)
    if (writable && path === '/auth/login' && method === 'POST') {
      const body = route.request().postDataJSON() as { email?: string; password?: string }
      handle.requests.push({ method, path, headers: route.request().headers(), body })
      if (body.password === 'wrong') return json(route, { error: { code: 'invalid_credentials', message: 'Invalid credentials.' } }, 401)
      authed = true
      return json(route, ME_ADMIN)
    }
    if (writable && path === '/auth/logout' && method === 'POST') {
      authed = false
      return route.fulfill({ status: 204 })
    }
    if (path.startsWith('/auth/')) return json(route, unauth, 401)

    if (path.endsWith('/events'))
      // One heartbeat, then the stream ends; the page falls back to its reconnect logic.
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body: 'event: heartbeat\ndata: {}\n\n' })

    if (method !== 'GET') {
      if (!writable) return json(route, { error: { code: 'read_only', message: 'Mock API is read-only.' } }, 405)
      const req = route.request()
      const record = (): RecordedRequest => ({ method, path, headers: req.headers(), body: req.postData() ? req.postDataJSON() : null })

      if (method === 'POST' && path === '/estimates') {
        const r = record()
        handle.requests.push(r)
        const body = r.body as { question: string; confidentiality: string }
        created = { id: 'est-new', question: body.question, confidentiality: body.confidentiality }
        return json(route, { id: 'est-new', status: 'queued', events_url: '/api/v1/estimates/est-new/events', created_at: '2026-12-11T09:00:00Z' }, 201)
      }
      if (method === 'POST' && path === '/estimates/est-awaiting/code-mappings/confirm') {
        handle.requests.push(record())
        if (confirmed) return json(route, { error: { code: 'conflict', message: 'Not awaiting confirmation.' } }, 409)
        confirmed = true
        return json(route, { status: 'running' }, 202)
      }
      const patch = path.match(/^\/estimates\/est-completed\/assumptions\/([^/]+)$/)
      if (method === 'PATCH' && patch) {
        const r = record()
        handle.requests.push(r)
        const a = assumptions.find((x) => x.id === patch[1])
        if (!a) return json(route, { error: { code: 'not_found', message: 'No such assumption.' } }, 404)
        if (r.headers['if-match'] !== String(a.version))
          return json(route, { error: { code: 'precondition_failed', message: 'Assumption changed.' } }, 412)
        const body = r.body as { range: typeof a.range; rationale: string }
        const updated = { ...a, range: body.range, rationale: body.rationale, origin: 'user', version: a.version + 1 }
        assumptions = assumptions.map((x) => (x.id === a.id ? updated : x))
        revision += 1
        return json(route, { revision, results, assumption: updated })
      }
      if (method === 'POST' && path === '/estimates/est-completed/exports') {
        const r = record()
        handle.requests.push(r)
        const id = `exp-${exportJobs.size + 1}`
        const format = (r.body as { format: string }).format
        exportJobs.set(id, { id, format, polls: 0 })
        return json(route, { id, status: 'queued', estimate_id: 'est-completed', revision, format, byte_size: null, download_url: null, expires_at: null, created_at: '2026-12-11T09:00:00Z' }, 202)
      }
      return json(route, { error: { code: 'not_mocked', message: `No write mock for ${method} ${path}` } }, 405)
    }

    if (path === '/estimates') return json(route, ESTIMATE_LIST)
    if (path === '/estimates/est-new' && created)
      return json(route, {
        ...ESTIMATE_COMPLETED, id: created.id, question: created.question, confidentiality: created.confidentiality,
        status: 'queued', current_revision: null, steps: [], results: [], narrative: null, published_comparisons: [],
      })
    if (path === '/estimates/est-completed') return json(route, currentEstimate())
    if (path === '/estimates/est-awaiting')
      return json(route, confirmed ? { ...ESTIMATE_AWAITING, status: 'running' } : ESTIMATE_AWAITING)
    if (path === '/estimates/est-awaiting/code-mappings') return json(route, { results: CODE_MAPPINGS })
    if (path === '/estimates/est-completed/method-tree') return json(route, { ...METHOD_TREE, revision })
    if (path === '/estimates/est-completed/assumptions') return json(route, assumptions)
    if (path.startsWith('/facts/')) return json(route, FACT)
    const job = path.match(/^\/exports\/([^/]+)$/)
    if (job && exportJobs.has(job[1])) {
      const j = exportJobs.get(job[1])!
      return json(route, {
        id: j.id, status: 'ready', estimate_id: 'est-completed', revision, format: j.format, byte_size: 48213,
        download_url: `/api/v1/exports/download/token-${j.id}`, expires_at: '2026-12-11T09:05:00Z', created_at: '2026-12-11T09:00:00Z',
      })
    }
    if (path === '/sources') return json(route, SOURCES)
    if (path === '/audit-events') return json(route, AUDIT)
    if (path.startsWith('/taxonomy/')) return json(route, { results: [] })

    return json(route, { error: { code: 'not_found', message: `No mock for ${path}` } }, 404)
  })
  return handle
}
