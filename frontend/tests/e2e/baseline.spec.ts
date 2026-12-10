import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { mockApi } from './fixtures/mockApi.ts'

// UI reform Phase 0: record how each page looks and what axe reports BEFORE the
// Preferred Square theme lands. Run with `npm run test:e2e:baseline`; output goes to
// tests/e2e/baseline/ and is committed as the "before" reference.

const OUT = 'tests/e2e/baseline'
const A11Y_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']

type PageCase = { name: string; path: string; signedIn?: boolean; ready: (p: import('@playwright/test').Page) => Promise<void> }

const PAGES: PageCase[] = [
  { name: 'login', path: '/login', signedIn: false, ready: (p) => expect(p.getByRole('heading', { name: /sign in to tamsquare/i })).toBeVisible() },
  { name: 'estimate-list', path: '/', ready: (p) => expect(p.getByText(/cloud accounting software for SMEs/i).first()).toBeVisible() },
  { name: 'new-estimate', path: '/estimates/new', ready: (p) => expect(p.getByRole('textbox', { name: 'Question' })).toBeVisible() },
  { name: 'estimate-detail-completed', path: '/estimates/est-completed', ready: (p) => expect(p.getByText('Cloud adoption share').first()).toBeVisible() },
  { name: 'estimate-detail-awaiting', path: '/estimates/est-awaiting', ready: (p) => expect(p.getByText('C28.25').first()).toBeVisible() },
  { name: 'sources', path: '/sources', ready: (p) => expect(p.getByText('Eurostat SBS').first()).toBeVisible() },
  { name: 'audit', path: '/admin/audit', ready: (p) => expect(p.getByText('assumption.updated').first()).toBeVisible() },
  { name: 'not-found', path: '/does-not-exist', ready: (p) => expect(p.getByText(/page not found/i)).toBeVisible() },
]

type A11ySummary = { page: string; violations: { id: string; impact: string | null | undefined; nodes: number; help: string }[] }
const report: A11ySummary[] = []

test.describe.configure({ mode: 'serial' })

test.beforeAll(() => mkdirSync(OUT, { recursive: true }))

for (const c of PAGES) {
  test(`baseline: ${c.name}`, async ({ page }) => {
    await mockApi(page, { signedIn: c.signedIn ?? true })
    await page.goto(c.path)
    await c.ready(page)
    await page.screenshot({ path: `${OUT}/${c.name}.png`, fullPage: true, animations: 'disabled' })

    const axe = await new AxeBuilder({ page }).withTags(A11Y_TAGS).analyze()
    report.push({
      page: c.name,
      violations: axe.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, help: v.help })),
    })
  })
}

test.afterAll(() => {
  const total = report.reduce((n, r) => n + r.violations.reduce((m, v) => m + v.nodes, 0), 0)
  writeFileSync(
    `${OUT}/a11y.json`,
    `${JSON.stringify({ tags: A11Y_TAGS, totalViolatingNodes: total, pages: report }, null, 2)}\n`,
  )
})
