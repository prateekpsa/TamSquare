import { expect, test } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { SHOTS, readState, shot, signIn } from './helpers.ts'

test('export Excel, lineage JSON and PDF through the UI', async ({ page }) => {
  const id = readState().estimateId
  await signIn(page)
  await page.goto(`/estimates/${id}`)
  const log: string[] = []
  for (const [label, re, row] of [
    ['excel', /excel|xlsx/i, /Excel workbook/i],
    ['prov', /lineage|prov/i, /lineage|PROV/i],
    ['pdf', /pdf/i, /PDF/i],
  ] as const) {
    await page.getByRole('button', { name: 'Export' }).click()
    await page.getByRole('menuitem', { name: re }).first().click()
    const line = page.getByText(row).first()
    await expect(line).toBeVisible({ timeout: 30_000 })
    // Wait for ready / failed.
    await page.waitForFunction(
      (r) => /ready|failed|unavailable|error/i.test(document.body.innerText.split('\n').filter((l) => new RegExp(r, 'i').test(l)).join(' ')),
      row.source, { timeout: 120_000 }).catch(() => {})
    await shot(page, `20-export-${label}`)
    const dlBtn = page.getByRole('button', { name: /^Download/ }).first()
    if (label !== 'pdf' && (await dlBtn.isVisible().catch(() => false))) {
      const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 30_000 }), dlBtn.click()])
      const out = path.join(SHOTS, dl.suggestedFilename())
      await dl.saveAs(out)
      log.push(`${label}: ${dl.suggestedFilename()} ${fs.statSync(out).size} bytes`)
    } else {
      const area = (await page.locator('main').innerText()).split('\n').filter((l) => new RegExp(row.source, 'i').test(l)).join(' | ')
      log.push(`${label}: no download button. Status line: ${area || '(none)'}`)
      const alerts = (await page.getByRole('alert').allInnerTexts()).join(' | ')
      if (alerts) log.push(`${label}: alert: ${alerts}`)
    }
  }
  console.log('\n' + log.join('\n'))
})
