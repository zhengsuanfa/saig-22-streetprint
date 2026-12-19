import { expect, type Page } from '@playwright/test'
import { Director, cases, titleCard } from './director'

// Shared, human-paced judge-page flows for the videos. Everything goes through the real UI.

export async function caseCard(d: Director, id: string, title: string, code: string[], mode: string) {
  const c = cases().find((x) => x.id === id)!
  await d.card(titleCard({ label: `评委题 ${id} · ${c.tag}`, title, question: `${c.tag}：${c.input}`, input: c.input, expected: c.expected, code, mode }))
}

/** Loads an isolated judge demo session on /judge (confirming the switch if the browser holds another session). */
export async function loadDemo(d: Director, page: Page) {
  // a title card keeps the page URL, so '/judge#…' would only be an in-page jump: always do a real navigation
  await page.goto('/judge')
  const btn = page.getByRole('button', { name: /一键加载演示|加载演示（替换会话）|新开一个演示/ })
  await expect(btn).toBeEnabled()
  await d.scrollTo(page.locator('.jp-sessbar'))
  await d.click(btn, 500)
  const confirm = page.getByRole('dialog', { name: '加载隔离演示' })
  if (await confirm.waitFor({ timeout: 1500 }).then(() => true).catch(() => false)) {
    await d.wait(900)
    await d.click(confirm.getByRole('button', { name: '确认加载' }))
  }
  await expect(page.locator('.jp-sess .chip.ok')).toBeVisible({ timeout: 30_000 })
  await expect(page.locator('.jp-sessbar dl')).toBeVisible()
  await d.hover(page.locator('.jp-sessbar dl'), 900)
}

const TAB: Record<string, string> = { create: '图案创作', apply: '商品套用', check: '印刷检查', sources: '素材来源', export: '打样导出' }

/** Opens the demo project in the product through the judge page's direct-entry links. */
export async function enterProduct(d: Director, page: Page, tab: keyof typeof TAB) {
  const link = page.getByRole('link', { name: new RegExp(`打开产品「${TAB[tab]}」`) }).first()
  if (await link.count()) {
    await d.scrollTo(link)
    await d.click(link)
  } else {
    const enter = page.getByRole('link', { name: /进入产品/ }).first()
    await d.scrollTo(enter)
    await d.click(enter)
    await d.click(page.getByRole('navigation').getByRole('button', { name: TAB[tab] }))
  }
  await expect(page.getByRole('navigation').getByRole('button', { name: TAB[tab] })).toHaveAttribute('aria-current', 'page', { timeout: 30_000 })
  await d.wait(800)
}

export async function nav(d: Director, page: Page, tab: keyof typeof TAB) {
  await d.click(page.getByRole('navigation').getByRole('button', { name: TAB[tab] }))
  await expect(page.getByRole('navigation').getByRole('button', { name: TAB[tab] })).toHaveAttribute('aria-current', 'page')
  await d.wait(600)
}

/** Runs one judge case for real (button on /judge) and walks through the recorded result. Returns the verdict. */
export async function judgeRun(d: Director, page: Page, id: string, ff = true): Promise<string> {
  if (!page.url().includes('/judge') || !(await page.locator('.jp-sess').count())) await page.goto('/judge')
  const card = page.locator(`article[aria-labelledby="case-${id}-h"]`)
  await expect(card).toBeVisible({ timeout: 30_000 })
  await d.scrollTo(card, 'start')
  const run = card.getByRole('button', { name: /单题实测|再测一次/ })
  await expect(run).toBeEnabled()
  await d.click(run, 300)
  if (ff) d.ffBegin()
  const verdict = card.locator('[aria-label^="当前判定"]')
  await expect.poll(async () => (await verdict.innerText()).trim(), { timeout: 240_000, intervals: [700] }).not.toMatch(/^(执行中|未测)$/)
  if (ff) d.ffEnd()
  const v = (await verdict.innerText()).trim()
  d.note(`verdict-${id}`, v)
  if (!(await card.locator('.jp-case-body').count())) await d.click(card.locator('.jp-expander'))
  await d.hover(verdict, 900)
  const runBox = card.locator('.jp-run').first()
  if (await runBox.count()) {
    await d.scrollTo(runBox, 'start')
    await d.wait(1200)
    const raw = runBox.locator('summary', { hasText: '查看原始结果' }).first()
    if (await raw.count()) { await d.click(raw, 600); await d.scrollTo(raw, 'start'); await d.wait(1500) }
  }
  return v
}
