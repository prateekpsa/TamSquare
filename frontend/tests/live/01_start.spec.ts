import { expect, test } from '@playwright/test'
import { readState, shot, signIn, writeState } from './helpers.ts'

const QUESTION = 'What is the market size for bicycles in Germany in 2026, in EUR?'

test('sign in, see the list, start a real estimate', async ({ page }) => {
  const problems: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') problems.push(`console: ${m.text().slice(0, 200)}`) })
  page.on('pageerror', (e) => problems.push(`pageerror: ${e.message.slice(0, 200)}`))
  page.on('response', (r) => { if (r.url().includes('/api/') && r.status() >= 400) problems.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`) })

  await page.goto('/')
  await expect(page).toHaveURL(/\/login/)
  await shot(page, '01-login')
  await signIn(page)
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
  await shot(page, '02-list')

  await page.goto('/estimates/new')
  await shot(page, '03-new')
  await page.getByRole('textbox', { name: 'Question' }).fill(QUESTION)
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page).toHaveURL(/\/estimates\/[0-9a-f-]{36}/)
  const id = page.url().match(/estimates\/([0-9a-f-]{36})/)![1]
  writeState({ estimateId: id, question: QUESTION })
  await shot(page, '04-started')
  // Let the first steps run, then capture the live timeline.
  await page.waitForTimeout(20_000)
  await shot(page, '05-timeline')
  console.log('estimate', id)
  console.log('PROBLEMS', JSON.stringify(problems, null, 1))
  expect(readState().estimateId).toBe(id)
})
