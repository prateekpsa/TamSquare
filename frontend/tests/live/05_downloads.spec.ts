import { expect, test } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { SHOTS, readState, signIn } from './helpers.ts'

for (const [label, menu, rowRe] of [['excel', /excel/i, /Excel workbook/i], ['prov', /provenance|lineage|prov/i, /Provenance JSON/i]] as const) {
  test(`download ${label} through the UI`, async ({ page }) => {
    await signIn(page)
    await page.goto(`/estimates/${readState().estimateId}`)
    await page.getByRole('button', { name: 'Export' }).click()
    await page.getByRole('menuitem', { name: menu }).first().click()
    const dlBtn = page.getByRole('link', { name: /Download/ }).first()
    await expect(dlBtn).toBeVisible({ timeout: 60_000 })
    const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 30_000 }), dlBtn.click()])
    const out = path.join(SHOTS, dl.suggestedFilename())
    await dl.saveAs(out)
    console.log(`${label}: ${dl.suggestedFilename()} ${fs.statSync(out).size} bytes`)
    void rowRe
  })
}
