import type { Page } from '@playwright/test'
import { expect, newProject, OUT, test } from './helpers'
import { mkdirSync } from 'node:fs'

// Motion / 3D preview. The 3D view is preview only; these tests check that it is lazy, shares the flat geometry,
// never blocks the editor, pauses when hidden, releases its WebGL context, and degrades without WebGL or with
// prefers-reduced-motion. They use real clicks and read real canvas pixels, not screenshots, for the verdicts.

const shots = `${OUT}/e2e-files`

async function openApply(page: Page, pid: string, extra = '') {
  await page.goto(`/?project=${pid}&tab=apply&slot=A&product=postcard${extra}`)
  await expect(page.getByRole('heading', { name: '商品预览' })).toBeVisible()
}

async function canvasStats(page: Page) {
  return page.locator('[data-testid="mockup-3d-canvas"] canvas').evaluate(async (c: HTMLCanvasElement) => {
    const url = c.toDataURL('image/png')
    const img = new Image()
    await new Promise((r) => { img.onload = r; img.src = url })
    const w = 200
    const h = Math.round((200 * c.height) / c.width)
    const t = document.createElement('canvas')
    t.width = w; t.height = h
    const x = t.getContext('2d')!
    x.drawImage(img, 0, 0, w, h)
    const d = x.getImageData(0, 0, w, h).data
    let ink = 0
    const colours = new Set<number>()
    for (let i = 0; i < d.length; i += 4) {
      if (d[i + 3] > 200) { ink++; colours.add(((d[i] >> 4) << 8) | ((d[i + 1] >> 4) << 4) | (d[i + 2] >> 4)) }
    }
    return { coverage: ink / (w * h), colours: colours.size }
  })
}

const frames = async (page: Page) => Number(await page.getByTestId('mockup-3d-canvas').getAttribute('data-frames'))

test('E2E-M1 3D 样机：懒加载、与平面同一几何、点选切换、隐藏暂停、离开即释放 WebGL', async ({ page, problems }) => {
  const chunk: string[] = []
  const warnings: string[] = []
  page.on('request', (r) => { if (/Mockup3D/.test(r.url())) chunk.push(r.url()) })
  page.on('console', (m) => { if (m.type() === 'warning' && /WebGL/i.test(m.text())) warnings.push(m.text()) })
  const pid = await newProject(page, '黎黄陂路', ['街角转角楼', '窗格'])
  await openApply(page, pid)
  expect(chunk, 'three.js 不在首屏：未打开 3D 前不应请求 3D 分块').toEqual([])
  expect(await page.locator('main > .work').evaluate((el) => getComputedStyle(el).animationName), '切换画面有入场过渡').toBe('sp-enter')

  // flat geometry as drawn by the CSS mock-up (same server geometry, trim face)
  await page.getByRole('button', { name: '实景', exact: true }).click()
  const flat = await page.getByRole('button', { name: '编辑 明信片' }).locator('.printbox').evaluate((box) => {
    const img = box.querySelector('img') as HTMLImageElement
    const k = parseFloat((box as HTMLElement).style.width) / 148
    return ['left', 'top', 'width', 'height'].map((p) => parseFloat(img.style.getPropertyValue(p)) / k)
  })

  await page.getByRole('button', { name: '3D', exact: true }).click()
  await expect(page).toHaveURL(/view=3d/)
  const host = page.getByTestId('mockup-3d-canvas')
  await expect(host).toHaveAttribute('data-painted', '3', { timeout: 30_000 })
  await expect(host).toHaveAttribute('data-state', 'running')
  await expect(host).toHaveAttribute('data-motion', 'full')
  expect(chunk.length, '打开 3D 后才加载 3D 分块').toBeGreaterThan(0)

  const geo3d = (await host.getAttribute('data-geo-postcard'))!.split(',').map(Number)
  flat.forEach((v, i) => expect(Math.abs(v - geo3d[i]), `3D 贴图与平面预览几何一致（第 ${i} 项，mm）`).toBeLessThanOrEqual(0.05))

  const f0 = await frames(page)
  await page.waitForTimeout(500)
  expect(await frames(page), '动画循环在运行').toBeGreaterThan(f0 + 5)
  await expect.poll(async () => (await canvasStats(page)).coverage, { message: '画布有实际渲染内容' }).toBeGreaterThan(0.1)
  expect((await canvasStats(page)).colours, '画布不是单色').toBeGreaterThan(40)
  mkdirSync(shots, { recursive: true })
  await page.locator('.scene').screenshot({ path: `${shots}/motion-3d-1586.png` })

  // a click on the magnet in 3D selects it for editing; the left panel stays usable
  await page.getByRole('button', { name: '复位 3D 视角' }).click()
  await page.waitForTimeout(700)
  const [mx, my] = (await host.getAttribute('data-hit-magnet'))!.split(',').map(Number)
  await host.click({ position: { x: mx, y: my } })
  await expect(page).toHaveURL(/product=magnet/)
  await expect(page.getByRole('group', { name: '编辑对象' }).getByRole('button', { name: '冰箱贴' })).toHaveAttribute('aria-pressed', 'true')
  await expect(host).toHaveAttribute('data-selected', 'magnet')
  await page.getByRole('group', { name: '编辑对象' }).getByRole('button', { name: '帆布袋' }).click()
  await expect(host).toHaveAttribute('data-selected', 'tote-print')
  await page.getByRole('button', { name: '向右旋转 3D 视角' }).focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: '复位 3D 视角' })).toBeFocused()

  // a drag turns the view and is not taken as a click (the product being edited stays the same)
  const box = (await host.boundingBox())!
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.8)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.8, { steps: 6 })
  await page.mouse.up()
  await expect(page).toHaveURL(/product=tote-print/)

  // hidden page → no frames; visible again → resumes
  await page.evaluate(() => { Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true }); document.dispatchEvent(new Event('visibilitychange')) })
  await expect(host).toHaveAttribute('data-state', 'paused')
  const fp = await frames(page)
  await page.waitForTimeout(500)
  expect(await frames(page), '页面隐藏时不渲染').toBe(fp)
  await page.evaluate(() => { Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true }); document.dispatchEvent(new Event('visibilitychange')) })
  await expect(host).toHaveAttribute('data-state', 'running')
  await page.waitForTimeout(300)
  expect(await frames(page)).toBeGreaterThan(fp)

  // leaving the 3D view disposes the renderer: toggling 18 times must not exhaust WebGL contexts
  for (let i = 0; i < 18; i++) {
    await page.getByRole('button', { name: '实景', exact: true }).click()
    await expect(page.getByTestId('mockup-3d')).toHaveCount(0)
    await page.getByRole('button', { name: '3D', exact: true }).click()
    await expect(page.getByTestId('mockup-3d-canvas')).toHaveAttribute('data-state', /running|still/)
  }
  await page.getByRole('button', { name: '平面', exact: true }).click()
  await expect(page.locator('canvas')).toHaveCount(0)
  expect(warnings, 'WebGL 上下文被正确释放（无 Too many active WebGL contexts）').toEqual([])
  expect(problems.console).toEqual([])
})

test.describe('减少动态', () => {
  test('E2E-M2 prefers-reduced-motion：3D 静止、按需绘制，页面过渡关闭', async ({ page, problems }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' }) // test.use({ reducedMotion }) is not applied by this Playwright version; emulateMedia is
    const pid = await newProject(page, '巴公房子', ['红砖外墙'])
    await openApply(page, pid, '&view=3d')
    const host = page.getByTestId('mockup-3d-canvas')
    await expect(host).toHaveAttribute('data-painted', '3', { timeout: 30_000 })
    await expect(host).toHaveAttribute('data-motion', 'reduced')
    await expect(host).toHaveAttribute('data-state', 'still')
    await expect(page.getByText('已按系统设置减少动态')).toBeVisible()
    await page.waitForTimeout(300)
    const f0 = await frames(page)
    await page.waitForTimeout(800)
    expect(await frames(page), '无交互时不持续绘制').toBe(f0)
    await page.getByRole('button', { name: '向右旋转 3D 视角' }).click()
    await expect.poll(() => frames(page)).toBeGreaterThan(f0)
    const f1 = await frames(page)
    await page.waitForTimeout(600)
    expect(await frames(page), '转动是一步到位，不做补间动画').toBe(f1)
    expect((await canvasStats(page)).coverage).toBeGreaterThan(0.1)
    const anim = await page.locator('main > .work').evaluate((el) => getComputedStyle(el).animationName)
    expect(anim).toBe('none')
    mkdirSync(shots, { recursive: true })
    await page.locator('.scene').screenshot({ path: `${shots}/motion-3d-reduced.png` })
    expect(problems.console).toEqual([])
  })
})

test('E2E-M3 无 WebGL：显示静态样机与说明，不加载 3D 分块、无报错', async ({ page, problems }) => {
  await page.addInitScript(() => {
    const orig = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      if (/webgl/i.test(type)) return null
      return (orig as (...a: unknown[]) => unknown).call(this, type, ...rest)
    } as typeof orig
  })
  const chunk: string[] = []
  page.on('request', (r) => { if (/Mockup3D/.test(r.url())) chunk.push(r.url()) })
  const pid = await newProject(page, '鄱阳街', ['老门牌'])
  await openApply(page, pid, '&view=3d')
  await expect(page.getByTestId('m3d-fallback')).toHaveText('此浏览器无法使用 WebGL，已显示静态样机')
  await expect(page.getByRole('button', { name: '编辑 明信片' })).toBeVisible()
  await page.getByRole('button', { name: '编辑 冰箱贴' }).click()
  await expect(page).toHaveURL(/product=magnet/)
  expect(chunk).toEqual([])
  await expect(page.locator('canvas')).toHaveCount(0)
  mkdirSync(shots, { recursive: true })
  await page.locator('.scene').screenshot({ path: `${shots}/motion-fallback-nowebgl.png` })
  expect(problems.console).toEqual([])
})

test('E2E-M4 3D 视图在 1440/1280/390/375/320 宽度可用：不溢出、控件可点、无报错', async ({ page, problems }) => {
  const pid = await newProject(page, '洞庭街', ['骑楼'])
  mkdirSync(shots, { recursive: true })
  for (const [w, h] of [[1440, 900], [1280, 800], [390, 844], [375, 812], [320, 640]]) {
    await page.setViewportSize({ width: w, height: h })
    await openApply(page, pid, '&view=3d')
    const host = page.getByTestId('mockup-3d-canvas')
    await expect(host).toHaveAttribute('data-painted', '3', { timeout: 30_000 })
    // measure the settled layout: the 0.24 s page-entry translate can leave sub-pixel offsets in bounding boxes
    await page.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect?.getTiming().iterations !== Infinity).map((a) => a.finished.catch(() => undefined))))
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(overflow, `${w}px 无横向溢出`).toBeLessThanOrEqual(0)
    const clipped = await page.locator('.scene').evaluate((sc) => {
      const r = sc.getBoundingClientRect()
      return [...sc.querySelectorAll('.chip')].filter((c) => { const b = c.getBoundingClientRect(); return b.right > r.right + 0.5 || b.left < r.left - 0.5 }).map((c) => c.textContent)
    })
    expect(clipped, `${w}px 预览区内的说明不被裁切`).toEqual([])
    for (const name of ['向左旋转 3D 视角', '向右旋转 3D 视角', '复位 3D 视角']) {
      const b = (await page.getByRole('button', { name }).boundingBox())!
      expect(b.x, `${w}px ${name} 在可视宽度内`).toBeGreaterThanOrEqual(0)
      expect(b.x + b.width).toBeLessThanOrEqual(w)
      expect(b.height, `${w}px ${name} 触控高度`).toBeGreaterThanOrEqual(36)
    }
    // on phones the preview sits below the editor; it renders only while on screen (IntersectionObserver)
    await host.scrollIntoViewIfNeeded()
    await expect(host).toHaveAttribute('data-state', 'running')
    await page.getByRole('button', { name: '向左旋转 3D 视角' }).click()
    await expect.poll(async () => (await canvasStats(page)).coverage, { message: `${w}px 画布有内容` }).toBeGreaterThan(0.05)
    await page.waitForTimeout(500)
    await page.locator('.scene').screenshot({ path: `${shots}/motion-3d-${w}.png` })
  }
  expect(problems.console).toEqual([])
})
