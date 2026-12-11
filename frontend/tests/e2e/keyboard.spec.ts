import { expect, test, type Locator, type Page } from '@playwright/test'
import { mockApi } from './fixtures/mockApi.ts'

// Phase 6 keyboard pass, automated. Everything after page load is driven with
// page.keyboard only; focus is asserted with toBeFocused().

// The shared dev server compiles lazy route chunks on first hit, so allow extra time.
test.setTimeout(60_000)

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

/** Press Tab (or Shift+Tab) until `target` has focus; fails if it is not reached within `max` presses. */
async function tabTo(page: Page, target: Locator, { max = 40, reverse = false } = {}) {
  for (let i = 0; i < max; i++) {
    if (await target.evaluate((el) => el === document.activeElement).catch(() => false)) return
    await page.keyboard.press(reverse ? 'Shift+Tab' : 'Tab')
  }
  await expect(target).toBeFocused()
}

/** Is the focused element inside `container`? */
const focusWithin = (container: Locator) =>
  container.evaluate((el) => el.contains(document.activeElement))

// The dev server compiles lazy route chunks on first hit, so the first wait is generous.
const ready = (page: Page) => expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20_000 })

async function openCompleted(page: Page, tab?: string) {
  await page.goto(`/estimates/est-completed${tab ? `?tab=${tab}` : ''}`)
  await ready(page)
}

test.describe('skip link and sidebar', () => {
  test('first Tab focuses the skip link; activating it moves focus to main', async ({ page }) => {
    await page.goto('/')
    await ready(page)
    await page.keyboard.press('Tab')
    const skip = page.getByRole('link', { name: 'Skip to content' })
    await expect(skip).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('main')).toBeFocused()
  })

  test('Tab reaches the nav links in order', async ({ page }) => {
    await page.goto('/')
    await ready(page)
    const nav = page.getByRole('navigation', { name: 'Main' })
    const names = ['Estimates', 'New estimate', 'Sources', 'Audit']
    for (const name of names) await tabTo(page, nav.getByRole('link', { name, exact: true }))
    await expect(nav.getByRole('button', { name: 'Collapse sidebar' })).toBeVisible()
    await page.keyboard.press('Tab')
    await expect(nav.getByRole('button', { name: 'Collapse sidebar' })).toBeFocused()
  })

  test('collapse toggle works with Enter and Space; collapsed links keep their names', async ({ page }) => {
    await page.goto('/')
    const nav = page.getByRole('navigation', { name: 'Main' })
    await tabTo(page, nav.getByRole('button', { name: 'Collapse sidebar' }))

    await page.keyboard.press('Enter')
    const expand = nav.getByRole('button', { name: 'Expand sidebar' })
    await expect(expand).toBeFocused()
    await expect(expand).toHaveAttribute('aria-expanded', 'false')
    for (const name of ['Estimates', 'New estimate', 'Sources', 'Audit'])
      await expect(nav.getByRole('link', { name, exact: true })).toBeVisible()

    await page.keyboard.press('Space')
    const collapse = nav.getByRole('button', { name: 'Collapse sidebar' })
    await expect(collapse).toBeFocused()
    await expect(collapse).toHaveAttribute('aria-expanded', 'true')

    // Collapsed again, then a nav link shows its tooltip when focused by keyboard.
    await page.keyboard.press('Enter')
    await expect(expand).toBeFocused()
    await page.keyboard.press('Shift+Tab')
    await expect(nav.getByRole('link', { name: 'Audit', exact: true })).toBeFocused()
    await expect(page.getByRole('tooltip').first()).toBeVisible()
  })
})

test.describe('menus', () => {
  for (const key of ['Enter', 'Space', 'ArrowDown']) {
    test(`user menu opens with ${key}, Escape closes and returns focus`, async ({ page }) => {
      await page.goto('/')
      const trigger = page.getByRole('button', { name: /Asha Analyst/ })
      await tabTo(page, trigger)
      await page.keyboard.press(key)
      const menu = page.getByRole('menu')
      await expect(menu).toBeVisible()
      await expect(page.getByRole('menuitem', { name: 'Sign out' })).toBeFocused()
      await page.keyboard.press('Escape')
      await expect(menu).toBeHidden()
      await expect(trigger).toBeFocused()
    })
  }

  test('export menu: arrows move between items, Escape returns focus to the trigger', async ({ page }) => {
    await openCompleted(page)
    const trigger = page.getByRole('button', { name: 'Export' })
    await tabTo(page, trigger)
    await page.keyboard.press('Enter')
    const items = page.getByRole('menuitem')
    await expect(items).toHaveCount(3)
    await expect(items.nth(0)).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await expect(items.nth(1)).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await expect(items.nth(2)).toBeFocused()
    await page.keyboard.press('ArrowUp')
    await expect(items.nth(1)).toBeFocused()
    await page.keyboard.press('End')
    await expect(items.nth(2)).toBeFocused()
    await page.keyboard.press('Home')
    await expect(items.nth(0)).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('menu')).toBeHidden()
    await expect(trigger).toBeFocused()

    // ArrowDown and Space also open it.
    await page.keyboard.press('ArrowDown')
    await expect(page.getByRole('menu')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(trigger).toBeFocused()
    await page.keyboard.press('Space')
    await expect(page.getByRole('menu')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(trigger).toBeFocused()
  })
})

test.describe('tabs', () => {
  test('arrow keys, Home and End move between tabs and change the panel and ?tab=', async ({ page }) => {
    await openCompleted(page)
    const tab = (name: string) => page.getByRole('tab', { name })
    await tabTo(page, tab('Overview'))
    await expect(tab('Overview')).toHaveAttribute('aria-selected', 'true')

    await page.keyboard.press('ArrowRight')
    await expect(tab('Calculation')).toBeFocused()
    await expect(tab('Calculation')).toHaveAttribute('aria-selected', 'true')
    await expect(page).toHaveURL(/[?&]tab=calculation/)
    await expect(page.getByRole('heading', { name: 'How it was calculated' })).toBeVisible()

    await page.keyboard.press('End')
    await expect(tab('Activity')).toBeFocused()
    await expect(page).toHaveURL(/[?&]tab=activity/)
    await expect(page.getByRole('tabpanel')).toBeVisible()

    await page.keyboard.press('ArrowRight') // wraps to the first
    await expect(tab('Overview')).toBeFocused()
    await expect(page).toHaveURL(/[?&]tab=overview/)

    await page.keyboard.press('ArrowLeft') // wraps to the last
    await expect(tab('Activity')).toBeFocused()
    // Let the router commit the new tab before the next key: Radix compares against the controlled value.
    await expect(page).toHaveURL(/[?&]tab=activity/)
    await expect(tab('Activity')).toHaveAttribute('aria-selected', 'true')

    await page.keyboard.press('Home')
    await expect(tab('Overview')).toBeFocused()
    await expect(tab('Overview')).toHaveAttribute('aria-selected', 'true')
    await expect(page).toHaveURL(/[?&]tab=overview/)

    // Only the selected tab is in the tab order; Tab moves into its panel.
    await page.keyboard.press('Tab')
    await expect(page.getByRole('tabpanel', { name: 'Overview' })).toBeFocused()
  })
})

test.describe('method tree', () => {
  test('disclosure buttons toggle with Enter and Space; fact and assumption links are reachable', async ({ page }) => {
    await openCompleted(page, 'calculation')
    const root = page.getByRole('button', { name: 'TAM (bottom-up)' })
    await expect(root).toHaveAttribute('aria-expanded', 'true')
    const fact = page.getByRole('button', { name: 'SMEs in Germany' })
    const assumption = page.getByRole('button', { name: 'Cloud adoption share' })
    await expect(fact).toBeVisible()

    await tabTo(page, root)
    await page.keyboard.press('Enter')
    await expect(root).toHaveAttribute('aria-expanded', 'false')
    await expect(root).toBeFocused()
    await expect(fact).toBeHidden()
    await page.keyboard.press('Space')
    await expect(root).toHaveAttribute('aria-expanded', 'true')
    await expect(fact).toBeVisible()

    // Tab order inside the tree: disclosure, then the fact link, then the assumption links.
    await page.keyboard.press('Tab')
    await expect(fact).toBeFocused()
    await tabTo(page, assumption, { max: 4 })
    await expect(assumption).toBeFocused()
  })

  test('an assumption link jumps to the Assumptions tab and focuses the assumption', async ({ page }) => {
    await openCompleted(page, 'calculation')
    await tabTo(page, page.getByRole('button', { name: 'Cloud adoption share' }))
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/[?&]tab=assumptions/)
    await expect(page.locator('#assumption-a1')).toBeFocused()
  })
})

test.describe('fact drawer', () => {
  test('opens from a method-tree link, traps focus, Escape closes and returns focus to the trigger', async ({ page }) => {
    await openCompleted(page, 'calculation')
    const trigger = page.getByRole('button', { name: 'SMEs in Germany' })
    await tabTo(page, trigger)
    await page.keyboard.press('Enter')

    const drawer = page.getByRole('dialog')
    await expect(drawer).toBeVisible()
    await expect(page.getByText('Eurostat SBS').first()).toBeVisible() // loaded
    expect(await focusWithin(drawer)).toBe(true)

    // Tab stays inside the drawer, both directions, past one full cycle.
    for (let i = 0; i < 8; i++) {
      await page.keyboard.press('Tab')
      expect(await focusWithin(drawer)).toBe(true)
    }
    for (let i = 0; i < 8; i++) {
      await page.keyboard.press('Shift+Tab')
      expect(await focusWithin(drawer)).toBe(true)
    }

    await page.keyboard.press('Escape')
    await expect(drawer).toBeHidden()
    await expect(trigger).toBeFocused()
  })

  test('opens from a narrative figure on the Overview tab and returns focus there', async ({ page }) => {
    await openCompleted(page)
    const trigger = page.getByRole('button', { name: '2.4M SMEs' })
    await tabTo(page, trigger)
    await page.keyboard.press('Space')
    const drawer = page.getByRole('dialog')
    await expect(drawer).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(drawer).toBeHidden()
    await expect(trigger).toBeFocused()
  })

  test('the Close button closes with Enter and focus returns to the trigger', async ({ page }) => {
    await openCompleted(page, 'calculation')
    const trigger = page.getByRole('button', { name: 'SMEs in Germany' })
    await tabTo(page, trigger)
    await page.keyboard.press('Enter')
    const drawer = page.getByRole('dialog')
    await expect(drawer).toBeVisible()
    await tabTo(page, drawer.getByRole('button', { name: 'Close' }), { max: 10 })
    await page.keyboard.press('Enter')
    await expect(drawer).toBeHidden()
    await expect(trigger).toBeFocused()
  })
})

test.describe('dialogs and popovers', () => {
  test('Cancel-estimate dialog traps focus, Escape closes and returns focus to the trigger', async ({ page }) => {
    await page.goto('/estimates/est-awaiting')
    await ready(page)
    const trigger = page.getByRole('button', { name: 'Cancel estimate' })
    await tabTo(page, trigger)
    await page.keyboard.press('Enter')

    const dialog = page.getByRole('alertdialog', { name: 'Cancel this estimate?' })
    await expect(dialog).toBeVisible()
    const keep = dialog.getByRole('button', { name: 'Keep running' })
    const confirm = dialog.getByRole('button', { name: 'Cancel estimate' })
    await expect(keep).toBeFocused() // AlertDialog starts on the safe action

    await page.keyboard.press('Tab')
    await expect(confirm).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(keep).toBeFocused() // wraps, never reaches the page behind
    await page.keyboard.press('Shift+Tab')
    await expect(confirm).toBeFocused()

    await page.keyboard.press('Escape')
    await expect(dialog).toBeHidden()
    await expect(trigger).toBeFocused()
  })

  test('Keep running closes the dialog and returns focus to the trigger', async ({ page }) => {
    await page.goto('/estimates/est-awaiting')
    await ready(page)
    const trigger = page.getByRole('button', { name: 'Cancel estimate' })
    await tabTo(page, trigger)
    await page.keyboard.press('Space')
    const dialog = page.getByRole('alertdialog')
    await expect(dialog).toBeVisible()
    await page.keyboard.press('Enter') // focus starts on "Keep running"
    await expect(dialog).toBeHidden()
    await expect(trigger).toBeFocused()
  })

  test('code search combobox: type, ArrowDown, Enter adds a code, Escape closes the list', async ({ page }) => {
    await page.route('**/api/v1/taxonomy/codes/search*', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          results: [
            { system: 'NACE', code: 'C28.11', title: 'Manufacture of engines and turbines' },
            { system: 'NACE', code: 'C28.12', title: 'Manufacture of fluid power equipment' },
          ],
        }),
      }),
    )
    await page.goto('/estimates/est-awaiting')
    await ready(page)
    const combo = page.getByRole('combobox', { name: 'Search industry codes' })
    await expect(combo).toBeVisible()
    await tabTo(page, combo)
    await page.keyboard.type('engine')

    const listbox = page.getByRole('listbox', { name: 'Search results' })
    await expect(listbox).toBeVisible()
    await expect(combo).toBeFocused() // focus stays in the input
    const options = listbox.getByRole('option')
    await expect(options).toHaveCount(2)

    await page.keyboard.press('ArrowDown')
    await expect(options.nth(0)).toHaveAttribute('aria-selected', 'true')
    await page.keyboard.press('ArrowDown')
    await expect(options.nth(1)).toHaveAttribute('aria-selected', 'true')
    await page.keyboard.press('ArrowUp')
    await expect(options.nth(0)).toHaveAttribute('aria-selected', 'true')

    await page.keyboard.press('Enter')
    await expect(page.getByRole('cell', { name: 'C28.11', exact: true })).toBeVisible()
    await expect(page.getByText('3 codes selected')).toBeVisible()
    await expect(combo).toBeFocused()

    await page.keyboard.press('Escape')
    await expect(listbox).toBeHidden()
    await expect(combo).toBeFocused()
    await expect(combo).toHaveAttribute('aria-expanded', 'false')
  })
})

test.describe('mobile navigation', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('Open menu opens the left drawer, traps focus, Escape closes and returns focus', async ({ page }) => {
    await page.goto('/')
    await ready(page)
    const open = page.getByRole('button', { name: 'Open menu' })
    await tabTo(page, open)
    await page.keyboard.press('Enter')

    const drawer = page.getByRole('dialog', { name: 'Menu' })
    await expect(drawer).toBeVisible()
    expect(await focusWithin(drawer)).toBe(true)

    for (let i = 0; i < 10; i++) {
      await page.keyboard.press('Tab')
      expect(await focusWithin(drawer)).toBe(true)
    }
    for (let i = 0; i < 10; i++) {
      await page.keyboard.press('Shift+Tab')
      expect(await focusWithin(drawer)).toBe(true)
    }
    await tabTo(page, drawer.getByRole('link', { name: 'Sources' }), { max: 10 })

    await page.keyboard.press('Escape')
    await expect(drawer).toBeHidden()
    await expect(open).toBeFocused()
  })

  test('choosing a link with Enter navigates and closes the drawer', async ({ page }) => {
    await page.goto('/')
    await ready(page)
    await tabTo(page, page.getByRole('button', { name: 'Open menu' }))
    await page.keyboard.press('Space')
    const drawer = page.getByRole('dialog', { name: 'Menu' })
    await expect(drawer).toBeVisible()
    await tabTo(page, drawer.getByRole('link', { name: 'Sources' }), { max: 10 })
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/sources$/)
    await expect(drawer).toBeHidden()
  })
})

test.describe('new estimate form', () => {
  test('Shift+Enter inserts a newline; Enter on empty input shows an error and does not navigate', async ({ page }) => {
    await page.goto('/estimates/new')
    await ready(page)
    const question = page.getByRole('textbox', { name: 'Question' })
    await expect(question).toBeVisible()
    await tabTo(page, question)

    // Invalid (empty): Enter validates in place.
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alert').filter({ hasText: /\S/ }).first()).toBeVisible()
    await expect(page).toHaveURL(/\/estimates\/new$/)
    await expect(question).toHaveValue('')
    await expect(question).toBeFocused()

    await page.keyboard.type('Market for heat pumps')
    await page.keyboard.press('Shift+Enter')
    await page.keyboard.type('in France, 2026')
    await expect(question).toHaveValue('Market for heat pumps\nin France, 2026')
    await expect(page).toHaveURL(/\/estimates\/new$/)
  })

  test('Enter submits a valid question (POST is attempted)', async ({ page }) => {
    let posted = false
    await page.route('**/api/v1/estimates', (route) => {
      if (route.request().method() === 'POST') {
        posted = true
        return route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({ id: 'est-completed' }),
        })
      }
      return route.fallback()
    })
    await page.goto('/estimates/new')
    await ready(page)
    const question = page.getByRole('textbox', { name: 'Question' })
    await tabTo(page, question)
    await page.keyboard.type('What is the market for industrial heat pumps in France in 2026?')
    await page.keyboard.press('Enter')
    await expect.poll(() => posted).toBe(true)
    await expect(page).toHaveURL(/\/estimates\/est-completed$/)
  })
})
