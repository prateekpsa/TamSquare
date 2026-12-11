import { defineConfig, devices } from '@playwright/test'

// Full-stack walkthrough: real Django API, Celery worker and Vite dev server (already running).
// No API mocks. Run with: npx playwright test -c playwright.live.config.ts
// Needs WT_EMAIL and WT_PASSWORD in the environment; WT_SHOTS is where screenshots go.
export default defineConfig({
  testDir: 'tests/live',
  outputDir: 'test-results-live',
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: 'list',
  timeout: 45 * 60_000,
  expect: { timeout: 20_000 },
  use: {
    baseURL: 'http://127.0.0.1:5173',
    locale: 'en-GB',
    timezoneId: 'UTC',
    trace: 'retain-on-failure',
    acceptDownloads: true,
    ...devices['Desktop Chrome'],
    viewport: { width: 1440, height: 900 },
  },
})
