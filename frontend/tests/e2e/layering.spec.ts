import { expect, test, type Locator, type Page } from '@playwright/test'
import { mockApi } from './fixtures/mockApi.ts'
import { settle } from './fixtures/pages.ts'

// Regression: menus used to open BEHIND the sticky tab strip and the top bar, because the dropdown
// layer sat below the sticky layers. Assert with elementFromPoint, which is what a user's eye and
// pointer actually get: every probed point of an open menu must hit the menu itself.

test.setTimeout(60_000)

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

/**
 * Samples a grid of points over the whole menu (edges included: the old bug hid its top 2px under the
 * top bar, and the middle under the sticky tab strip) and returns the points where something other
 * than the menu is on top. Empty means the menu is fully visible.
 */
async function coveredPoints(menu: Locator) {
  return menu.evaluate((el) => {
    const r = el.getBoundingClientRect()
    const covered: string[] = []
    // A modal Radix menu sets pointer-events:none on <body>, and hit-testing skips such elements: the very
    // bar that visually covers the menu would be invisible to elementFromPoint. Lift it while probing.
    const body = document.body
    const saved = body.style.pointerEvents
    body.style.pointerEvents = 'auto'
    // Columns 1..7 of 8 (not the first and last): the menu's rounded corners would read as "not the menu".
    for (let i = 1; i <= 7; i++) {
      for (let j = 0; j <= 12; j++) {
        // Inset by 1px so the sample sits inside the menu, not on its border.
        const x = r.left + 1 + ((r.width - 2) * i) / 8
        const y = r.top + 1 + ((r.height - 2) * j) / 12
        const hit = document.elementFromPoint(x, y)
        if (!el.contains(hit)) covered.push(`${Math.round(x)},${Math.round(y)} -> ${hit?.tagName}.${String((hit as HTMLElement | null)?.className).slice(0, 40)}`)
      }
    }
    body.style.pointerEvents = saved
    return covered
  })
}

async function openUserMenu(page: Page) {
  await page.getByRole('button', { name: 'Asha Analyst' }).click()
  const menu = page.getByRole('menu')
  await expect(menu).toBeVisible()
  // Let the fade-in finish so geometry is final.
  await settle(page)
  return menu
}

test.describe('open menus stack above sticky bars', () => {
  test('user menu on the estimate page, unscrolled and scrolled under the sticky tab strip', async ({ page }) => {
    await page.goto('/estimates/est-completed?tab=overview')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20_000 })

    let menu = await openUserMenu(page)
    expect(await coveredPoints(menu)).toEqual([])
    await page.keyboard.press('Escape')

    // Scroll until the tab strip is stuck right under the top bar, where the menu opens.
    await page.mouse.wheel(0, 600)
    await page.waitForTimeout(150)
    menu = await openUserMenu(page)
    expect(await coveredPoints(menu)).toEqual([])
    await expect(menu.getByRole('menuitem', { name: 'Sign out' })).toBeVisible()
  })

  test('user menu stays fully on screen on a short viewport', async ({ page }) => {
    await page.setViewportSize({ width: 1024, height: 360 })
    await page.goto('/estimates/est-completed?tab=overview')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20_000 })
    const menu = await openUserMenu(page)
    const box = await menu.boundingBox()
    expect(box).not.toBeNull()
    expect(box!.y + box!.height).toBeLessThanOrEqual(360)
  })

  test('user menu header shows name, email and roles on separate, spaced lines', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20_000 })
    const menu = await openUserMenu(page)
    const name = menu.getByText('Asha Analyst', { exact: true })
    const email = menu.getByText(/@/)
    const roles = menu.getByText('Analyst', { exact: true })
    const [n, e, r] = await Promise.all([name.boundingBox(), email.boundingBox(), roles.boundingBox()])
    expect(n && e && r).toBeTruthy()
    // Each line starts below the previous one with a visible gap (not touching), and none overlap.
    expect(e!.y).toBeGreaterThanOrEqual(n!.y + n!.height)
    expect(r!.y).toBeGreaterThan(e!.y + e!.height)
    await expect(menu.getByText('Admin', { exact: true })).toBeVisible()
  })
})
