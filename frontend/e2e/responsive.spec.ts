import { mkdirSync } from 'node:fs'
import { expect, newProject, OUT, test } from './helpers'

const WIDTHS: [number, number][] = [[1586, 992], [1440, 900], [1280, 800], [390, 844], [375, 812], [320, 700]]
const TABS = ['create', 'apply', 'check', 'sources', 'export']

// E2E-04: every main screen and /judge at desktop and mobile widths — no horizontal page overflow,
// primary controls reachable, touch targets of the main navigation ≥ 40 px on phones. Screenshots kept as evidence.
test('E2E-04 五个主画面与评委页在 1586/1440/1280/390/375/320 宽度可用', async ({ page }) => {
  test.slow()
  const pid = await newProject(page, '黎黄陂路', ['树影', '街角', '石板路'])
  const dir = `${OUT}/responsive`
  mkdirSync(dir, { recursive: true })
  const report: Record<string, unknown>[] = []
  for (const [w, h] of WIDTHS) {
    await page.setViewportSize({ width: w, height: h })
    for (const tab of TABS) {
      await page.goto(`/?project=${pid}&tab=${tab}`)
      await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible()
      await expect(page.locator('.card').first()).toBeVisible()
      await page.waitForTimeout(400)
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
      const navH = await page.getByRole('navigation', { name: '主导航' }).getByRole('button').first().evaluate((b) => b.getBoundingClientRect().height)
      report.push({ w, tab, overflow, navH })
      expect(overflow, `${tab} @${w}px horizontal overflow`).toBeLessThanOrEqual(1)
      if (w <= 390) expect(navH, `nav touch target @${w}`).toBeGreaterThanOrEqual(40)
      await page.screenshot({ path: `${dir}/${tab}-${w}.png`, fullPage: w < 500 })
    }
    await page.goto('/judge')
    await expect(page.getByRole('heading', { name: '老街文创图案设计助手' })).toBeVisible()
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    report.push({ w, tab: 'judge', overflow })
    expect(overflow, `judge @${w}px horizontal overflow`).toBeLessThanOrEqual(1)
    await page.screenshot({ path: `${dir}/judge-${w}.png` })
  }
  test.info().attachments.push({ name: 'responsive.json', contentType: 'application/json', body: Buffer.from(JSON.stringify(report, null, 1)) })
})

test('E2E-05 键盘可达：Tab 键能到达主导航与主要按钮，焦点可见', async ({ page }) => {
  await page.goto('/?tab=create&new=1')
  await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible()
  const seen = new Set<string>()
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press('Tab')
    const t = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null
      if (!el) return ''
      const cs = getComputedStyle(el)
      return `${(el.innerText || el.getAttribute('aria-label') || el.id || el.tagName).trim().slice(0, 20)}|${cs.outlineStyle !== 'none' || cs.boxShadow !== 'none'}`
    })
    seen.add(t)
  }
  const labels = [...seen].map((s) => s.split('|')[0])
  expect(labels).toContain('图案创作')
  expect(labels.some((l) => l.includes('theme') || l === 'theme')).toBe(true)
  expect(labels).toContain('生成三套图案')
  expect([...seen].filter((s) => s.startsWith('图案创作')).every((s) => s.endsWith('true'))).toBe(true)
})
