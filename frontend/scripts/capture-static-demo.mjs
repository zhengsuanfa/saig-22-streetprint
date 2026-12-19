// Records the public static demo from a REAL local run (dev stack 5122/8122), for VITE_STATIC_DEMO=1 builds.
//
//   ../.venv/bin/python ../scripts/video/with_viewer_token.py prj_xxx -- node scripts/capture-static-demo.mjs
//
// A real Chrome opens the project through the real UI; every GET /api/* response the pages make is stored under
// static-demo/demo/ (JSON as-is, files as bytes) and indexed in static-demo/demo/manifest.json. The formal export is clicked so
// its real 409 rejection is stored too. File links inside JSON are rewritten to /demo/files/…; files over the size
// budget are not copied (the static client then says "本地运行可得"). The token comes from the environment and is
// never written to disk; the request log keeps no headers.
import { chromium } from '@playwright/test'
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { createHash } from 'node:crypto'

const BASE = process.env.DEMO_BASE || 'http://127.0.0.1:5122'
const PID = process.env.VIDEO_AI_PROJECT
const TOKEN = process.env.VIDEO_AI_TOKEN
const OUT = new URL('../static-demo/demo/', import.meta.url).pathname
const BUDGET = Number(process.env.DEMO_BUDGET_MB || 40) * 1e6
if (!PID || !TOKEN) { console.error('需经 scripts/video/with_viewer_token.py 运行'); process.exit(2) }

rmSync(OUT, { recursive: true, force: true })
mkdirSync(`${OUT}api`, { recursive: true }); mkdirSync(`${OUT}files`, { recursive: true })
const seen = new Map() // key -> { status, body:Buffer, type }
const browser = await chromium.launch({ channel: 'chrome' })
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
const page = await ctx.newPage()
page.on('response', async (r) => {
  const u = new URL(r.url())
  if (!u.pathname.startsWith('/api/')) return
  const m = r.request().method()
  const key = `${m} ${u.pathname}${u.search}`
  const keep = m === 'GET' ? r.status() < 400 : r.status() === 409 // only real rejections of write attempts
  if (!keep || seen.has(key)) return
  try { seen.set(key, { status: r.status(), body: await r.body(), type: r.headers()['content-type'] || '' }) } catch { /* redirected / no body */ }
})
await page.goto(`${BASE}/judge`)
await page.evaluate((t) => localStorage.setItem('sp.session', JSON.stringify({ token: t, role: 'designer', label: '设计师' })), TOKEN)
const settle = () => page.waitForLoadState('networkidle').catch(() => {})
const go = async (q) => { await page.goto(`${BASE}/?project=${PID}&${q}`); await settle(); await page.waitForTimeout(800) }

await page.goto(`${BASE}/`); await settle(); await page.waitForTimeout(1200) // landing: project list

await go('tab=create')
// version record + history (GETs only)
for (const slot of ['A', 'B', 'C']) {
  const more = page.getByRole('button', { name: `${slot} 更多操作` })
  if (await more.count()) { await more.click(); await page.getByRole('menuitem', { name: /版本与生成记录/ }).click(); await settle(); await page.keyboard.press('Escape') }
}
const hist = page.getByRole('button', { name: '历史版本' })
if (await hist.count()) { await hist.click(); await settle(); await page.keyboard.press('Escape') }
for (const slot of ['A', 'B', 'C']) for (const product of ['postcard', 'tote', 'magnet']) await go(`tab=apply&slot=${slot}&product=${product}`)
for (const slot of ['A', 'B', 'C']) for (const product of ['postcard', 'tote', 'magnet']) await go(`tab=check&slot=${slot}&product=${product}`)
await go('tab=sources')
await go('tab=export')
// the real formal-export rejection (409: architecture review pending) — nothing is written
const exp = page.getByRole('button', { name: '导出打样包' })
if (await exp.count()) { await exp.click(); await page.waitForTimeout(2500); await page.keyboard.press('Escape') }
await page.goto(`${BASE}/judge`); await settle(); await page.waitForTimeout(1500)
await page.evaluate(() => localStorage.removeItem('sp.session'))

// item PDFs of the latest export with items (the 9 PDFs + proofs), plus the fixture downloads — fetched as bytes
const H = { Authorization: `Bearer ${TOKEN}` }
const getJson = async (p) => (await page.request.get(`${BASE}${p}`, { headers: H })).json()
const exportsList = await getJson(`/api/v1/projects/${PID}/exports`)
const extra = []
for (const ex of exportsList) for (const it of ex.items || []) if (it.fileUrl) extra.push({ url: it.fileUrl, slot: it.slot, product: it.productKey || it.product || '', kind: it.kind || '' })
const fixtures = await getJson('/api/v1/judge/fixtures')
for (const f of fixtures) extra.push({ url: f.url, slot: '', product: 'fixture' })
// priority: fixtures, then slot A items, then the rest (until the size budget is used)
extra.sort((a, b) => (a.product === 'fixture' ? -1 : 0) - (b.product === 'fixture' ? -1 : 0) || (a.slot === 'A' ? -1 : 1) - (b.slot === 'A' ? -1 : 1))
for (const x of extra) {
  const u = new URL(x.url, BASE)
  const key = `GET ${u.pathname}${u.search}`
  if (seen.has(key)) continue
  const r = await page.request.get(u.toString(), { headers: H })
  if (r.ok()) seen.set(key, { status: r.status(), body: await r.body(), type: r.headers()['content-type'] || '' })
}
await browser.close()

// ---- write: files first (within budget), then JSON with rewritten links
const EXT = { 'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp', 'application/pdf': '.pdf', 'application/zip': '.zip', 'text/csv': '.csv', 'application/json': '.json', 'text/plain': '.txt' }
const fileId = (path) => (/^\/api\/v1\/(?:files|judge\/fixtures)\/([^/?]+)/.exec(path) || [])[1]
const files = new Map() // pathname -> served path
let used = 0; const skipped = []
const entries = [...seen.entries()]
const isFile = ([k, v]) => !/json/.test(v.type) || /\/judge\/fixtures\/./.test(k)
for (const [k, v] of entries.filter(isFile).sort((a, b) => a[1].body.length - b[1].body.length)) {
  const path = k.split(' ')[1]; const pn = path.split('?')[0]
  if (files.has(pn)) continue
  const ext = EXT[v.type.split(';')[0].trim()] || ''
  const name = `files/${(fileId(pn) || createHash('sha1').update(pn).digest('hex').slice(0, 16)).replace(/[^\w.-]/g, '_')}${ext && !fileId(pn)?.endsWith(ext) ? ext : ''}`
  if (used + v.body.length > BUDGET) { skipped.push(`${pn} ${(v.body.length / 1e6).toFixed(1)} MB`); continue }
  writeFileSync(`${OUT}${name}`, v.body); used += v.body.length; files.set(pn, `/demo/${name}`)
}
const rewrite = (txt) => txt.replace(/(?:https?:\/\/127\.0\.0\.1:\d+)?(\/api\/v1\/(?:files|judge\/fixtures)\/[^"?\s]+)(\?[^"\s]*)?/g, (m, pn) => files.get(pn) || `/demo/missing${pn}`)
const manifest = {}
let n = 0
for (const [k, v] of entries) {
  const path = k.split(' ')[1]; const pn = path.split('?')[0]
  if (isFile([k, v])) { if (files.has(pn)) manifest[k] = { file: files.get(pn).slice('/demo/'.length), status: v.status }; continue }
  const name = `api/${String(n++).padStart(3, '0')}.json`
  writeFileSync(`${OUT}${name}`, rewrite(v.body.toString('utf8')))
  manifest[k] = { file: name, status: v.status }
}
writeFileSync(`${OUT}manifest.json`, JSON.stringify(manifest, null, 1))
writeFileSync(`${OUT}README.txt`, `街印 #22 静态演示快照：${new Date().toISOString()} 从本机真实运行录制（项目 ${PID}）。\n共 ${Object.keys(manifest).length} 条接口响应，文件 ${(used / 1e6).toFixed(1)} MB。\n未打包（超出体积预算，本地运行可得）：\n${skipped.join('\n')}\n`)
console.log(`接口 ${Object.keys(manifest).length} 条，文件 ${files.size} 个 ${(used / 1e6).toFixed(1)} MB，未打包 ${skipped.length} 个`)
