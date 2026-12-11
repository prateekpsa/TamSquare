import { expect, test, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

// Captures the screenshots used in docs/walkthrough.md from the real, running stack.
// Read-only: it opens pages, tabs, drawers and menus but saves nothing.
//
//   $env:WT_EMAIL = "<admin email>"; $env:WT_PASSWORD = "<password>"
//   $env:DOC_ESTIMATE_ID = "<completed estimate id>"        # the sample estimate
//   $env:DOC_AWAITING_ID = "<awaiting_confirmation id>"      # optional, for the code screen
//   $env:WT_SHOTS = "../docs/images/walkthrough"
//   npx playwright test -c playwright.live.config.ts tests/live/docs_screenshots.spec.ts

const OUT = process.env.WT_SHOTS ?? 'test-results-live/doc-shots'
const results: string[] = []

async function snap(page: Page, name: string, full = false): Promise<void> {
  fs.mkdirSync(OUT, { recursive: true })
  await page.waitForTimeout(600)
  if (!full) {
    await page.screenshot({ path: path.join(OUT, `${name}.png`) })
    return
  }
  // A full-page capture repeats the sticky header mid-page; grow the viewport to the page height instead.
  const size = page.viewportSize() ?? { width: 1440, height: 900 }
  const height = await page.evaluate(() => document.documentElement.scrollHeight)
  await page.setViewportSize({ width: size.width, height: Math.min(Math.max(height, size.height), 6000) })
  await page.waitForTimeout(400)
  await page.screenshot({ path: path.join(OUT, `${name}.png`) })
  await page.setViewportSize(size)
}

async function step(name: string, fn: () => Promise<void>): Promise<void> {
  try {
    await fn()
    results.push(`PASS ${name}`)
  } catch (e) {
    results.push(`FAIL ${name}: ${String((e as Error).message).split('\n')[0].slice(0, 200)}`)
  }
}

test('documentation screenshots', async ({ page }) => {
  const id = process.env.DOC_ESTIMATE_ID ?? ''
  const awaiting = process.env.DOC_AWAITING_ID ?? ''

  await step('login page', async () => {
    await page.goto('/login')
    await expect(page.getByLabel('Email')).toBeVisible()
    await snap(page, '01-sign-in')
  })

  await page.getByLabel('Email').fill(process.env.WT_EMAIL ?? '')
  await page.getByLabel('Password').fill(process.env.WT_PASSWORD ?? '')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).not.toHaveURL(/\/login/)

  await step('estimate list', async () => {
    await page.goto('/')
    await expect(page.getByRole('row').nth(1)).toBeVisible()
    await snap(page, '02-estimate-list')
  })

  await step('new estimate form', async () => {
    await page.goto('/estimates/new')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await snap(page, '03-new-estimate')
  })

  if (awaiting) {
    await step('code confirmation', async () => {
      await page.goto(`/estimates/${awaiting}`)
      await expect(page.getByText(/confirm/i).first()).toBeVisible()
      await snap(page, '04-confirm-codes', true)
    })
  }

  await page.goto(`/estimates/${id}`)
  await expect(page.getByRole('tab', { name: 'Overview' })).toBeVisible()

  await step('overview (top)', async () => {
    await page.waitForLoadState('networkidle')
    await snap(page, '05-overview')
  })

  await step('overview (full page)', async () => {
    await snap(page, '06-overview-full', true)
  })

  // Figures in the report that link to facts (comma-separated button text), e.g. "69.5M,GBP 43.1B".
  const factFigures = (process.env.DOC_FACT_FIGURES ?? '').split(',').filter(Boolean)
  for (const [i, figure] of factFigures.entries()) {
    await step(`fact drawer ${figure}`, async () => {
      const link = page.locator('section[aria-labelledby="narrative-h"]').getByRole('button', { name: figure }).first()
      await link.scrollIntoViewIfNeeded()
      await link.click()
      const dlg = page.getByRole('dialog')
      await expect(dlg).toBeVisible()
      await snap(page, `07${'abcdef'[i]}-fact-drawer`)
      await page.keyboard.press('Escape')
      await expect(dlg).toBeHidden()
    })
  }

  await step('calculation tree', async () => {
    await page.getByRole('tab', { name: 'Calculation' }).click()
    const expand = page.getByRole('button', { name: 'Expand all' })
    if (await expand.isVisible().catch(() => false)) await expand.click()
    await snap(page, '08-calculation', true)
  })

  await step('assumptions', async () => {
    await page.getByRole('tab', { name: 'Assumptions' }).click()
    await snap(page, '09-assumptions', true)
  })

  await step('sources tab', async () => {
    await page.getByRole('tab', { name: 'Sources' }).click()
    await snap(page, '10-estimate-sources', true)
  })

  await step('activity tab', async () => {
    await page.getByRole('tab', { name: 'Activity' }).click()
    await snap(page, '11-activity', true)
  })

  await step('export menu', async () => {
    await page.getByRole('tab', { name: 'Overview' }).click()
    await page.getByRole('button', { name: /^Export/ }).first().click()
    await snap(page, '12-export-menu')
    await page.keyboard.press('Escape')
  })

  await step('sources catalogue', async () => {
    await page.goto('/sources')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await page.waitForLoadState('networkidle')
    await snap(page, '13-source-catalogue', true)
  })

  await step('admin audit', async () => {
    await page.goto('/admin/audit')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await page.waitForLoadState('networkidle')
    await snap(page, '15-audit-log')
  })

  console.log('\n' + results.join('\n'))
})
