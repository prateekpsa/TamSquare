import { test, type Page } from '@playwright/test'
import { mockApi } from './fixtures/mockApi.ts'
import { expect, mockExtraEstimates, PAGES, settle } from './fixtures/pages.ts'

// UI reform Phase 6: screenshot baselines for every page and the dev styleguide.
//
// Baselines live in tests/e2e/visual.spec.ts-snapshots/ and are suffixed with the platform
// (-chromium-win32.png); another OS needs its own set (`--update-snapshots`). Text
// rendering differs between platforms, so baselines are not portable.
//
// Regenerate: npx playwright test --project=chromium tests/e2e/visual.spec.ts --update-snapshots
//
// Determinism: the mock returns fixed data and dates, the timezone and locale are pinned in
// playwright.config.ts, chart animations are off, and the page is captured only after fonts
// and CSS animations have settled. The one time-dependent view, the elapsed timer of a
// running estimate, is not captured.

test.setTimeout(90_000)

async function capture(page: Page, name: string, fullPage = true) {
  await settle(page)
  // The caret of a focused input blinks; hide it so a capture cannot catch it half-drawn.
  await expect(page).toHaveScreenshot(`${name}.png`, { fullPage, caret: 'hide' })
}

async function open(page: Page, path: string, signedIn = true) {
  await mockApi(page, { signedIn })
  await mockExtraEstimates(page)
  await page.goto(path)
}

test.describe('desktop 1440x900', () => {
  for (const c of PAGES) {
    test(c.name, async ({ page }) => {
      await open(page, c.path, c.signedIn ?? true)
      await c.ready(page)
      await capture(page, c.name)
    })
  }

  test('estimate-detail-failed', async ({ page }) => {
    await open(page, '/estimates/est-failed')
    await expect(page.getByText('This estimate failed')).toBeVisible()
    await capture(page, 'estimate-detail-failed')
  })

  test('collapsed-sidebar', async ({ page }) => {
    await open(page, '/')
    await expect(page.getByText(/cloud accounting software for SMEs/i).first()).toBeVisible()
    await page.getByRole('button', { name: 'Collapse sidebar' }).click()
    await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible()
    await capture(page, 'collapsed-sidebar')
  })
})

test.describe('mobile 390px', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('login', async ({ page }) => {
    await open(page, '/login', false)
    await expect(page.getByRole('heading', { name: /sign in to tamsquare/i })).toBeVisible()
    await capture(page, 'mobile-login')
  })

  test('estimate-list', async ({ page }) => {
    await open(page, '/')
    await expect(page.getByText(/cloud accounting software for SMEs/i).first()).toBeVisible()
    await capture(page, 'mobile-estimate-list')
  })
})

test.describe('styleguide (dev only)', () => {
  test('styleguide', async ({ page }) => {
    await open(page, '/_styleguide')
    await expect(page.getByRole('heading', { name: 'Style guide', level: 1 })).toBeVisible()
    // Contrast ratios are measured in an effect after the first paint; wait until none says "…".
    await expect(page.getByRole('cell', { name: 'Measuring' })).toHaveCount(0)
    await expect(page.getByRole('cell', { name: /^\d+\.\d\d:1$/ }).first()).toBeVisible()
    await capture(page, 'styleguide')
  })
})
