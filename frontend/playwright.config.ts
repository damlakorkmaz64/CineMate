import { defineConfig, devices } from '@playwright/test'

// Uses the locally installed Microsoft Edge (channel: 'msedge') so no browser download is needed.
// e2e/global-setup.ts starts an isolated server (throw-away data/e2e.db) serving the API and the built SPA.
const PORT = 8765

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: 'msedge',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    locale: 'tr-TR',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Edge'], channel: 'msedge', viewport: { width: 1360, height: 860 } } },
    { name: 'mobile', use: { channel: 'msedge', viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 } },
  ],
  globalSetup: './e2e/global-setup.ts',
})
