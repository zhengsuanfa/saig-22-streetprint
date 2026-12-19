import { expect, test } from '@playwright/test'
import { mkdirSync } from 'node:fs'

// Checks the public read-only static demo (VITE_STATIC_DEMO=1) — locally on a preview server or on the live site:
// STATIC_BASE=https://… npx playwright test -c playwright.static.config.ts
const SHOTS = process.env.STATIC_SHOTS || '../evidence/deploy'
const still = (page: import('@playwright/test').Page) => page.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect?.getTiming().iterations !== Infinity).map((a) => a.finished.catch(() => undefined))))
const NOTE = '线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）'

for (const [w, h] of [[1440, 900], [390, 844]] as const) {
  test(`静态演示 ${w}px：横幅、主流程页面、只读提示、无报错、无本机/网关请求`, async ({ page }) => {
    mkdirSync(SHOTS, { recursive: true })
    await page.setViewportSize({ width: w, height: h })
    const errors: string[] = []; const bad: string[] = []; const failed: string[] = []
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('request', (r) => { if (/127\.0\.0\.1:8122|localhost:8122|markyin|\/api\/v1\//.test(r.url())) bad.push(r.url()) })
    page.on('requestfailed', (r) => failed.push(`${r.url()} ${r.failure()?.errorText}`))

    await page.goto('/')
    await expect(page.locator('.static-banner')).toHaveText(NOTE)
    await expect(page.getByTestId('badge-ai')).toHaveCount(3, { timeout: 20_000 })
    await still(page)
    await page.screenshot({ path: `${SHOTS}/static-${w}-01-create.png` })

    await page.goto(`/?project=prj_9464211543554ffc&tab=apply&slot=A&product=postcard`)
    await expect(page.getByRole('heading', { name: '商品预览' })).toBeVisible()
    await expect(page.locator('.static-banner')).toBeVisible()
    await still(page)
    await page.screenshot({ path: `${SHOTS}/static-${w}-02-apply.png` })

    await page.goto(`/?project=prj_9464211543554ffc&tab=check&slot=A&product=postcard`)
    await expect(page.getByText(/建筑原貌/).first()).toBeVisible()
    await still(page)
    await page.screenshot({ path: `${SHOTS}/static-${w}-03-check.png` })

    await page.goto(`/?project=prj_9464211543554ffc&tab=sources`)
    await expect(page.getByText(/AIG-|AI 生成/).first()).toBeVisible()
    await still(page)
    await page.screenshot({ path: `${SHOTS}/static-${w}-04-sources.png` })

    await page.goto(`/?project=prj_9464211543554ffc&tab=export`)
    const exp = page.getByRole('button', { name: '导出打样包' })
    await expect(exp).toBeVisible()
    await exp.click()
    // the replayed real rejection (architecture review pending) — never a fake success
    await expect(page.getByText('已阻止生产导出').first()).toBeVisible({ timeout: 10_000 })
    await expect(page.getByText(/预置的真实响应|演示版重放本地真实运行时的响应/).first()).toBeVisible()
    await still(page)
    await page.screenshot({ path: `${SHOTS}/static-${w}-05-export-blocked.png` })
    await page.keyboard.press('Escape')

    await page.goto('/judge')
    await expect(page.getByRole('heading', { name: '老街文创图案设计助手' })).toBeVisible()
    await expect(page.locator('.static-banner')).toBeVisible()
    await still(page)
    await page.screenshot({ path: `${SHOTS}/static-${w}-06-judge.png` })
    // a write action is refused with an explicit message, not a fake success
    await page.getByRole('button', { name: /^(一键)?加载演示/ }).first().click()
    const confirm = page.getByRole('button', { name: '确认加载' })
    if (await confirm.isVisible().catch(() => false)) await confirm.click()
    await expect(page.getByText(/静态演示版不支持/).first()).toBeVisible({ timeout: 10_000 })

    expect(bad, '不应请求本机后端、模型网关或 /api').toEqual([])
    expect(errors.filter((e) => !/Failed to load resource: the server responded with a status of 404/.test(e)), '控制台报错').toEqual([])
    expect(failed.filter((f) => !f.includes('/demo/')), '失败请求').toEqual([])
  })
}
