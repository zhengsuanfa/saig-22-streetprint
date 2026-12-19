import { defineConfig } from '@playwright/test'

// Runs against an already-started isolated test stack (scripts/sp start-test → web 6122, api 9122).
// Uses the locally installed Google Chrome (channel: 'chrome'); no browser download needed.
export default defineConfig({
  testDir: './e2e',
  timeout: 180_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  outputDir: process.env.E2E_OUT ? `${process.env.E2E_OUT}/e2e-artifacts` : 'test-results',
  reporter: [['list'], ['json', { outputFile: `${process.env.E2E_OUT || 'test-results'}/e2e-results.json` }]],
  use: {
    baseURL: process.env.E2E_BASE || 'http://127.0.0.1:6122',
    channel: 'chrome',
    viewport: { width: 1586, height: 992 },
    acceptDownloads: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    locale: 'zh-CN',
  },
})
