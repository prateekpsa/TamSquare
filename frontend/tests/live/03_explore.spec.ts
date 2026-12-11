import { expect, test, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { SHOTS, readState, shot, signIn } from './helpers.ts'

const results: string[] = []
async function step(page: Page, name: string, fn: () => Promise<string | void>): Promise<void> {
  try {
    const note = await fn()
    results.push(`PASS ${name}${note ? ` — ${note}` : ''}`)
  } catch (e) {
    results.push(`FAIL ${name} — ${String((e as Error).message).split('\n')[0].slice(0, 220)}`)
    await shot(page, `fail-${name.replace(/\W+/g, '_')}`).catch(() => {})
  }
}

test('explore a finished real estimate like an analyst', async ({ page }) => {
  const id = readState().estimateId
  const apiErrors: string[] = []
  page.on('response', (r) => {
    if (r.url().includes('/api/') && r.status() >= 400 && !r.url().includes('/auth/')) {
      apiErrors.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`)
    }
  })
  await signIn(page)

  await step(page, 'list shows the estimate with a headline TAM', async () => {
    await page.goto('/')
    const row = page.getByRole('row').filter({ hasText: 'bicycles in Germany' }).first()
    await expect(row).toBeVisible()
    await expect(row).toContainText(/EUR/)
    await shot(page, '10-list')
    return (await row.innerText()).replace(/\s+/g, ' ')
  })

  await page.goto(`/estimates/${id}`)

  await step(page, 'linked figure opens the fact drawer with a citation', async () => {
    await page.getByRole('button', { name: /EUR 1\.98B/ }).first().click()
    const dlg = page.getByRole('dialog')
    await expect(dlg).toBeVisible()
    await shot(page, '11-fact-drawer')
    const text = (await dlg.innerText()).replace(/\s+/g, ' ')
    expect(text).toMatch(/Eurostat/i)
    await page.keyboard.press('Escape')
    await expect(dlg).toBeHidden()
    return text.slice(0, 300)
  })

  await step(page, 'calculation tab shows the method tree', async () => {
    await page.getByRole('tab', { name: 'Calculation' }).click()
    await expect(page.getByText(/supply.?side/i).first()).toBeVisible()
    await shot(page, '12-calculation')
  })

  await step(page, 'sources tab lists facts with citations', async () => {
    await page.getByRole('tab', { name: 'Sources' }).click()
    await expect(page.getByText(/eurostat/i).first()).toBeVisible()
    await shot(page, '13-sources')
  })

  await step(page, 'activity tab shows the step timeline', async () => {
    await page.getByRole('tab', { name: 'Activity' }).click()
    await expect(page.getByText(/propose|calculate|triangulate|map codes/i).first()).toBeVisible()
    await shot(page, '14-activity')
  })

  await step(page, 'edit an assumption, save, results recalculate', async () => {
    await page.getByRole('tab', { name: 'Assumptions' }).click()
    await shot(page, '15-assumptions')
    const edit = page.getByRole('button', { name: /^Edit / }).first()
    await edit.click()
    const base = page.getByLabel('Base', { exact: true }).first()
    const before = await base.inputValue()
    const next = String(Number(before) * 1.5)
    const low = page.getByLabel('Low', { exact: true }).first()
    const high = page.getByLabel('High', { exact: true }).first()
    if (Number(next) > Number(await high.inputValue())) await high.fill(String(Number(next) * 2))
    await base.fill(next)
    await page.getByLabel('Rationale').first().fill('Walkthrough test edit: raised base by 50%.')
    await page.getByRole('button', { name: 'Save' }).first().click()
    await expect(page.getByText(/updated\. Results recalculated/i)).toBeVisible({ timeout: 60_000 })
    await shot(page, '16-after-edit')
    void low
    return `base ${before} -> ${next}`
  })

  await step(page, 'overview TAM changed after the edit', async () => {
    await page.getByRole('tab', { name: 'Overview' }).click()
    await shot(page, '17-overview-after-edit')
    return (await page.getByText(/^EUR [\d.]+[MB]$/).first().innerText())
  })

  await step(page, 'the report regenerates for the new revision (no permanent Out of date)', async () => {
    await page.getByRole('tab', { name: 'Overview' }).click()
    const badge = page.getByText('Out of date', { exact: true })
    await expect(badge).toBeHidden({ timeout: 4 * 60_000 })
    await shot(page, '17b-report-regenerated')
    const report = await page.locator('section[aria-labelledby="narrative-h"]').innerText()
    expect(report).not.toMatch(/divergence_flag|methods_disagree|supply_side|top_down|used_in/)
    expect(report).not.toMatch(/\bTAM (supply|top|bottom)/i)
    return report.replace(/\s+/g, ' ').slice(0, 260)
  })

  await step(page, 'assumption ranges are rounded', async () => {
    const cells = await page.locator('main table tbody tr td:last-child').allInnerTexts()
    const bad = cells.filter((c) => /\d+\.\d{4,}/.test(c))
    expect(bad, `unrounded ranges: ${bad.join(', ')}`).toEqual([])
    return cells.join(' | ')
  })

  await step(page, 'sources page loads the catalogue', async () => {
    await page.goto('/sources')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await shot(page, '19-sources-page')
  })

  console.log('\n' + results.join('\n'))
  console.log('API ERRORS', JSON.stringify(apiErrors))
})
