import { expect, test, type Page } from '@playwright/test'
import { CURSOR_SCRIPT, Director } from './director'
import { caseCard, judgeRun, loadDemo, nav } from './flows'

// 22-01: the case input (巴公房子) is generated live with the free local procedural generator; the real-AI part
// reopens a project SAIG already generated earlier (VIDEO_AI_PROJECT, opened through a short-lived token from
// scripts/video/with_viewer_token.py) — no new gateway call. 22-02 switches theme on 22-01's project and returns.
const BADGE = 'badge-procedural'
const AI_PROJECT = process.env.VIDEO_AI_PROJECT || ''
const AI_TOKEN = process.env.VIDEO_AI_TOKEN || ''

/** Waits until the project's active revision has finished generating (independent of the toast's lifetime). */
async function waitGenerated(page: Page, pid: string, timeout: number) {
  const tok = await page.evaluate(() => JSON.parse(localStorage.getItem('sp.session') || '{}').token)
  const H = { Authorization: `Bearer ${tok}` }
  await expect.poll(async () => {
    const p = await (await page.request.get(`/api/v1/projects/${pid}`, { headers: H })).json()
    const r = await (await page.request.get(`/api/v1/revisions/${p.activeRevisionId}`, { headers: H })).json()
    return r.status
  }, { timeout, intervals: [2000] }).toMatch(/^(ready|failed|partial)$/)
}

test('01-02 主题与换题', async ({ page }) => {
  test.skip(process.env.VIDEO_SKIP_AI === '1', 'VIDEO_SKIP_AI=1：跳过 22-01/22-02')
  expect(AI_PROJECT && AI_TOKEN, '22-01 需经 scripts/video/with_viewer_token.py 运行（复看已有 AI 项目）').toBeTruthy()
  await page.addInitScript(CURSOR_SCRIPT)
  await page.goto('/judge')
  const aiProj = await (await page.request.get(`/api/v1/projects/${AI_PROJECT}`, { headers: { Authorization: `Bearer ${AI_TOKEN}` } })).json()
  expect(aiProj.id, '能以临时令牌打开已有 AI 项目').toBe(AI_PROJECT)

  // ------------------------------------------------------------------ 22-01
  const d = new Director(page, '01')
  await d.start()
  await d.seg('q', () => caseCard(d, '22-01', '主题：巴公房子', [
    'frontend/src/product/CreateTab.tsx — 创作条件与三套方案',
    'backend/app/services/generation.py — 生成任务与版本',
    'backend/app/services/providers.py — 程序生成 / SAIG 适配',
    'backend/app/services/saig.py — SAIG 网关客户端',
    'backend/app/services/compose.py — AI 原图 → 印刷母版',
  ], '设计师会话 · 程序生成 + 复看已有 AI 项目'))

  await d.seg('input', async () => {
    await page.goto('/?tab=create&new=1')
    await expect(page.getByRole('button', { name: '生成三套图案' })).toBeVisible()
    await d.type(page.locator('#theme'), '巴公房子')
    for (const m of ['红砖', '转角阳台', '梧桐']) {
      await d.type(page.locator('#motif-in'), m)
      await d.click(page.getByRole('button', { name: '添加元素' }), 250)
    }
    await expect(page.locator('.switch input')).toBeChecked()
    await d.hover(page.locator('.switch').first(), 400)
    await d.type(page.locator('#arch'), '保留红砖清水墙、转角阳台与铁艺栏杆比例，不改变窗洞数量')
  })

  await d.seg('provider', async () => {
    await d.moveTo(page.locator('#provider'))
    await page.locator('#provider').selectOption('saig')
    await expect(page.getByTestId('ai-cost')).toBeVisible()
    await d.hover(page.getByTestId('ai-cost'), 1200)
    await page.locator('#provider').selectOption('procedural')
    await d.wait(800)
  })

  await d.seg('gen', async () => {
    await d.click(page.getByRole('button', { name: '生成三套图案' }), 1500)
    await expect(page).toHaveURL(/project=prj_/, { timeout: 30_000 })
    d.ffBegin()
    await waitGenerated(page, new URL(page.url()).searchParams.get('project')!, 120_000)
    d.ffEnd()
  })
  const pid = new URL(page.url()).searchParams.get('project')!
  d.note('projectId', pid)
  d.note('provider', 'procedural')
  d.note('aiProjectReopened', AI_PROJECT)

  await d.seg('result', async () => {
    const cards = page.locator('.dcard')
    await expect(cards).toHaveCount(3)
    await expect(page.getByTestId(BADGE)).toHaveCount(3)
    await d.scrollTo(cards.first(), 'center')
    for (let i = 0; i < 3; i++) await d.hover(cards.nth(i).getByTestId(BADGE), 900)
  })

  const designer0 = await page.evaluate(() => localStorage.getItem('sp.session'))
  await d.seg('ai', async () => {
    await page.evaluate((t) => localStorage.setItem('sp.session', JSON.stringify({ token: t, role: 'designer', label: '设计师' })), AI_TOKEN)
    await page.goto(`/?project=${AI_PROJECT}&tab=create`)
    await expect(page.getByTestId('badge-ai')).toHaveCount(3, { timeout: 30_000 })
    await d.hover(page.locator('.hero h1'), 900)
    const cards = page.locator('.dcard')
    await d.scrollTo(cards.first(), 'center')
    for (let i = 0; i < 3; i++) await d.hover(cards.nth(i).getByTestId('badge-ai'), 900)
  })

  await d.seg('record', async () => {
    await d.click(page.getByRole('button', { name: 'A 更多操作' }))
    await d.click(page.getByRole('menuitem', { name: /版本与生成记录/ }))
    const dlg = page.getByRole('dialog')
    await expect(dlg.getByText('seed / 请求 ID').first()).toBeVisible()
    await d.hover(dlg.getByText('模型版本').first(), 1500)
    const raw = dlg.getByText('AI 原图').first()
    if (await raw.count()) { await d.scrollTo(raw); await d.hover(raw, 1800) }
    const vc = dlg.getByText('视觉自检（辅助）').first()
    if (await vc.count()) { await d.scrollTo(vc); await d.hover(vc, 1800) }
    await d.click(dlg.getByRole('button', { name: '关闭' }))
  })

  await d.seg('apply', async () => {
    await page.evaluate((s) => localStorage.setItem('sp.session', s!), designer0)
    await page.goto(`/?project=${pid}&tab=create`)
    await expect(page.getByTestId(BADGE)).toHaveCount(3, { timeout: 30_000 })
    await nav(d, page, 'apply')
    await expect(page.getByRole('heading', { name: '商品预览' })).toBeVisible()
    await d.hover(page.locator('#lock-l'), 1200)
    await d.click(page.getByRole('group', { name: '预览方式' }).getByRole('button', { name: '3D' }))
    await expect(page.locator('[data-state="running"], [data-state="still"]').first()).toBeVisible({ timeout: 30_000 })
    await d.wait(2500)
  })
  const designer = await page.evaluate(() => localStorage.getItem('sp.session'))

  await d.seg('judge', async () => {
    await loadDemo(d, page)
    await judgeRun(d, page, '22-01')
  })
  const demo = await page.evaluate(() => localStorage.getItem('sp.session'))
  await d.stop()

  // ------------------------------------------------------------------ 22-02 (same project, designer session restored)
  const e = new Director(page, '02')
  await page.evaluate((s) => localStorage.setItem('sp.session', s!), designer)
  await e.start()
  await e.seg('q', () => caseCard(e, '22-02', '换题：黎黄陂路', [
    'backend/app/models.py — Project / Revision / Design 版本模型',
    'backend/app/services/generation.py — 新修订版本，旧版本保留',
    'backend/app/api/routes.py — /revisions/{id}/activate 切回',
    'frontend/src/product/ProductApp.tsx — 历史版本面板',
  ], '设计师会话 · 本机程序生成（免费）'))

  await e.seg('open', async () => {
    await page.goto(`/?project=${pid}&tab=create`)
    await expect(page.getByTestId(BADGE)).toHaveCount(3, { timeout: 30_000 })
    await e.hover(page.locator('.dcard').first(), 1200)
  })

  await e.seg('edit', async () => {
    await e.scrollTo(page.locator('#theme'))
    await e.type(page.locator('#theme'), '黎黄陂路')
    for (const m of ['红砖', '转角阳台', '梧桐']) await e.click(page.getByRole('button', { name: `删除元素 ${m}` }), 250)
    for (const m of ['街角转角楼', '老洋行窗格']) {
      await e.type(page.locator('#motif-in'), m)
      await e.click(page.getByRole('button', { name: '添加元素' }), 250)
    }
    await e.type(page.locator('#arch'), '保留转角楼与券窗比例，不改变立面开间')
    await e.moveTo(page.locator('#provider'))
    await page.locator('#provider').selectOption('procedural')
    await e.wait(600)
  })

  await e.seg('gen', async () => {
    await e.click(page.getByRole('button', { name: '重新生成' }), 300)
    await e.wait(1500) // the new revision becomes active as soon as it is queued
    await waitGenerated(page, pid, 120_000)
  })

  await e.seg('result', async () => {
    await expect(page.getByTestId('badge-procedural')).toHaveCount(3)
    await expect(page.locator('.hero h1')).toContainText('黎黄陂路')
    await e.hover(page.locator('.hero h1'), 900)
    const cards = page.locator('.dcard')
    await e.scrollTo(cards.first())
    for (let i = 0; i < 3; i++) await e.hover(cards.nth(i), 700)
  })

  await e.seg('history', async () => {
    await e.click(page.getByRole('button', { name: '历史版本' }))
    const dlg = page.getByRole('dialog', { name: '历史版本' })
    await expect(dlg.getByText(/第 2 轮 · 黎黄陂路/)).toBeVisible()
    await e.hover(dlg.getByText(/第 2 轮 · 黎黄陂路/), 1000)
    await e.hover(dlg.getByText(/第 1 轮 · 巴公房子/), 1000)
    await e.click(dlg.getByRole('button', { name: '切换到此版本' }).first(), 800)
    if (await dlg.isVisible()) await e.click(dlg.getByRole('button', { name: '关闭' }))
    await expect(page.getByTestId(BADGE)).toHaveCount(3, { timeout: 30_000 })
    await e.hover(page.locator('.dcard').first(), 1200)
  })

  await e.seg('judge', async () => {
    await page.evaluate((s) => localStorage.setItem('sp.session', s!), demo)
    await page.goto('/judge#cases')
    await expect(page.locator('.jp-sess .chip.ok')).toBeVisible({ timeout: 30_000 })
    await judgeRun(e, page, '22-02')
  })
  await e.stop()
})
