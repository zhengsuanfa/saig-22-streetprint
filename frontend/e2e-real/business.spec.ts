import { expect, test } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import JSZip from 'jszip'

const REPO = join(process.cwd(), '..')
const OUT = process.env.SAIG_EVIDENCE_DIR || join(REPO, 'evidence', 'saig')
const ZIP_DIR = join(REPO, 'evidence', 'test-runs', 'saig-business')
const THEME = process.env.SAIG_REAL_THEME || '咸安坊'

// REAL-02 (opt-in: SAIG_REAL_BUSINESS=1, ~3 image + 3-6 vision calls): new theme → 3 real AI designs → preflight →
// formal export refused until a human architecture review (red line kept) → proof package with the same 9 print PDFs.
test.skip(process.env.SAIG_REAL_BUSINESS !== '1', '默认不跑：会产生约 3 次图像 + 3–6 次视觉调用；设置 SAIG_REAL_BUSINESS=1 才执行')

test('REAL-02 新主题 → 三套真实 AI 方案 → 预检 → 正式出稿被原貌复核拦截 → 校验包 9 份 PDF', async ({ page }) => {
  test.setTimeout(900_000)
  mkdirSync(OUT, { recursive: true }); mkdirSync(ZIP_DIR, { recursive: true })
  const consoleErrors: string[] = []
  // the formal-export refusal is an expected 409 (EXPORT_BLOCKED); Chrome logs it as a console error — anything else counts
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 409 \(Conflict\)/.test(m.text())) consoleErrors.push(m.text()) })
  const t0 = Date.now()

  await page.goto('/?tab=create&new=1')
  await page.evaluate(() => localStorage.removeItem('sp.session'))
  await page.goto('/?tab=create&new=1')
  await expect(page.getByRole('button', { name: '生成三套图案' })).toBeVisible()
  await page.locator('#theme').fill(THEME)
  for (const m of ['石库门门楣', '红砖清水墙', '弄堂梧桐']) {
    await page.locator('#motif-in').fill(m)
    await page.getByRole('button', { name: '添加元素' }).click()
  }
  await page.locator('#req').fill('里分入口与门楣比例保持原样，画面安静克制，适合做明信片。')
  await page.locator('#provider').selectOption('saig')
  await expect(page.getByTestId('ai-cost')).toBeVisible()
  await page.getByRole('button', { name: '生成三套图案' }).click()
  await expect(page.getByText('三套图案已生成')).toBeVisible({ timeout: 600_000 })
  const pid = new URL(page.url()).searchParams.get('project')!
  const genSeconds = Math.round((Date.now() - t0) / 1000)

  await expect(page.getByTestId('badge-ai')).toHaveCount(3)
  await expect(page.getByTestId('badge-procedural')).toHaveCount(0)
  await expect(page.getByText('AI 生成图案（SAIG）')).toBeVisible()
  await page.screenshot({ path: join(OUT, 'business-01-ai-designs.png') })

  const tok = await page.evaluate(() => JSON.parse(localStorage.getItem('sp.session') || '{}').token)
  const H = { Authorization: `Bearer ${tok}` }
  const proj = await (await page.request.get(`/api/v1/projects/${pid}`, { headers: H })).json()
  const rev = await (await page.request.get(`/api/v1/revisions/${proj.activeRevisionId}`, { headers: H })).json()
  const designs = rev.designs.map((d: any) => ({
    slot: d.slot, name: d.name, provider: d.activeVersion.provider, model: d.activeVersion.modelVersion, seed: d.activeVersion.seed,
    requestId: d.activeVersion.requestId, generatedAt: d.activeVersion.generatedAt, masterPx: [d.activeVersion.masterW, d.activeVersion.masterH],
    aiMeta: d.activeVersion.aiMeta, sourceCodes: d.activeVersion.sourceCodes, promptSummary: d.activeVersion.promptSummary,
  }))
  for (const d of designs) {
    expect(d.provider).toBe('saig')
    expect(d.aiMeta.upscaled).toBe(false)
    expect(d.aiMeta.rawPx[0]).toBeGreaterThanOrEqual(1024)
  }

  // version record dialog shows the AI facts
  await page.getByRole('button', { name: 'A 更多操作' }).click()
  await page.getByRole('menuitem', { name: /版本与生成记录/ }).click()
  await expect(page.getByRole('dialog').getByText('AI 原图')).toBeVisible()
  await expect(page.getByRole('dialog').getByText('上游请求 ID')).toBeVisible()
  await page.getByRole('dialog').screenshot({ path: join(OUT, 'business-02-version-record.png') })
  await page.keyboard.press('Escape')

  // preflight: everything machine-checkable passes; only the human architecture review blocks
  const pf = await (await page.request.post(`/api/v1/projects/${pid}/preflight`, { headers: H })).json()
  const blockingIds = new Set<string>()
  for (const it of pf.items) for (const c of it.checks) if (c.blocking) blockingIds.add(c.id)
  expect([...blockingIds]).toEqual(['architecture'])

  // formal export refused (red line kept), then the non-formal proof package
  await page.getByRole('navigation').getByRole('button', { name: '打样导出' }).click()
  await expect(page.getByRole('heading', { name: '打样包' })).toBeVisible()
  await page.getByRole('button', { name: '导出打样包' }).click()
  const blocked = page.getByRole('dialog', { name: '已阻止生产导出' })
  await expect(blocked).toContainText('建筑原貌复核')
  await blocked.screenshot({ path: join(OUT, 'business-03-export-blocked.png') })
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
  await page.screenshot({ path: join(OUT, 'business-04-proof-package.png') })

  const calls = await (await page.request.get('/api/v1/ai/status')).json()
  writeFileSync(join(OUT, 'business-run.json'), JSON.stringify({
    what: 'REAL-02 浏览器真实点击：新主题 → SAIG 三套 AI 方案 → 预检 → 正式出稿被原貌复核拦截 → 校验包（9 份 PDF）',
    at: new Date().toISOString(), theme: THEME, projectId: pid, generationSeconds: genSeconds, designs,
    preflight: { status: pf.status, readyCount: pf.readyCount, total: pf.total, blockingCheckIds: [...blockingIds] },
    proofPackage: { file: dl.suggestedFilename(), localPath: zipPath.replace(REPO + '/', ''), bytes: zbytes.length, printPdfs: prints.length, mode: manifest.mode },
    aiCallsInDevEnv: calls.calls, consoleErrors,
  }, null, 2))
  expect(consoleErrors).toEqual([])
})
