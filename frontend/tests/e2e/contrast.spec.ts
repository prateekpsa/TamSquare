import { test } from '@playwright/test'
import { mockApi } from './fixtures/mockApi.ts'
import { expect } from './fixtures/pages.ts'

// UI reform Phase 6: the styleguide measures every text and non-text colour pair the kit
// uses, in the browser, from the live theme tokens, and marks each row Pass or Fail.
// This spec fails if any pair fails or is still unmeasured, so a theme.css edit that drops
// below WCAG AA cannot land unnoticed.

test.setTimeout(60_000)

test('every contrast pair on the styleguide passes', async ({ page }) => {
  await mockApi(page)
  await page.goto('/_styleguide')

  const table = page.getByRole('table', { name: /WCAG 2\.x contrast/ })
  await expect(table).toBeVisible()
  const rows = table.getByRole('row').filter({ has: page.getByRole('cell') })

  // Ratios are computed in an effect once the swatches have painted.
  await expect(table.getByRole('cell', { name: 'Measuring' })).toHaveCount(0)
  const total = await rows.count()
  expect(total).toBeGreaterThanOrEqual(25)

  await expect(table.getByRole('cell', { name: 'Pass', exact: true })).toHaveCount(total)
  await expect(table.getByRole('cell', { name: 'Fail', exact: true })).toHaveCount(0)

  // Belt and braces: re-derive pass/fail from the printed numbers, and report failing rows by name.
  const cells = await rows.evaluateAll((trs) => trs.map((tr) => Array.from(tr.querySelectorAll('td'), (td) => td.textContent?.trim() ?? '')))
  const failing = cells
    .filter(([, , , ratio, needed]) => parseFloat(ratio) < parseFloat(needed))
    .map(([use, fg, bg, ratio, needed]) => `${use}: ${fg} on ${bg} is ${ratio}, needs ${needed}`)
  expect(failing).toEqual([])
})
