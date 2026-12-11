import { expect, test } from '@playwright/test'
import { readState, shot, signIn } from './helpers.ts'

test('confirm the proposed codes and wait for the estimate to finish', async ({ page }) => {
  const id = readState().estimateId
  expect(id).toBeTruthy()
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(`pageerror: ${e.message.slice(0, 200)}`))
  page.on('response', (r) => {
    if (r.url().includes('/api/') && r.status() >= 400 && !r.url().includes('/auth/')) {
      problems.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`)
    }
  })

  await signIn(page)
  await page.goto(`/estimates/${id}`)
  await expect(page.getByRole('heading', { name: 'Confirm industry codes' })).toBeVisible()
  await page.getByRole('button', { name: 'Confirm codes and continue' }).click()
  await expect(page.getByText('Codes confirmed. Calculating…')).toBeVisible()
  await shot(page, '06-after-confirm')

  // Watch the live timeline until a terminal state (SSE-driven; no manual reloads).
  const start = Date.now()
  let n = 0
  while (Date.now() - start < 35 * 60_000) {
    const text = await page.locator('main').innerText()
    if (/Completed|Failed|Needs confirmation/i.test(text.split('\n').slice(0, 12).join(' '))) break
    if (Date.now() - start > n * 90_000) { await shot(page, `07-running-${n}`); n++ }
    await page.waitForTimeout(5_000)
  }
  await page.waitForTimeout(2_000)
  await shot(page, '08-finished')
  const head = (await page.locator('main').innerText()).split('\n').slice(0, 14).join(' | ')
  console.log('HEAD', head)
  console.log('MINUTES', ((Date.now() - start) / 60000).toFixed(1))
  console.log('PROBLEMS', JSON.stringify(problems))
})
