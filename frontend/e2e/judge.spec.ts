import { readFileSync } from 'node:fs'
import type { Page } from '@playwright/test'
import { expect, save, test } from './helpers'

const verdict = (page: Page, id: string) => page.locator(`article[aria-labelledby="case-${id}-h"] [aria-label^="当前判定"]`)

async function waitVerdict(page: Page, id: string, timeout = 150_000): Promise<string> {
  const loc = verdict(page, id)
  await expect.poll(async () => (await loc.innerText()).trim(), { timeout, intervals: [1000] }).not.toMatch(/^(执行中|未测)$/)
  return (await loc.innerText()).trim()
}

// E2E-02: /judge works without write permission, then with an isolated demo: run cases, manual review, report, reset.
test('E2E-02 评委专页：公开材料 → 加载隔离演示 → 单题实测 → 人工复核 → 报告 → 重置', async ({ page, problems }, info) => {
  test.slow()
  await page.goto('/judge')
  await page.evaluate(() => localStorage.removeItem('sp.session'))
  await page.reload()
  await expect(page.getByRole('heading', { name: '老街文创图案设计助手' })).toBeVisible()
  // first screen: rubric, redlines, scope, real status (SAIG shown as unconfigured, not faked)
  await expect(page.getByText('100', { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/红线/).first()).toBeVisible()
  await expect(page.getByText(/未配置/).first()).toBeVisible()
  for (const t of ['进入产品', '开始 5 分钟演示', '下载测试材料']) await expect(page.getByText(t).first()).toBeVisible()

  // public fixture download works without a session
  const casesLink = page.locator('a[href*="/judge/fixtures/cases.json"]').first()
  const [fx] = await Promise.all([page.waitForEvent('download', { timeout: 30_000 }), casesLink.click()])
  const cases = JSON.parse(readFileSync((await fx.path())!, 'utf8'))
  expect((Array.isArray(cases) ? cases : cases.cases).length).toBe(8)

  // load an isolated demo session
  await page.getByRole('button', { name: '一键加载演示' }).click()
  await expect(page.locator('.jp-sess .chip.ok')).toBeVisible({ timeout: 30_000 })
  const sess = await page.evaluate(() => JSON.parse(localStorage.getItem('sp.session') || '{}'))
  expect(sess.role).toBe('judge')
  expect(sess.projectId).toMatch(/^prj_/)
  const links = await page.locator('.jp-step a').evaluateAll((as) => as.map((a) => a.getAttribute('href')))
  expect(links).toHaveLength(5)
  for (const h of links) expect(h).toContain(`project=${sess.projectId}`)

  // 22-07 (invalid specs must be rejected, nothing overwritten) and 22-03 (postcard boxes) run for real
  for (const id of ['22-07', '22-03']) {
    const card = page.locator(`article[aria-labelledby="case-${id}-h"]`)
    await card.getByRole('button', { name: /单题实测|再测一次/ }).click()
    expect(await waitVerdict(page, id)).toBe('通过')
  }
  // 22-01 needs a human: must never be shown as auto-pass
  const c1 = page.locator('article[aria-labelledby="case-22-01-h"]')
  await c1.getByRole('button', { name: /单题实测|再测一次/ }).click()
  expect(await waitVerdict(page, '22-01')).toBe('待人工复核')
  if (!(await c1.locator('.jp-case-body').count())) await c1.locator('.jp-expander').click()
  await c1.locator('select[id^="mv-"]').selectOption('pass')
  await c1.locator('input[id^="mr-"]').fill('测试评委')
  await c1.locator('textarea[id^="mn-"]').fill('对照照片：红砖与转角阳台保持原貌（自动化测试填写）')
  await c1.getByRole('button', { name: '保存人工复核' }).click()
  await expect(c1.getByText('测试评委').first()).toBeVisible()

  // report export (JSON) carries the "not the teacher's score" notice and the real run results
  const jsonBtn = page.getByRole('button', { name: /JSON/ }).first()
  const [rep] = await Promise.all([page.waitForEvent('download', { timeout: 30_000 }), jsonBtn.click()])
  const raw = readFileSync((await rep.path())!, 'utf8')
  save(info, 'judge-report.json', raw)
  expect(raw).toContain('不是老师打分')
  const report = JSON.parse(raw)
  const flat = JSON.stringify(report)
  expect(flat).toContain('22-07')
  expect(flat).toContain('22-03')

  // the product opens inside the demo project (sample copy, clearly labelled)
  const enter = page.getByRole('link', { name: /进入产品/ }).first()
  await expect(enter).toHaveAttribute('href', new RegExp(sess.projectId))
  await enter.click()
  await expect(page.getByText(/预生成样本|由样本复制/).first()).toBeVisible({ timeout: 30_000 })
  await page.goto('/judge')

  // reset needs the typed confirmation and clears only this demo
  await page.getByRole('button', { name: '一键重置本次演示' }).click()
  const dlg = page.getByRole('dialog', { name: '重置本次演示' })
  const go = dlg.getByRole('button', { name: '清空本次演示' })
  await expect(go).toBeDisabled()
  await dlg.locator('#reset-confirm').fill('RESET')
  await go.click()
  await expect(dlg).toBeHidden({ timeout: 30_000 })
  await expect(verdict(page, '22-07')).toHaveText('未测', { timeout: 30_000 })
  expect(problems.pageErrors).toEqual([])
})
