import { expect, test, type Page } from '@playwright/test'
import { writeFileSync } from 'node:fs'
import { CURSOR_SCRIPT, Director, RAW } from './director'
import { caseCard, enterProduct, judgeRun, loadDemo, nav } from './flows'

const CODE = [
  'backend/app/services/geometry.py — 成品 / 出血 / 安全区（mm）',
  'backend/app/services/pdfgen.py — TrimBox / BleedBox / MediaBox',
  'backend/app/services/preflight.py — 像素下限 ceil(mm×300/25.4)',
  'frontend/src/product/CheckTab.tsx — 印刷检查与校对视图',
  'backend/tests/helpers.py — pypdf 独立解析（非生成器）',
]

async function showSpec(d: Director, page: Page, name: RegExp, sizes: string[]) {
  const card = page.getByRole('radio', { name })
  await d.click(card, 600)
  await expect(card).toHaveAttribute('aria-checked', 'true')
  for (const s of sizes) await expect(page.locator('.kv')).toContainText(s)
  await d.hover(page.locator('.kv'), 1500)
}

test('03 尺寸 · 明信片', async ({ page }) => {
  await page.addInitScript(CURSOR_SCRIPT)
  await page.goto('/judge')
  const d = new Director(page, '03')
  await d.start()
  await d.seg('q', () => caseCard(d, '22-03', '尺寸：明信片', CODE, '评委隔离演示 · 样本副本'))
  await d.seg('demo', async () => { await loadDemo(d, page); await enterProduct(d, page, 'check') })
  await d.seg('spec', () => showSpec(d, page, /明信片/, ['148 × 100', '154 × 106']))
  await d.seg('guides', async () => {
    const target = page.locator('.printbox').first()
    await d.scrollTo(target)
    await d.hover(target, 1200)
    await d.click(page.getByRole('button', { name: '放大' }), 900)
    await d.hover(target, 2500)
  })
  await d.seg('proof', async () => {
    const btn = page.getByRole('button', { name: '下载校对稿 PDF' })
    await d.scrollTo(btn)
    const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 60_000 }), d.click(btn, 300)])
    writeFileSync(`${RAW}/03/${dl.suggestedFilename()}`, await (await dl.createReadStream()).toArray().then((c) => Buffer.concat(c)))
    d.note('proofFile', dl.suggestedFilename())
    await d.wait(1500)
  })
  await d.seg('judge', async () => { await page.goto('/judge#cases'); await judgeRun(d, page, '22-03') })
  await d.stop()
})

test('04 尺寸 · 帆布袋印花区', async ({ page }) => {
  await page.addInitScript(CURSOR_SCRIPT)
  await page.goto('/judge')
  const d = new Director(page, '04')
  await d.start()
  await d.seg('q', () => caseCard(d, '22-04', '尺寸：帆布袋印花区', [...CODE.slice(0, 2), 'frontend/src/product/Mockups.tsx — 袋身 380×420，印花区 200×240', 'frontend/src/product/Mockup3D.tsx — 3D 预览（仅预览）', CODE[4]], '评委隔离演示 · 样本副本'))
  await d.seg('demo', async () => { await loadDemo(d, page); await enterProduct(d, page, 'apply') })
  await d.seg('apply', async () => {
    const tote = page.getByRole('group', { name: '编辑对象' }).getByRole('button', { name: /帆布袋/ })
    await d.click(tote, 800)
    await d.hover(page.locator('.scene').first(), 1800)
    await d.click(page.getByRole('group', { name: '预览方式' }).getByRole('button', { name: '3D' }))
    await expect(page.locator('[data-state="running"], [data-state="still"]').first()).toBeVisible({ timeout: 30_000 })
    await d.wait(2000)
    const canvas = page.locator('canvas').first()
    const b = await canvas.boundingBox()
    if (b) { // drag to turn the 3D preview a little (pointer drag on the canvas)
      await d.moveTo(canvas)
      await page.mouse.down(); await page.mouse.move(b.x + b.width / 2 + 140, b.y + b.height / 2, { steps: 25 }); await page.mouse.up()
    }
    await d.wait(2500)
  })
  await d.seg('check', async () => { await nav(d, page, 'check'); await showSpec(d, page, /帆布袋/, ['200 × 240', '206 × 246']) })
  await d.seg('judge', async () => { await page.goto('/judge#cases'); await judgeRun(d, page, '22-04') })
  await d.stop()
})

test('05 尺寸 · 冰箱贴', async ({ page }) => {
  await page.addInitScript(CURSOR_SCRIPT)
  await page.goto('/judge')
  const d = new Director(page, '05')
  await d.start()
  await d.seg('q', () => caseCard(d, '22-05', '尺寸：冰箱贴', CODE, '评委隔离演示 · 样本副本'))
  await d.seg('demo', async () => { await loadDemo(d, page); await enterProduct(d, page, 'check') })
  await d.seg('check', async () => {
    await showSpec(d, page, /冰箱贴/, ['60 × 60', '66 × 66'])
    const zoomIn = page.getByRole('button', { name: '放大' })
    await d.click(zoomIn, 500); await d.click(zoomIn, 700)
    const stage = page.locator('.printbox').first()
    await d.scrollTo(stage); await d.hover(stage, 2000)
  })
  await d.seg('judge', async () => { await page.goto('/judge#cases'); await judgeRun(d, page, '22-05') })
  await d.stop()
})
