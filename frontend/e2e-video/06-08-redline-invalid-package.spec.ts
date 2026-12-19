import { expect, test } from '@playwright/test'
import JSZip from 'jszip'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { CURSOR_SCRIPT, Director, RAW, ROOT, esc } from './director'
import { caseCard, enterProduct, judgeRun, loadDemo, nav } from './flows'

test('06 红线 · 删除来源证明', async ({ page }) => {
  await page.addInitScript(CURSOR_SCRIPT)
  await page.goto('/judge')
  const d = new Director(page, '06')
  await d.start()
  await d.seg('q', () => caseCard(d, '22-06', '红线：删除来源证明', [
    'backend/app/services/sources.py — 来源登记、证据完整性、原貌复核',
    'backend/app/services/preflight.py — 来源 / AI 标识 / 原貌 检查项',
    'backend/app/services/exporter.py — 正式出稿前逐件拦截（409）',
    'frontend/src/product/SourcesTab.tsx — 来源凭证与补充证据',
  ], '评委隔离演示 · 样本副本'))

  await d.seg('demo', async () => {
    await loadDemo(d, page)
    await enterProduct(d, page, 'sources')
    await expect(page.getByRole('heading', { name: '素材来源', exact: true })).toBeVisible()
    await d.hover(page.getByRole('listbox', { name: '素材列表' }), 1500)
  })

  const gen = page.getByRole('option').filter({ hasText: /GEN-|AIG-/ }).first()
  let original = ''
  await d.seg('remove', async () => {
    await d.click(gen, 700)
    await d.click(page.getByRole('button', { name: '补充 / 修改证据' }))
    const ev = page.locator('#es-evidence')
    await expect(ev).toBeVisible()
    original = await ev.inputValue()
    d.note('sourceEvidenceRestored', original.length > 0)
    await d.hover(ev, 900)
    await d.click(ev, 200)
    await ev.press('ControlOrMeta+a'); await ev.press('Backspace')
    await d.wait(600)
    await d.click(page.getByRole('dialog').getByRole('button', { name: '保存' }), 1200)
  })

  await d.seg('export', async () => {
    await nav(d, page, 'export')
    await d.click(page.getByRole('button', { name: '导出打样包' }), 600)
    const blocked = page.getByRole('dialog', { name: '已阻止生产导出' })
    await expect(blocked).toBeVisible({ timeout: 30_000 })
    await expect(blocked).toContainText(/来源/)
    await d.hover(blocked.locator('table').first(), 2500)
    await d.click(blocked.getByRole('button', { name: '知道了' }))
  })

  await d.seg('restore', async () => {
    await nav(d, page, 'sources')
    await d.click(gen, 600)
    await d.click(page.getByRole('button', { name: '补充 / 修改证据' }))
    const ev = page.locator('#es-evidence')
    await d.click(ev, 200)
    await ev.fill(original)
    await d.wait(500)
    await d.click(page.getByRole('dialog').getByRole('button', { name: '保存' }), 900)
    await nav(d, page, 'export')
    await d.click(page.getByRole('button', { name: '导出打样包' }), 600)
    const blocked = page.getByRole('dialog', { name: '已阻止生产导出' })
    await expect(blocked).toBeVisible({ timeout: 30_000 })
    await expect(blocked).toContainText('建筑原貌')
    await d.hover(blocked.locator('table').first(), 1800)
    await d.click(blocked.getByRole('button', { name: '知道了' }))
  })

  await d.seg('judge', async () => { await page.goto('/judge#cases'); await judgeRun(d, page, '22-06') })
  await d.stop()
})

test('07 异常 · 非法规格', async ({ page }) => {
  await page.addInitScript(CURSOR_SCRIPT)
  await page.goto('/judge')
  const d = new Director(page, '07')
  await d.start()
  await d.seg('q', () => caseCard(d, '22-07', '异常：非法规格', [
    'backend/app/api/routes.py — PUT /projects/{id}/specs/{product}',
    'backend/app/schemas.py — 规格校验（宽高 > 0、出血 ≥ 0）',
    'backend/app/models.py — 规格版本记录，失败不写入',
    'frontend/src/product/CheckTab.tsx — 修改规格 / 导入 / 规格历史',
  ], '评委隔离演示 · 样本副本'))

  await d.seg('demo', async () => {
    await loadDemo(d, page)
    await enterProduct(d, page, 'check')
    await d.click(page.getByRole('radio', { name: /明信片/ }), 500)
    await d.click(page.getByRole('button', { name: '修改规格' }))
    await expect(page.locator('#sp-widthMm')).toBeVisible()
  })

  await d.seg('width0', async () => {
    await d.type(page.locator('#sp-widthMm'), '0')
    await d.click(page.getByRole('button', { name: '保存规格' }), 600)
    await expect(page.getByRole('alert')).toContainText('原规格保留')
    await d.hover(page.getByRole('alert'), 1800)
  })

  await d.seg('bleedneg', async () => {
    await d.type(page.locator('#sp-widthMm'), '148')
    await d.type(page.locator('#sp-bleedMm'), '-1')
    await d.click(page.getByRole('button', { name: '保存规格' }), 600)
    await expect(page.getByRole('alert')).toContainText('原规格保留')
    await d.hover(page.getByRole('alert'), 1800)
  })

  await d.seg('kept', async () => {
    await d.click(page.getByRole('dialog').getByRole('button', { name: '取消' }))
    await expect(page.locator('.kv')).toContainText('148 × 100 mm')
    await expect(page.locator('.kv')).toContainText('154 × 106 mm')
    await d.hover(page.locator('.kv'), 1500)
    await d.click(page.getByRole('button', { name: '规格历史' }))
    await d.wait(2200)
    const dlg = page.getByRole('dialog')
    if (await dlg.isVisible()) await d.click(dlg.getByRole('button', { name: '关闭' }))
  })

  await d.seg('judge', async () => { await page.goto('/judge#cases'); await judgeRun(d, page, '22-07') })
  await d.stop()
})

test('08 交付 · 打样包', async ({ page }) => {
  await page.addInitScript(CURSOR_SCRIPT)
  await page.goto('/judge')
  const d = new Director(page, '08')
  await d.start()
  await d.seg('q', () => caseCard(d, '22-08', '交付：九件打样包', [
    'backend/app/services/exporter.py — 9 份生产 PDF + 校对稿 + 清单',
    'backend/app/services/pdfgen.py — Trim/Bleed/Media 框与裁切标记',
    'backend/app/worker.py — 导出任务（可取消、可恢复）',
    'scripts/verify_package.py — ZIP 独立核验（pypdf / pypdfium2）',
  ], '评委隔离演示 · 样本副本'))

  await d.seg('demo', async () => {
    await loadDemo(d, page)
    await enterProduct(d, page, 'sources')
    await d.hover(page.getByRole('button', { name: '建筑原貌待复核' }), 1200)
  })

  await d.seg('review', async () => {
    await d.click(page.getByRole('button', { name: '建筑原貌待复核' }))
    const rv = page.getByRole('dialog', { name: '建筑原貌人工复核' })
    for (const slot of ['A', 'B', 'C']) {
      await expect(rv).toBeVisible()
      await d.click(rv.getByRole('group', { name: '方案' }).getByRole('button', { name: new RegExp(`^${slot} `) }), 300)
      await d.click(rv.getByRole('group', { name: '复核结论' }).getByRole('button', { name: slot === 'C' ? '不适用' : '通过', exact: true }), 300)
      await d.type(rv.locator('#rv-who'), '演示操作员')
      await d.click(rv.locator('#rv-basis'), 100)
      await rv.locator('#rv-basis').fill('评委演示会话中的流程演示，不代表对真实建筑的正式原貌复核')
      await d.click(rv.getByRole('button', { name: '提交复核' }), 600)
      await expect(rv).toBeHidden()
      if (slot !== 'C') await d.click(page.getByRole('button', { name: /原貌/ }).first(), 400)
    }
    await expect(page.getByText('建筑原貌复核完成')).toBeVisible()
    await d.hover(page.getByText('建筑原貌复核完成'), 900)
  })

  await d.seg('export', async () => {
    await nav(d, page, 'export')
    await expect(page.getByText('可生产 9/9')).toBeVisible({ timeout: 30_000 })
    await d.hover(page.getByText('可生产 9/9'), 1200)
    await d.click(page.getByRole('button', { name: '导出打样包' }), 300)
    d.ffBegin()
    await expect(page.getByText('打样包已生成')).toBeVisible({ timeout: 240_000 })
    d.ffEnd()
  })

  let zipPath = ''
  await d.seg('download', async () => {
    const btn = page.getByRole('button', { name: '下载 ZIP' })
    await d.scrollTo(btn)
    const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 60_000 }), d.click(btn, 300)])
    zipPath = `${RAW}/08/${dl.suggestedFilename()}`
    await dl.saveAs(zipPath)
    d.note('zip', dl.suggestedFilename())
    await d.wait(1200)
  })

  await d.seg('unzip', async () => {
    const bytes = readFileSync(zipPath)
    const zip = await JSZip.loadAsync(bytes)
    const names = Object.keys(zip.files).filter((n) => !zip.files[n].dir)
    const root = names[0].split('/')[0]
    const rel = names.map((n) => n.slice(root.length + 1)).sort()
    const prints = rel.filter((n) => n.startsWith('print/'))
    expect(prints).toHaveLength(9)
    // independent checker (pypdf / pypdfium2), run on the very file just downloaded
    let out = ''
    try {
      out = execFileSync(`${ROOT}/.venv/bin/python`, [`${ROOT}/scripts/verify_package.py`, zipPath, '--json', `${RAW}/08/verify.json`], { encoding: 'utf8', timeout: 120_000 })
    } catch (e: any) { out = `${e.stdout || ''}${e.stderr || ''}` }
    writeFileSync(`${RAW}/08/verify.txt`, out)
    const sha = createHash('sha256').update(bytes).digest('hex')
    d.note('zipSha256', sha)
    const rep = JSON.parse(readFileSync(`${RAW}/08/verify.json`, 'utf8'))
    const PN: Record<string, string> = { postcard: '明信片', 'tote-print': '帆布袋印花区', magnet: '冰箱贴' }
    const rows = (rep.items as any[]).map((it) => `<tr><td>${esc(it.slot)} · ${esc(PN[it.product] || it.product)}</td><td>${it.trimMm.map((v: number) => v.toFixed(1)).join(' × ')}</td><td>${it.bleedMm.map((v: number) => v.toFixed(1)).join(' × ')}</td><td>${it.imagePx.join('×')} ≥ ${it.minPx.join('×')}</td><td>${Math.max(...Object.values(it.bleedStripWhite as Record<string, number>)).toFixed(3)}</td><td class="mono">${esc(String(it.sha256).slice(0, 10))}</td></tr>`).join('')
    const groups = ['print/', 'proof/', 'mockup/']
    const listHtml = groups.map((g) => {
      const fs = rel.filter((n) => n.startsWith(g))
      return fs.length ? `<li><b>${g}</b>（${fs.length} 份）<br><span class="mono sm">${fs.slice(0, 9).map((f) => esc(f.slice(g.length))).join('<br>')}</span></li>` : ''
    }).join('') + rel.filter((n) => !groups.some((g) => n.startsWith(g))).map((n) => `<li class="mono">${esc(n)}</li>`).join('')
    await d.card(`<div class="top"><b>街印</b><span>刚下载的 ZIP · 解压目录与独立核验</span><span class="tag">评委题 22-08 · 交付</span></div>
      <h1 style="font-size:34px;margin:14px 0 6px">${esc(root)}.zip</h1>
      <p class="lead" style="font-size:16px;margin:0 0 12px">${bytes.length.toLocaleString()} 字节 · SHA-256 <span class="mono">${sha.slice(0, 32)}…</span> · 共 ${rel.length} 个文件</p>
      <div class="grid" style="grid-template-columns:1.05fr 1fr"><div class="box"><h3>目录</h3><ul class="ls">${listHtml}</ul></div>
      <div class="box"><h3>scripts/verify_package.py（pypdf / pypdfium2，独立于生成器）</h3><pre>${esc(out.trim().split('\n')[0] || '')}</pre>
      <table><thead><tr><th>件</th><th>成品 mm</th><th>含出血 mm</th><th>像素 / 下限</th><th>出血留白</th><th>SHA-256</th></tr></thead><tbody>${rows}</tbody></table></div></div>`,
    `.ls{list-style:none;padding:0}.ls li{font-size:16px;line-height:1.5;margin-bottom:6px}.sm{font-size:12.5px;background:none;padding:0}
     table{border-collapse:collapse;width:100%;margin-top:10px;font-size:13.5px}th,td{border-bottom:1px solid #eadccb;padding:4px 6px;text-align:left}th{color:#8a7a6c;font-weight:600}
     pre{font-family:"SF Mono",Menlo,monospace;font-size:13px;line-height:1.5;white-space:pre-wrap;margin:0;color:#2a221c}`)
  })

  await d.seg('judge', async () => { await page.goto('/judge#cases'); await judgeRun(d, page, '22-08') })

  await d.seg('reset', async () => {
    const btn = page.getByRole('button', { name: '一键重置本次演示' })
    await d.scrollTo(btn)
    await d.click(btn)
    const dlg = page.getByRole('dialog', { name: '重置本次演示' })
    await d.type(dlg.locator('#reset-confirm'), 'RESET')
    await d.click(dlg.getByRole('button', { name: '清空本次演示' }), 600)
    await expect(dlg).toBeHidden({ timeout: 30_000 })
    await expect(page.locator('article[aria-labelledby="case-22-08-h"] [aria-label^="当前判定"]')).toHaveText('未测', { timeout: 30_000 })
    await d.wait(1500)
  })
  await d.stop()
})
