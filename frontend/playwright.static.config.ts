import { defineConfig } from '@playwright/test'

// Public static demo check (not part of scripts/sp test): STATIC_BASE=<local preview or live URL>.
export default defineConfig({
  testDir: './e2e-static',
  timeout: 120_000,
  workers: 1,
  retries: 0,
  outputDir: 'test-results-static',
  reporter: [['list']],
  use: { baseURL: process.env.STATIC_BASE || 'http://127.0.0.1:7221', channel: 'chrome', trace: 'retain-on-failure' },
})
