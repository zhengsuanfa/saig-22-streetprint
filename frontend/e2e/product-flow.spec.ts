import JSZip from 'jszip'
import { readFileSync } from 'node:fs'
import { apiJson, expect, makePng, newProject, pdfBoxes, save, sha256, test } from './helpers'

// E2E-01: whole designer flow through the real UI against the isolated test stack.
// theme → 3 designs → slot retry/lock/version switch → placement edits persisted → spec edit/invalid → proof PDF →
// own-photo upload (+ fake-type rejection) → blocked export → architecture review → 9-PDF ZIP parsed independently.
test('E2E-01 设计师完整链路：生成 → 套用 → 检查 → 来源 → 导出并解析 ZIP', async ({ page, problems }, info) => {
  test.slow()
  info.annotations.push({ type: 'allow-failed-requests', description: '包含预期的 409/415/422' })
  const pid = await newProject(page, '巴公房子', ['红砖', '阳台', '梧桐'], '保留街角轮廓与铁艺阳台，突出砖墙的肌理。')

  // three designs with three different names/images
  const cards = page.locator('.dcard')
  await expect(cards).toHaveCount(3)
  const srcs = await page.locator('.dcard .art img').evaluateAll((els) => els.map((e) => (e as HTMLImageElement).src))
  expect(new Set(srcs).size).toBe(3)
  await expect(page.getByText('程序生成 · 非 AI').first()).toBeVisible()

  // lock A, regenerate B alone, A keeps its version
  await page.getByRole('button', { name: 'A 更多操作' }).click()
  await page.getByRole('menuitem', { name: '锁定' }).click()
  await expect(page.getByText('已锁定').first()).toBeVisible()
  await page.getByRole('button', { name: 'B 更多操作' }).click()
  await page.getByRole('menuitem', { name: '重新生成此方案' }).click()
  await expect(page.locator('.dcard').nth(1).getByText('v2')).toBeVisible({ timeout: 60_000 })
  await expect(page.locator('.dcard').nth(0).getByText('v1')).toBeVisible()
  // switch B back to v1 through version dialog
  await page.getByRole('button', { name: 'B 更多操作' }).click()
  await page.getByRole('menuitem', { name: /版本与生成记录/ }).click()
  const dlg = page.getByRole('dialog')
  await expect(dlg.getByText('seed / 请求 ID').first()).toBeVisible()
  await dlg.getByRole('button', { name: '切换到此版本' }).first().click()
  await expect(page.getByText('已切换版本')).toBeVisible()
  await expect(page.locator('.dcard').nth(1).getByText('v1')).toBeVisible()

  // ---- apply: change postcard scale, persisted on server and after reload; undo; center; reset
  await page.locator('.foot').getByRole('button', { name: '套用到商品' }).click()
  await expect(page.getByRole('heading', { name: '商品预览' })).toBeVisible()
  await expect(page.getByText('已套用 9 件')).toBeVisible()
  const scale = page.getByLabel('缩放百分比')
  await scale.fill('130')
  await expect(page.getByText('已保存')).toBeVisible({ timeout: 10_000 })
  let pls = (await apiJson(page, 'GET', `/api/v1/projects/${pid}/placements`)).json as any[]
  const pc = pls.find((p) => p.slot === 'A' && p.product === 'postcard')
  expect(pc.scaleX).toBeCloseTo(1.3, 3)
  await page.reload()
  await expect(page.getByLabel('缩放百分比')).toHaveValue('130')
  await page.getByRole('button', { name: '撤销' }).click()
  await expect(page.getByLabel('缩放百分比')).toHaveValue('100')
  await page.locator('#ox').fill('8')
  await expect(page.getByText('8.0 mm')).toBeVisible()
  await page.getByRole('button', { name: '居中' }).click()
  await expect(page.getByText('已居中')).toBeVisible()
  pls = (await apiJson(page, 'GET', `/api/v1/projects/${pid}/placements`)).json as any[]
  expect(pls.find((p) => p.id === pc.id).offsetXMm).toBe(0)
  await page.getByRole('button', { name: '平面' }).click()
  await expect(page.getByText('拖动画面可移动图案')).toBeVisible()
  await page.getByRole('button', { name: '重置位置' }).click()
  await expect(page.getByText('已重置位置')).toBeVisible()

  // ---- check: invalid spec rejected and kept, valid spec saved, proof PDF parsed independently
  await page.locator('.foot').getByRole('button', { name: '印刷检查' }).click()
  await expect(page.getByRole('heading', { name: '印刷检查' })).toBeVisible()
  await page.getByRole('button', { name: '修改规格' }).click()
  await page.locator('#sp-bleedMm').fill('-1')
  await page.getByRole('button', { name: '保存规格' }).click()
  await expect(page.getByRole('alert')).toContainText('原规格保留')
  await page.getByRole('button', { name: '取消' }).click()
  await expect(page.locator('.kv')).toContainText('154 × 106 mm')
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 45_000 }), page.getByRole('button', { name: '下载校对稿 PDF' }).click()])
  const proofBytes = readFileSync((await dl.path())!)
  const proof = await pdfBoxes(proofBytes)
  expect(Math.abs(proof.trim[0] - 148)).toBeLessThanOrEqual(0.1)
  expect(Math.abs(proof.bleed[0] - 154)).toBeLessThanOrEqual(0.1)
  expect(Math.abs(proof.bleed[1] - 106)).toBeLessThanOrEqual(0.1)
  save(info, 'proof-postcard.pdf', proofBytes)
  await expect(page.locator('.checklist')).toContainText('建筑原貌复核')

  // ---- sources: reject a fake PNG, accept a real own photo, export CSV
  await page.getByRole('navigation').getByRole('button', { name: '素材来源' }).click()
  await expect(page.getByRole('heading', { name: '素材来源', exact: true })).toBeVisible()
  await expect(page.getByRole('option', { name: /GEN-001/ })).toBeVisible()
  await page.getByRole('button', { name: '上传素材' }).click()
  await page.locator('#up-file').setInputFiles({ name: 'fake.png', mimeType: 'image/png', buffer: Buffer.from('this is not an image at all, just text pretending') })
  await page.locator('#up-title').fill('伪装成 PNG 的文本')
  await page.locator('#up-author').fill('测试')
  await page.getByRole('button', { name: '上传并登记' }).click()
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText(/类型|格式|图片/)
  await page.locator('#up-file').setInputFiles({ name: 'corner.png', mimeType: 'image/png', buffer: await makePng(page) })
  await page.locator('#up-title').fill('转角立面（测试自摄）')
  await page.getByRole('button', { name: '上传并登记' }).click()
  await expect(page.getByText(/已登记 OWN-/)).toBeVisible()
  await page.getByRole('button', { name: /自有拍摄/ }).click()
  await expect(page.getByRole('option', { name: /OWN-001/ })).toBeVisible()
  const [csvDl] = await Promise.all([page.waitForEvent('download', { timeout: 45_000 }), page.getByRole('button', { name: '导出来源表' }).click()])
  const csv = readFileSync((await csvDl.path())!, 'utf8')
  expect(csv).toContain('作品ID,主题,方案,来源类型')
  save(info, 'sources.csv', csv)

  // ---- export: blocked by pending architecture review → review all three → 9 PDFs
  await page.locator('.foot').getByRole('button', { name: '打样导出' }).click()
  await expect(page.getByRole('heading', { name: '打样包' })).toBeVisible()
  await page.getByRole('button', { name: '导出打样包' }).click()
  const blocked = page.getByRole('dialog', { name: '已阻止生产导出' })
  await expect(blocked).toBeVisible()
  await expect(blocked).toContainText('建筑原貌复核')
  await blocked.getByRole('button', { name: '知道了' }).click()

  await page.getByRole('navigation').getByRole('button', { name: '素材来源' }).click()
  await page.getByRole('button', { name: '建筑原貌待复核' }).click()
  const rv = page.getByRole('dialog', { name: '建筑原貌人工复核' })
  for (const slot of ['A', 'B', 'C']) {
    await rv.getByRole('group', { name: '方案' }).getByRole('button', { name: new RegExp(`^${slot} `) }).click()
    await rv.getByRole('group', { name: '复核结论' }).getByRole('button', { name: slot === 'C' ? '不适用' : '通过', exact: true }).click()
    await rv.locator('#rv-who').fill('测试复核员')
    await rv.locator('#rv-basis').fill('OWN-001 自摄立面照片，对照窗洞与转角比例')
    await rv.getByRole('button', { name: '提交复核' }).click()
    await expect(rv).toBeHidden()
    if (slot !== 'C') await page.getByRole('button', { name: /原貌/ }).first().click()
  }
  await expect(page.getByText('建筑原貌复核完成')).toBeVisible()

  await page.getByRole('navigation').getByRole('button', { name: '打样导出' }).click()
  await expect(page.getByText('可生产 9/9')).toBeVisible()
  await page.getByRole('button', { name: '导出打样包' }).click()
  await expect(page.getByText('打样包已生成')).toBeVisible({ timeout: 120_000 })
  const [zipDl] = await Promise.all([page.waitForEvent('download', { timeout: 45_000 }), page.getByRole('button', { name: '下载 ZIP' }).click()])
  expect(zipDl.suggestedFilename()).toMatch(/\.zip$/)
  const zipBytes = readFileSync((await zipDl.path())!)
  save(info, 'package.zip', zipBytes)
  const zip = await JSZip.loadAsync(zipBytes)
  const names = Object.keys(zip.files).filter((n) => !zip.files[n].dir)
  const root = names[0].split('/')[0]
  const rel = names.map((n) => n.slice(root.length + 1))
  const prints = rel.filter((n) => /^print\/.+\.pdf$/.test(n))
  expect(prints).toHaveLength(9)
  expect(rel.filter((n) => n.startsWith('proof/'))).toHaveLength(9)
  for (const f of ['素材来源表.csv', '规格清单.csv', 'manifest.json', '打样说明.md', 'checksums.sha256']) expect(rel).toContain(f)
  const read = (n: string) => zip.file(`${root}/${n}`)!
  const manifest = JSON.parse(await read('manifest.json').async('string'))
  expect(manifest.items).toHaveLength(9)
  const productOf: Record<string, string> = Object.fromEntries(manifest.items.map((i: any) => [i.file, i.product]))
  const expected: Record<string, [number, number, number, number]> = { postcard: [148, 100, 154, 106], 'tote-print': [200, 240, 206, 246], magnet: [60, 60, 66, 66] }
  const sums = Object.fromEntries((await read('checksums.sha256').async('string')).trim().split('\n').map((l) => { const [h, ...rest] = l.split('  '); return [rest.join('  '), h] }))
  for (const n of rel.filter((x) => x !== 'checksums.sha256')) expect(sums[n], `checksum for ${n}`).toBe(sha256(await read(n).async('uint8array')))
  for (const n of prints) {
    const b = await pdfBoxes(await read(n).async('uint8array'))
    const [tw, th, bw, bh] = expected[productOf[n]]
    expect(b.pages).toBe(1)
    expect(Math.abs(b.trim[0] - tw)).toBeLessThanOrEqual(0.1)
    expect(Math.abs(b.trim[1] - th)).toBeLessThanOrEqual(0.1)
    expect(Math.abs(b.bleed[0] - bw)).toBeLessThanOrEqual(0.1)
    expect(Math.abs(b.bleed[1] - bh)).toBeLessThanOrEqual(0.1)
    expect(b.media[0]).toBeGreaterThan(bw)
  }
  const specCsv = await read('规格清单.csv').async('string')
  for (const px of ['1819', '1252', '2434', '2906', '780']) expect(specCsv).toContain(px)
  const srcRows = (await read('素材来源表.csv').async('string')).replace(/^\uFEFF/, '').trim().split(/\r?\n/)
  expect(srcRows[0]).toBe('作品ID,主题,方案,来源类型,作者或模型版本,生成任务或公有领域依据,证据链接或相对路径,SHA256,取得时间,使用范围,AI标识,原貌审核人,审核状态')
  expect(srcRows.length - 1).toBeGreaterThanOrEqual(9)
  for (const it of manifest.items) expect(srcRows.some((r: string) => r.startsWith(`${it.itemId},`))).toBe(true)
  info.attachments.push({ name: 'zip-entries.json', contentType: 'application/json', body: Buffer.from(JSON.stringify(names, null, 1)) })
  expect(problems.pageErrors).toEqual([])
})

// E2E-09: changing the theme must not silently reuse the previous theme's elements (reported: 江汉路 generated with
// 巴公房子's 红砖、阳台、梧桐 and came out looking like 巴公房子). Generation is blocked until the user clears, rewrites
// or explicitly keeps them; the new elements reach the saved project and the generation.
test('E2E-09 换主题后旧元素不被静默沿用：提示、阻止生成、清空或保留后再生成', async ({ page }) => {
  test.slow()
  const pid = await newProject(page, '巴公房子', ['红砖', '阳台', '梧桐'])
  const gens: string[] = []
  page.on('request', (r) => { if (r.method() === 'POST' && /\/generations$/.test(r.url())) gens.push(r.url()) })

  await page.locator('#theme').fill('江汉路')
  const stale = page.getByTestId('motif-stale')
  await expect(stale).toContainText('上一个主题「巴公房子」')
  await page.getByRole('button', { name: '重新生成', exact: true }).click()
  await expect(page.getByRole('alert').filter({ hasText: '提取元素仍是「巴公房子」的' })).toBeVisible()
  expect(gens).toEqual([])

  // explicitly keeping them is allowed; a further theme change warns again
  await stale.getByRole('button', { name: '仍用这些元素' }).click()
  await expect(stale).toBeHidden()
  await page.locator('#theme').fill('黎黄陂路')
  await expect(stale).toContainText('上一个主题「江汉路」')
  await stale.getByRole('button', { name: '清空元素' }).click()
  await expect(stale).toBeHidden()
  await expect(page.getByRole('button', { name: /^删除元素/ })).toHaveCount(0)
  await page.locator('#motif-in').fill('钟楼')
  await page.getByRole('button', { name: '添加元素' }).click()
  await expect(page.getByText('三套图案已生成')).toBeHidden({ timeout: 20_000 }) // the first generation's toast
  const req = page.waitForRequest((r) => r.method() === 'POST' && /\/generations$/.test(r.url()))
  await page.getByRole('button', { name: '重新生成', exact: true }).click()
  await req
  await expect(page.getByText('三套图案已生成')).toBeVisible({ timeout: 90_000 })
  expect(gens).toHaveLength(1)
  const p = await apiJson(page, 'GET', `/api/v1/projects/${pid}`)
  expect(p.json.theme).toBe('黎黄陂路')
  expect(p.json.motifs).toEqual(['钟楼'])
})

// E2E-10: the AI prompt is visible and editable per style. The preview is the server's exact body for the current form;
// an edited body reaches the stored revision and the version record (test stub = AI path in the test env); the fixed
// safety clauses are still appended; procedural generation shows no prompt editor.
test('E2E-10 提示词可自定义：按套查看与修改，生成记录用改后的提示词，固定约束仍附加', async ({ page }) => {
  test.slow()
  const pid = await newProject(page, '江汉路', ['红砖'])
  await expect(page.getByTestId('prompt-editor')).toHaveCount(0)
  await page.locator('#provider').selectOption('test-stub')
  const editor = page.getByTestId('prompt-editor')
  await expect(editor.locator('#prompt-A')).toHaveValue(/主题：江汉路（武汉 江岸区）.*元素：红砖/) // the project's own location, not a fixed one
  await expect(editor).toContainText('服务端固定附加（不可删除）：必须尊重历史建筑原貌')
  const custom = '江汉关大楼，钟楼与花岗岩立柱，街角透视，朱砂木刻'
  await editor.locator('#prompt-A').fill(custom)
  await expect(editor.getByText('已自定义', { exact: true })).toHaveCount(1)
  // empty prompt is refused, restore brings the template back
  await editor.locator('#prompt-B').fill('')
  await page.getByRole('button', { name: '重新生成', exact: true }).click()
  await expect(editor.getByRole('alert')).toContainText('提示词至少 4 个字')
  await editor.getByRole('button', { name: '恢复默认' }).nth(1).click()
  await expect(editor.locator('#prompt-B')).toHaveValue(/主题：江汉路（武汉 江岸区）/)
  await expect(page.getByText('三套图案已生成')).toBeHidden({ timeout: 20_000 })
  const req = page.waitForRequest((r) => r.method() === 'POST' && /\/generations$/.test(r.url()))
  await page.getByRole('button', { name: '重新生成', exact: true }).click()
  expect((await req).postDataJSON()).toMatchObject({ provider: 'test-stub', prompts: { A: custom } })
  await expect(page.getByText('三套图案已生成')).toBeVisible({ timeout: 90_000 })
  const proj = await apiJson(page, 'GET', `/api/v1/projects/${pid}`)
  const rev = await apiJson(page, 'GET', `/api/v1/revisions/${proj.json.activeRevisionId}`)
  expect(rev.json.params.prompts).toEqual({ A: custom })
  const a = rev.json.designs.find((d: { slot: string }) => d.slot === 'A')
  expect(a.activeVersion.promptSummary.startsWith(`${custom}；`)).toBe(true)
  expect(a.activeVersion.promptSummary).toContain('画面无文字')
  await page.locator('#provider').selectOption('procedural')
  await expect(page.getByTestId('prompt-editor')).toHaveCount(0)
})
