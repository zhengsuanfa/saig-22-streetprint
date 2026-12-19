import { expect, test as base } from '@playwright/test'
import type { Page, TestInfo } from '@playwright/test'
import { createHash } from 'node:crypto'
import { mkdirSync, writeFileSync } from 'node:fs'
import { PDFDocument, PDFName, PDFArray, PDFNumber } from 'pdf-lib'

export const OUT = process.env.E2E_OUT || 'test-results'

export interface Problems { console: string[]; failed: string[]; pageErrors: string[]; abortedByNavigation: string[] }

// Every test records browser console errors, uncaught page errors and failed/5xx API requests.
// Expected 4xx responses (validation, blocked export…) are recorded but only 5xx / network failures fail the test.
// One narrow exception: an API request still in flight when the *test itself* navigates the main frame
// (page.goto / reload) is cancelled by the browser with net::ERR_ABORTED. That is the old document being
// unloaded, not a server or network failure, so it is kept in `abortedByNavigation` (attached to the report)
// instead of `failed`. Any other abort, network error or 5xx still fails the test.
export const test = base.extend<{ problems: Problems }>({
  problems: async ({ page }, use, info) => {
    const p: Problems = { console: [], failed: [], pageErrors: [], abortedByNavigation: [] }
    let navGen = 0
    const issuedAt = new WeakMap<object, number>()
    page.on('request', (r) => {
      if (r.isNavigationRequest() && r.frame() === page.mainFrame()) navGen++
      else issuedAt.set(r, navGen)
    })
    page.on('console', (m) => { if (m.type() === 'error') p.console.push(m.text()) })
    page.on('pageerror', (e) => p.pageErrors.push(e.message))
    page.on('requestfailed', (r) => {
      if (!r.url().includes('/api/')) return
      const line = `FAILED ${r.method()} ${r.url()} ${r.failure()?.errorText}`
      const gen = issuedAt.get(r)
      if (r.failure()?.errorText === 'net::ERR_ABORTED' && gen !== undefined && navGen > gen) p.abortedByNavigation.push(line)
      else p.failed.push(line)
    })
    page.on('response', (r) => { if (r.url().includes('/api/') && r.status() >= 400) p.failed.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`) })
    await use(p)
    await info.attach('browser-problems.json', { body: JSON.stringify(p, null, 2), contentType: 'application/json' })
    expect(p.pageErrors, 'uncaught page errors').toEqual([])
    expect(p.failed.filter((x) => x.startsWith('5') || x.startsWith('FAILED')).filter((x) => !(info.annotations.some((a) => a.type === 'allow-failed-requests'))), '5xx / network failures').toEqual([])
  },
})
export { expect }

export function sha256(buf: Buffer | Uint8Array): string {
  return createHash('sha256').update(buf).digest('hex')
}

export function save(info: TestInfo, name: string, data: Buffer | string) {
  const dir = `${OUT}/e2e-files`
  mkdirSync(dir, { recursive: true })
  writeFileSync(`${dir}/${name}`, data)
}

const PT = 25.4 / 72
function box(doc: PDFDocument, key: string): [number, number] {
  const page = doc.getPage(0)
  const arr = page.node.lookup(PDFName.of(key), PDFArray)
  const n = arr.asArray().map((x) => (x as PDFNumber).asNumber())
  return [(n[2] - n[0]) * PT, (n[3] - n[1]) * PT]
}

// Independent PDF parse (pdf-lib, not the ReportLab generator): returns sizes in mm.
export async function pdfBoxes(bytes: Uint8Array) {
  const doc = await PDFDocument.load(bytes, { updateMetadata: false })
  return { pages: doc.getPageCount(), trim: box(doc, 'TrimBox'), bleed: box(doc, 'BleedBox'), media: box(doc, 'MediaBox') }
}

export async function newProject(page: Page, theme: string, motifs: string[], req = '') {
  await page.goto('/?tab=create&new=1')
  await expect(page.getByRole('button', { name: '生成三套图案' })).toBeVisible()
  await page.locator('#theme').fill(theme)
  for (const m of motifs) {
    await page.locator('#motif-in').fill(m)
    await page.getByRole('button', { name: '添加元素' }).click()
  }
  if (req) await page.locator('#req').fill(req)
  await page.getByRole('button', { name: '生成三套图案' }).click()
  await expect(page.getByText('三套图案已生成')).toBeVisible({ timeout: 90_000 })
  await expect(page).toHaveURL(/project=prj_/)
  return new URL(page.url()).searchParams.get('project')!
}

export async function token(page: Page): Promise<string> {
  return page.evaluate(() => JSON.parse(localStorage.getItem('sp.session') || '{}').token)
}

export async function apiJson(page: Page, method: string, path: string, body?: unknown) {
  const t = await token(page)
  const res = await page.request.fetch(path, { method, headers: { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' }, data: body === undefined ? undefined : JSON.stringify(body) })
  return { status: res.status(), json: await res.json().catch(() => null) }
}

// A real photo-like PNG drawn in the browser canvas (own test material, never a design screenshot).
export async function makePng(page: Page, w = 320, h = 240): Promise<Buffer> {
  const b64 = await page.evaluate(([w, h]) => {
    const c = document.createElement('canvas'); c.width = w; c.height = h
    const g = c.getContext('2d')!
    const grd = g.createLinearGradient(0, 0, w, h); grd.addColorStop(0, '#c8553d'); grd.addColorStop(1, '#f2d0a4')
    g.fillStyle = grd; g.fillRect(0, 0, w, h)
    g.fillStyle = '#5b3a29'; for (let i = 0; i < 12; i++) g.fillRect(20 + i * 24, 60, 14, 120)
    return c.toDataURL('image/png').split(',')[1]
  }, [w, h])
  return Buffer.from(b64, 'base64')
}
