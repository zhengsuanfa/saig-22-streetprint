import { defineConfig } from '@playwright/test'

// Judge demo videos (scripts/sp video): real screen recordings of the running dev stack (web 5122 → api 8122).
// Not part of `scripts/sp test`. Viewport 1600×830 CSS px → 1600×830 frames; mux adds a 70 px caption
// band → 1600×900 (16:9, no upscaling). See scripts/video/README.md.
export default defineConfig({
  testDir: './e2e-video',
  timeout: 20 * 60_000,
  expect: { timeout: 60_000 },
  workers: 1,
  retries: 0,
  outputDir: 'test-results-video',
  reporter: [['list']],
  use: {
    baseURL: process.env.VIDEO_BASE || 'http://127.0.0.1:5122',
    channel: 'chrome',
    viewport: { width: 1600, height: 830 },
    deviceScaleFactor: 1,
    locale: 'zh-CN',
    acceptDownloads: true,
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
})
