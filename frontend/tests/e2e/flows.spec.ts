import { expect as baseExpect, test } from '@playwright/test'
import { mockApi } from './fixtures/mockApi.ts'

// UI reform Phase 6: the build-plan user flows, end to end against the stateful mock API
// (tests/e2e/fixtures/mockApi.ts, `writable: true`). Selectors use roles, labels and text only.

// The Vite dev server compiles each route on first visit, so allow a longer wait than the 5 s default.
const expect = baseExpect.configure({ timeout: 15_000 })
test.setTimeout(90_000)

test.describe('sign in', () => {
  test('a signed-out visitor signs in and lands on the estimate list', async ({ page }) => {
    const api = await mockApi(page, { signedIn: false, writable: true })
    await page.goto('/')
    await expect(page).toHaveURL(/\/login/)
    await expect(page.getByRole('heading', { name: /sign in to tamsquare/i })).toBeVisible()

    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByText('Enter a valid email address.')).toBeVisible()

    await page.getByLabel('Email').fill('analyst@example.com')
    await page.getByLabel('Password').fill('correct horse')
    await page.getByRole('button', { name: 'Sign in' }).click()

    await expect(page).toHaveURL(/\/$/)
    await expect(page.getByText(/cloud accounting software for SMEs/i).first()).toBeVisible()
    expect(api.requests.find((r) => r.path === '/auth/login')?.body).toEqual({
      email: 'analyst@example.com',
      password: 'correct horse',
    })
  })

  test('wrong credentials show one generic error and stay on the form', async ({ page }) => {
    await mockApi(page, { signedIn: false, writable: true })
    await page.goto('/login')
    await page.getByLabel('Email').fill('analyst@example.com')
    await page.getByLabel('Password').fill('wrong')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByRole('alert').filter({ hasText: 'Email or password is incorrect.' })).toBeVisible()
    await expect(page).toHaveURL(/\/login/)
  })
})

test.describe('create an estimate', () => {
  test('submits the question with an Idempotency-Key and opens the new estimate', async ({ page }) => {
    const api = await mockApi(page, { writable: true })
    await page.goto('/estimates/new')

    const send = page.getByRole('button', { name: 'Send', exact: true })
    await send.click()
    await expect(page.getByRole('alert').filter({ hasText: /./ }).first()).toBeVisible()

    const question = 'What is the market for cloud accounting software for SMEs in Germany?'
    await page.getByRole('textbox', { name: 'Question' }).fill(question)
    await page.getByLabel('Confidentiality').selectOption({ label: 'Confidential' })
    await send.click()

    await expect(page).toHaveURL(/\/estimates\/est-new$/)
    await expect(page.getByRole('heading', { name: question, level: 1 })).toBeVisible()

    const post = api.requests.find((r) => r.method === 'POST' && r.path === '/estimates')
    expect(post?.body).toEqual({ question, confidentiality: 'confidential' })
    expect(post?.headers['idempotency-key']).toMatch(/^[0-9a-f-]{36}$/)
    expect(post?.headers['x-csrftoken']).toBe('e2e')
  })

  test('an example chip fills the question box', async ({ page }) => {
    await mockApi(page, { writable: true })
    await page.goto('/estimates/new')
    await page.getByRole('button', { name: /veterinary practice-management software in India and the US/ }).click()
    await expect(page.getByRole('textbox', { name: 'Question' })).toHaveValue(/veterinary practice-management/)
  })
})

test.describe('confirm industry codes', () => {
  test('confirms the proposed codes and the estimate moves on', async ({ page }) => {
    const api = await mockApi(page, { writable: true })
    await page.goto('/estimates/est-awaiting')

    await expect(page.getByRole('heading', { name: 'Confirm industry codes' })).toBeVisible()
    await expect(page.getByText('C28.25').first()).toBeVisible()
    await expect(page.getByText('2 codes selected, 1 niche')).toBeVisible()

    // Drop one code and un-mark the niche flag on the other before confirming.
    await page.getByRole('button', { name: 'Remove 28.25.13.80' }).click()
    await expect(page.getByText('1 code selected, 1 niche')).toBeVisible()
    await page.getByRole('switch', { name: /Niche: C28\.25/ }).click()
    await expect(page.getByText('1 code selected')).toBeVisible()
    await expect(page.getByText('1 code selected, 1 niche')).toBeHidden()

    await page.getByRole('button', { name: 'Confirm codes and continue' }).click()

    await expect(page.getByText('Codes confirmed. Calculating…')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Confirm industry codes' })).toBeHidden()
    expect(api.requests.find((r) => r.path.endsWith('/code-mappings/confirm'))?.body).toEqual({
      mappings: [{ geography: 'FR', system: 'NACE', code: 'C28.25', is_niche: false }],
    })
  })
})

test.describe('edit an assumption', () => {
  test('edits an assumption on the Assumptions tab and saves it with If-Match', async ({ page }) => {
    const api = await mockApi(page, { writable: true })
    await page.goto('/estimates/est-completed?tab=assumptions')

    const card = page.getByRole('listitem').filter({ has: page.getByRole('heading', { name: 'Cloud adoption share' }) })
    await expect(card.getByText('35%', { exact: true })).toBeVisible()
    await card.getByRole('button', { name: 'Edit Cloud adoption share' }).click()

    // Validation first: base above high is rejected.
    await card.getByLabel('Base', { exact: true }).fill('60')
    await card.getByRole('button', { name: 'Save' }).click()
    await expect(card.getByText('High must be at least the base value')).toBeVisible()

    await card.getByLabel('Low', { exact: true }).fill('30')
    await card.getByLabel('Base', { exact: true }).fill('40')
    await card.getByLabel('High', { exact: true }).fill('55')
    await card.getByLabel('Rationale').fill('Updated after the new vendor survey.')
    await card.getByRole('button', { name: 'Save' }).click()

    await expect(page.getByText('Cloud adoption share updated. Results recalculated.')).toBeVisible()
    await expect(card.getByText('40%', { exact: true })).toBeVisible()
    await expect(card.getByText('Updated after the new vendor survey.')).toBeVisible()
    await expect(card.getByText('Edited', { exact: true })).toBeVisible()
    await expect(card.getByText('Version 3')).toBeVisible()

    const patch = api.requests.find((r) => r.method === 'PATCH')
    expect(patch?.path).toBe('/estimates/est-completed/assumptions/a1')
    expect(patch?.headers['if-match']).toBe('2')
    expect(patch?.body).toEqual({
      range: { low: '30', base: '40', high: '55' },
      rationale: 'Updated after the new vendor survey.',
    })
  })

  test('a key assumption on the Overview tab opens its editor', async ({ page }) => {
    await mockApi(page, { writable: true })
    await page.goto('/estimates/est-completed')
    await page.getByRole('button', { name: 'Average spend per SME' }).click()
    await expect(page.getByRole('tab', { name: 'Assumptions' })).toHaveAttribute('aria-selected', 'true')
    await expect(page.getByRole('button', { name: 'Edit Average spend per SME' })).toBeVisible()
  })
})

test.describe('export to Excel', () => {
  test('starts the export, shows it ready and offers a Download link', async ({ page }) => {
    const api = await mockApi(page, { writable: true })
    await page.goto('/estimates/est-completed')

    await page.getByRole('button', { name: 'Export' }).click()
    await page.getByRole('menuitem', { name: 'Excel workbook' }).click()

    const jobs = page.getByRole('list', { name: 'Export jobs' })
    await expect(jobs.getByText('Excel workbook', { exact: true })).toBeVisible()
    await expect(jobs.getByText('Ready', { exact: true })).toBeVisible()
    const download = jobs.getByRole('link', { name: /Download Excel workbook/ })
    await expect(download).toHaveAttribute('href', '/api/v1/exports/download/token-exp-1')

    const post = api.requests.find((r) => r.path.endsWith('/exports'))
    expect(post?.body).toEqual({ format: 'xlsx', revision: 2 })
    expect(post?.headers['idempotency-key']).toBeTruthy()
  })
})

test.describe('open a fact source', () => {
  test('a fact in the Report opens the drawer; Escape closes it and focus returns', async ({ page }) => {
    await mockApi(page, { writable: true })
    await page.goto('/estimates/est-completed')

    const trigger = page.getByRole('button', { name: '2.4M SMEs' })
    await trigger.click()

    const drawer = page.getByRole('dialog', { name: 'SMEs in Germany' })
    await expect(drawer).toBeVisible()
    await expect(drawer.getByText('Eurostat SBS')).toBeVisible()
    await expect(drawer.getByText('© European Union')).toBeVisible()
    await expect(drawer.getByText('CC BY 4.0', { exact: true })).toBeVisible()
    await expect(drawer.getByRole('link', { name: 'Download snapshot' })).toBeVisible()

    await page.keyboard.press('Escape')
    await expect(drawer).toBeHidden()
    await expect(trigger).toBeFocused()
  })

  test('a figure in the Sources tab opens the drawer; Escape returns focus to it', async ({ page }) => {
    await mockApi(page, { writable: true })
    await page.goto('/estimates/est-completed?tab=sources')

    const trigger = page.getByRole('button', { name: 'SMEs in Germany' })
    await expect(page.getByRole('cell', { name: 'Eurostat' })).toBeVisible()
    await trigger.click()

    const drawer = page.getByRole('dialog', { name: 'SMEs in Germany' })
    await expect(drawer.getByText(/^Enterprises by size class \(series/)).toBeVisible()

    await page.keyboard.press('Escape')
    await expect(drawer).toBeHidden()
    await expect(trigger).toBeFocused()
  })
})
