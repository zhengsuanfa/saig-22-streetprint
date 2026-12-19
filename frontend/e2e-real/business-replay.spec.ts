import { expect, test } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import JSZip from 'jszip'
import { consoleCollector } from './console'

const REPO = join(process.cwd(), '..')
const OUT = process.env.SAIG_EVIDENCE_DIR || join(REPO, 'evidence', 'saig')
const ZIP_DIR = join(REPO, 'evidence', 'test-runs', 'saig-business')
const PID = process.env.SAIG_REAL_REPLAY_PROJECT || ''
const TOKEN = process.env.SAIG_REAL_REPLAY_TOKEN || ''

// REAL-02R: replays the browser part of REAL-02 on the project REAL-02 already generated with SAIG (no new gateway
// calls): open the 3 AI designs → formal export refused by the architecture review (expected 409) → proof package
// with 9 print PDFs, with the same console filter as REAL-02. Run through scripts/replay_real02.py, which hands over a
// short-lived token for that project's owner (never printed) and removes it afterwards.
test.skip(!PID || !TOKEN, '只经 scripts/replay_real02.py 运行（需要已生成的 REAL-02 项目与临时令牌）')

test('REAL-02R 复用已生成的 AI 项目：正式出稿被拦截（预期 409）→ 校验包 9 份 PDF，控制台过滤有效，无新 SAIG 调用', async ({ page }) => {
  test.setTimeout(600_000)
  mkdirSync(OUT, { recursive: true }); mkdirSync(ZIP_DIR, { recursive: true })
  const cons = consoleCollector()
  page.on('console', cons.onConsole)
  const H = { Authorization: `Bearer ${TOKEN}` }
  const callsBefore = (await (await page.request.get('/api/v1/ai/status')).json()).calls

  await page.goto('/judge')
  await page.evaluate((t) => localStorage.setItem('sp.session', JSON.stringify({ token: t, role: 'designer', label: 'REAL-02 复测' })), TOKEN)
  await page.goto(`/?project=${PID}&tab=create`)
  await expect(page.getByTestId('badge-ai')).toHaveCount(3, { timeout: 60_000 })
  await expect(page.getByTestId('badge-procedural')).toHaveCount(0)

  const proj = await (await page.request.get(`/api/v1/projects/${PID}`, { headers: H })).json()
  const pf = await (await page.request.post(`/api/v1/projects/${PID}/preflight`, { headers: H })).json()
  const blockingIds = new Set<string>()
  for (const it of pf.items) for (const c of it.checks) if (c.blocking) blockingIds.add(c.id)
  expect([...blockingIds]).toEqual(['architecture'])

  await page.getByRole('navigation').getByRole('button', { name: '打样导出' }).click()
  await expect(page.getByRole('heading', { name: '打样包' })).toBeVisible()
  const formal = page.waitForResponse((r) => r.url().includes(`/projects/${PID}/exports`) && r.request().method() === 'POST')
  await page.getByRole('button', { name: '导出打样包' }).click()
  const formalRes = await formal
  expect(formalRes.status()).toBe(409)
  const blocked = page.getByRole('dialog', { name: '已阻止生产导出' })
  await expect(blocked).toContainText('建筑原貌复核')
  await blocked.getByRole('button', { name: '导出校验包（非正式出稿）' }).click()
  await expect(page.getByText(/最近一次校验包/)).toBeVisible({ timeout: 300_000 })
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 60_000 }), page.getByRole('button', { name: '下载 ZIP' }).click()])
  const zipPath = join(ZIP_DIR, dl.suggestedFilename())
  await dl.saveAs(zipPath)
  const zbytes = readFileSync(zipPath)
  const zip = await JSZip.loadAsync(zbytes)
  const root = Object.keys(zip.files)[0].split('/')[0]
  const prints = Object.keys(zip.files).filter((n) => n.startsWith(`${root}/print/`) && n.endsWith('.pdf'))
  expect(prints).toHaveLength(9)
  const manifest = JSON.parse(await zip.file(`${root}/manifest.json`)!.async('string'))
  expect(manifest.mode).toBe('proof')
  expect(manifest.items.every((m: any) => m.aiGenerated === true)).toBe(true)
  await page.waitForTimeout(500)

  const callsAfter = (await (await page.request.get('/api/v1/ai/status')).json()).calls
  writeFileSync(join(OUT, 'business-replay.json'), JSON.stringify({
    what: 'REAL-02R：复用 REAL-02 已生成的 SAIG 项目，只重放浏览器段（正式出稿 → 预期 409 拦截 → 校验包），核对控制台过滤；不产生新的 SAIG 调用',
    at: new Date().toISOString(), projectId: PID, theme: proj.theme,
    preflight: { status: pf.status, readyCount: pf.readyCount, total: pf.total, blockingCheckIds: [...blockingIds] },
    formalExport: { status: formalRes.status() },
    proofPackage: { file: dl.suggestedFilename(), localPath: zipPath.replace(REPO + '/', ''), bytes: zbytes.length, printPdfs: prints.length, mode: manifest.mode },
    console: { expected409Filtered: cons.expected.length, otherErrors: cons.errors },
    saigCalls: { before: callsBefore.total, after: callsAfter.total },
  }, null, 2))
  expect(cons.expected.length, 'the expected 409 must actually have been logged and filtered').toBeGreaterThan(0)
  expect(cons.errors).toEqual([])
  expect(callsAfter.total, 'replay must not call SAIG').toBe(callsBefore.total)
})
