import { defineConfig } from '@playwright/test'

// Real-service browser check (scripts/sp test-real): runs against the dev stack (web 5122 → api 8122 → SAIG).
// Not part of the default `scripts/sp test`; makes at most 1 free /models call and 1 tiny chat call per run.
export default defineConfig({
  testDir: './e2e-real',
  timeout: 180_000,
  expect: { timeout: 90_000 },
  workers: 1,
  retries: 0,
  outputDir: 'test-results-real',
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_REAL_BASE || 'http://127.0.0.1:5122',
    channel: 'chrome',
    viewport: { width: 1586, height: 992 },
    locale: 'zh-CN',
    trace: 'off',
    screenshot: 'off',
  },
})
