import AxeBuilder from '@axe-core/playwright'
import { test, type Page } from '@playwright/test'
import { mockApi } from './fixtures/mockApi.ts'
import { expect, mockExtraEstimates, PAGES, settle } from './fixtures/pages.ts'

// UI reform Phase 6: axe (WCAG 2.1 A and AA) must report ZERO violations on every main
// page and on each overlay. The Phase 0 "before" count is in baseline/a11y.json.

test.setTimeout(90_000)

const A11Y_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']

async function expectNoViolations(page: Page, { disableRules = [] as string[] } = {}) {
  await settle(page)
  const { violations } = await new AxeBuilder({ page }).withTags(A11Y_TAGS).disableRules(disableRules).analyze()
  // Readable failure: rule id, impact and the offending selectors.
  const summary = violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, targets: v.nodes.map((n) => n.target.join(' ')) }))
  expect(summary).toEqual([])
}

async function open(page: Page, path: string, signedIn = true) {
  await mockApi(page, { signedIn })
  await mockExtraEstimates(page)
  await page.goto(path)
}

test.describe('pages', () => {
  for (const c of PAGES) {
    test(c.name, async ({ page }) => {
      await open(page, c.path, c.signedIn ?? true)
      await c.ready(page)
      await expectNoViolations(page)
    })
  }

  test('estimate detail: failed', async ({ page }) => {
    await open(page, '/estimates/est-failed')
    await expect(page.getByText('This estimate failed')).toBeVisible()
    await expectNoViolations(page)
  })

  test('estimate detail: running', async ({ page }) => {
    await open(page, '/estimates/est-running')
    await expect(page.getByRole('heading', { name: /veterinary practice management/i }).first()).toBeVisible()
    await expect(page.getByRole('list', { name: 'Pipeline steps' }).or(page.getByRole('list', { name: /progress/i })).first()).toBeVisible()
    await expectNoViolations(page)
  })
})

test.describe('overlays', () => {
  // Radix modal menus mark the page aria-hidden while open. axe's `aria-hidden-focus` only
  // accepts that when a role=dialog is open, so it flags the page's links and buttons even
  // though a menu traps focus. That rule is switched off for the two menu scans, and the
  // trap itself is asserted instead (Tab stays inside the menu).
  async function expectMenuTrapsFocus(page: Page) {
    const inMenu = () => page.evaluate(() => !!document.activeElement?.closest('[role="menu"]'))
    for (const key of ['Tab', 'Tab', 'Shift+Tab']) {
      await page.keyboard.press(key)
      expect(await inMenu()).toBe(true)
    }
  }

  test('user menu', async ({ page }) => {
    await open(page, '/')
    await expect(page.getByText(/cloud accounting software for SMEs/i).first()).toBeVisible()
    await page.getByRole('button', { name: /asha analyst/i }).click()
    await expect(page.getByRole('menuitem', { name: 'Sign out' })).toBeVisible()
    await expectNoViolations(page, { disableRules: ['aria-hidden-focus'] })
    await expectMenuTrapsFocus(page)
  })

  test('export menu', async ({ page }) => {
    await open(page, '/estimates/est-completed')
    await expect(page.getByRole('button', { name: /35% cloud adoption share/i })).toBeVisible()
    await page.getByRole('button', { name: 'Export' }).click()
    await expect(page.getByRole('menuitem', { name: 'Excel workbook' })).toBeVisible()
    await expectNoViolations(page, { disableRules: ['aria-hidden-focus'] })
    await expectMenuTrapsFocus(page)
  })

  test('fact drawer', async ({ page }) => {
    await open(page, '/estimates/est-completed')
    await page.getByRole('button', { name: /2\.4M SMEs/ }).click()
    const drawer = page.getByRole('dialog')
    await expect(drawer).toBeVisible()
    await expect(drawer.getByText('Eurostat SBS').first()).toBeVisible()
    await expectNoViolations(page)
  })

  test('confirm dialog: cancel estimate', async ({ page }) => {
    await open(page, '/estimates/est-awaiting')
    await page.getByRole('button', { name: 'Cancel estimate' }).click()
    await expect(page.getByRole('alertdialog').or(page.getByRole('dialog'))).toBeVisible()
    await expect(page.getByRole('button', { name: 'Keep running' })).toBeVisible()
    await expectNoViolations(page)
  })

  test('confirm dialog: cancel running estimate', async ({ page }) => {
    await open(page, '/estimates/est-running')
    await page.getByRole('button', { name: 'Cancel estimate' }).click()
    await expect(page.getByRole('button', { name: 'Keep running' })).toBeVisible()
    await expectNoViolations(page)
  })

  test('mobile nav drawer at 390px', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await open(page, '/')
    await page.getByRole('button', { name: 'Open menu' }).click()
    const nav = page.getByRole('dialog').getByRole('navigation', { name: 'Main' })
    await expect(nav).toBeVisible()
    await expectNoViolations(page)
  })

  test('collapsed sidebar', async ({ page }) => {
    await open(page, '/')
    await page.getByRole('button', { name: 'Collapse sidebar' }).click()
    await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible()
    await expectNoViolations(page)
  })
})

test.describe('mobile pages (390px)', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('login', async ({ page }) => {
    await open(page, '/login', false)
    await expect(page.getByRole('heading', { name: /sign in to tamsquare/i })).toBeVisible()
    await expectNoViolations(page)
  })

  test('estimate list', async ({ page }) => {
    await open(page, '/')
    await expect(page.getByText(/cloud accounting software for SMEs/i).first()).toBeVisible()
    await expectNoViolations(page)
  })
})
