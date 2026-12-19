import { expect, test } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const OUT = process.env.SAIG_EVIDENCE_DIR || join(process.cwd(), '..', 'evidence', 'saig')

// REAL-01: browser → this project's backend → SAIG. Sends 「只回复 SAIG OK」 and checks the real reply. Saves redacted evidence.
test('REAL-01 浏览器经本后端向 SAIG 发送「只回复 SAIG OK」并收到真实回复', async ({ page }) => {
  mkdirSync(OUT, { recursive: true })
  const consoleErrors: string[] = []
  const saigHosts: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
  page.on('request', (r) => { const u = new URL(r.url()); if (!['127.0.0.1', 'localhost'].includes(u.hostname)) saigHosts.push(u.hostname) })

  await page.goto('/judge')
  await page.evaluate(() => localStorage.removeItem('sp.session'))
  await page.reload()
  await page.getByRole('button', { name: '一键加载演示' }).click()
  await expect(page.locator('.jp-sess .chip.ok')).toBeVisible({ timeout: 30_000 })

  const panel = page.getByTestId('saig-panel')
  await panel.scrollIntoViewIfNeeded()
  await expect(panel.getByTestId('saig-state')).not.toHaveText(/未配置/)
  const [resp] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/v1/ai/ping') && r.request().method() === 'POST'),
    panel.getByTestId('saig-ping').click(),
  ])
  expect(resp.status()).toBe(200)
  const body = await resp.json()
  await expect(panel.getByTestId('saig-reply')).toHaveText('SAIG OK')
  await expect(panel.getByTestId('saig-state')).toHaveText('真实可用')
  expect(body.ok).toBe(true)
  expect(body.reply).toBe('SAIG OK')
  // the browser itself only talked to our own origin/backend; the key never reaches the page
  expect(saigHosts).toEqual([])
  const html = await page.content()
  expect(html).not.toMatch(/sk-[A-Za-z0-9]{12,}/)
  expect(JSON.stringify(await page.evaluate(() => ({ ...localStorage })))).not.toMatch(/SAIG_API_KEY|sk-[A-Za-z0-9]{12,}/)

  await panel.evaluate((el) => el.scrollIntoView({ block: 'center' }))
  await panel.screenshot({ path: join(OUT, 'saig-ok-panel.png') })
  await page.screenshot({ path: join(OUT, 'saig-ok-judge.png'), fullPage: false })
  const evidence = {
    what: 'REAL-01 浏览器（Playwright 真实点击 /judge「连通自检」）→ POST /api/v1/ai/ping → 本后端 → SAIG',
    at: new Date().toISOString(), page: page.url().replace(/\?.*$/, ''), httpStatus: resp.status(),
    responseHeaders: { 'x-request-id': resp.headers()['x-request-id'] },
    response: body, browserOtherHosts: saigHosts, consoleErrors,
    note: '响应体不含密钥；session token 未记录',
  }
  writeFileSync(join(OUT, 'saig-ok-browser.json'), JSON.stringify(evidence, null, 2))
  expect(consoleErrors).toEqual([])
})
