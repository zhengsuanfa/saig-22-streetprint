import type { CDPSession, Locator, Page } from '@playwright/test'
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

// Screen recorder for the judge videos. Records the real Chrome page through CDP screencast (JPEG frames with
// wall-clock timestamps), so every narration segment can be aligned exactly; scripts/video/mux.py then encodes
// H.264, places the narration per segment and burns captions. Nothing here changes app behaviour: the cursor
// and click ripple are a visual overlay (pointer-events: none) and all actions go through the real UI.

export const ROOT = resolve(process.cwd(), '..') // playwright runs from frontend/
export const RAW = `${ROOT}/var/video/raw`
const FPS_CAP = 25
const PROVIDER = process.env.VIDEO_TTS || (existsSync(`${ROOT}/var/video/audio/doubao/manifest.json`) ? 'doubao' : 'say')

interface Seg { key: string; start: number; end: number; ff?: [number, number] }

function narrationDurations(id: string): Record<string, number> {
  const p = `${ROOT}/var/video/audio/${PROVIDER}/manifest.json`
  if (!existsSync(p)) throw new Error(`缺少配音清单 ${p}：先运行 scripts/video/tts.py`)
  const m = JSON.parse(readFileSync(p, 'utf8'))
  const v = m.videos[id]
  if (!v) throw new Error(`配音清单里没有视频 ${id}`)
  return Object.fromEntries(Object.entries(v).map(([k, s]: [string, any]) => [k, s.dur]))
}

export const CURSOR_SCRIPT = `(() => {
  const css = '#__vc{position:fixed;inset:auto;left:0;top:0;margin:0;padding:0;border:0;background:transparent;overflow:visible;pointer-events:none;width:28px;height:28px;z-index:2147483647;transform:translate(-100px,-100px)}'
    + '#__vc svg{filter:drop-shadow(0 1px 2px rgba(0,0,0,.35))}'
    + '.__vr{position:fixed;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:50%;border:3px solid #e8632b;pointer-events:none;z-index:2147483646;animation:__vr .55s ease-out forwards}'
    + '@keyframes __vr{from{transform:scale(.3);opacity:.95}to{transform:scale(1.5);opacity:0}}'
  let c, n = -1
  const pos = () => { try { return JSON.parse(sessionStorage.getItem('__vc') || '[800,420]') } catch { return [800, 420] } }
  const place = (x, y) => { if (c) c.style.transform = 'translate(' + (x - 3) + 'px,' + (y - 2) + 'px)'; sessionStorage.setItem('__vc', JSON.stringify([x, y])) }
  const top = () => { const k = document.querySelectorAll('dialog[open]').length; if (c && c.showPopover && k !== n) { try { c.hidePopover() } catch {} try { c.showPopover() } catch {} n = k } }
  const init = () => {
    if (document.getElementById('__vc')) return
    const s = document.createElement('style'); s.textContent = css; document.head.appendChild(s)
    c = document.createElement('div'); c.id = '__vc'; c.setAttribute('popover', 'manual'); c.setAttribute('aria-hidden', 'true')
    c.innerHTML = '<svg width="28" height="28" viewBox="0 0 28 28"><path d="M3 2 L3 22 L8.5 17 L12 25.5 L15.5 24 L12 15.8 L19.5 15.8 Z" fill="#1f1a16" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>'
    document.body.appendChild(c); const [x, y] = pos(); place(x, y); top()
  }
  document.addEventListener('mousemove', (e) => { place(e.clientX, e.clientY); top() }, true)
  document.addEventListener('mousedown', (e) => { top(); const r = document.createElement('div'); r.className = '__vr'; r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px'; (document.querySelector('dialog[open]') || document.body).appendChild(r); setTimeout(() => r.remove(), 600) }, true)
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init()
  setInterval(top, 300)
})()`

export class Director {
  readonly id: string
  private page: Page
  private cdp: CDPSession | null = null
  private dir: string
  private frames: { t: number; f: string }[] = []
  private held: { t: number; data: string } | null = null
  private last = 0
  private n = 0
  private segs: Seg[] = []
  private durs: Record<string, number>
  private ffStart: number | null = null
  private notes: Record<string, unknown> = {}
  private received = 0
  private lastT = 0

  constructor(page: Page, id: string) {
    this.page = page
    this.id = id
    this.dir = `${RAW}/${id}`
    this.durs = narrationDurations(id)
  }

  private write(t: number, data: string) {
    const f = `frames/${String(this.n++).padStart(6, '0')}.jpg`
    writeFileSync(`${this.dir}/${f}`, Buffer.from(data, 'base64'))
    this.frames.push({ t, f })
    this.last = t
  }

  async start() {
    rmSync(this.dir, { recursive: true, force: true })
    mkdirSync(`${this.dir}/frames`, { recursive: true })
    await this.attach(this.page)
  }

  /** Records a page (the screencast follows the tab; switching tabs keeps one continuous video). */
  async attach(page: Page) {
    if (this.cdp) await this.detach()
    this.page = page
    const cdp = await page.context().newCDPSession(page)
    cdp.on('Page.screencastFrame', (fr: any) => {
      this.received++
      const t = fr.metadata.timestamp as number
      this.lastT = Math.max(this.lastT, t)
      if (this.held && t - this.held.t >= 1 / FPS_CAP && this.held.t > this.last) this.write(this.held.t, this.held.data)
      this.held = null
      if (t - this.last >= 1 / FPS_CAP) this.write(t, fr.data)
      else this.held = { t, data: fr.data }
      cdp.send('Page.screencastFrameAck', { sessionId: fr.sessionId }).catch(() => {})
    })
    const vp = page.viewportSize()!
    const dpr = await page.evaluate(() => window.devicePixelRatio)
    await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 90, maxWidth: Math.round(vp.width * dpr), maxHeight: Math.round(vp.height * dpr), everyNthFrame: 1 })
    this.cdp = cdp
    await this.nudge()
  }

  private async detach() {
    if (!this.cdp) return
    await this.cdp.send('Page.stopScreencast').catch(() => {})
    await this.cdp.detach().catch(() => {})
    this.cdp = null
  }

  /** Forces a repaint so a static screen still produces a fresh frame. */
  private async nudge() {
    await this.page.evaluate(() => {
      const d = document.createElement('div')
      d.style.cssText = 'position:fixed;left:0;top:0;width:1px;height:1px;opacity:.01;pointer-events:none;z-index:2147483647'
      document.body.appendChild(d); requestAnimationFrame(() => requestAnimationFrame(() => d.remove()))
    }).catch(() => {})
  }

  now() { return Date.now() / 1000 }

  /** Runs one narration segment: the action, then holds the screen until its narration has been spoken. */
  async seg(key: string, fn: () => Promise<void> = async () => {}) {
    const dur = this.durs[key]
    if (dur === undefined) throw new Error(`视频 ${this.id} 没有讲解段 ${key}`)
    const start = this.now()
    await fn()
    if (this.ffStart !== null) this.ffEnd()
    const rest = start + dur + 0.6 - this.now()
    if (rest > 0) await this.page.waitForTimeout(rest * 1000)
    await this.nudge()
    await this.page.waitForTimeout(120)
    const seg: Seg = { key, start, end: this.now() }
    if (this.pendingFf) { seg.ff = this.pendingFf; this.pendingFf = null }
    this.segs.push(seg)
  }

  private pendingFf: [number, number] | null = null
  /** Marks a long wait (e.g. real generation) to be shown fast-forwarded with an on-screen label of the real time. */
  ffBegin() { this.ffStart = this.now() }
  ffEnd() { if (this.ffStart !== null) { this.pendingFf = [this.ffStart, this.now()]; this.ffStart = null } }

  note(k: string, v: unknown) { this.notes[k] = v }

  async stop() {
    await this.page.waitForTimeout(300)
    await this.nudge()
    await this.page.waitForTimeout(200)
    await this.detach()
    if (this.held && this.held.t > this.last) this.write(this.held.t, this.held.data)
    const vp = this.page.viewportSize()!
    writeFileSync(`${this.dir}/timeline.json`, JSON.stringify({ id: this.id, provider: PROVIDER, viewport: vp, frames: this.frames, segments: this.segs, notes: this.notes, recordedAt: new Date().toISOString() }, null, 1))
  }

  // ---------------------------------------------------------------- visible actions (real UI, human pace)

  async moveTo(loc: Locator) {
    await loc.scrollIntoViewIfNeeded()
    const b = await loc.boundingBox()
    if (!b) return
    const x = b.x + Math.min(b.width / 2, 60 + b.width / 4)
    const y = b.y + b.height / 2
    const from = await this.page.evaluate(() => JSON.parse(sessionStorage.getItem('__vc') || '[800,420]'))
    const dist = Math.hypot(x - from[0], y - from[1])
    await this.page.mouse.move(from[0], from[1])
    await this.page.mouse.move(x, y, { steps: Math.max(8, Math.min(28, Math.round(dist / 30))) })
    await this.page.waitForTimeout(180)
  }

  async click(loc: Locator, pause = 350) {
    await this.moveTo(loc)
    await loc.click()
    await this.page.waitForTimeout(pause)
  }

  async type(loc: Locator, text: string, clear = true) {
    await this.click(loc, 150)
    if (clear) { await loc.press('ControlOrMeta+a'); await loc.press('Backspace') }
    await loc.pressSequentially(text, { delay: 85 })
    await this.page.waitForTimeout(250)
  }

  async hover(loc: Locator, pause = 600) {
    await this.moveTo(loc)
    await this.page.waitForTimeout(pause)
  }

  async scrollTo(loc: Locator, block: 'start' | 'center' = 'center') {
    await loc.evaluate((el, b) => el.scrollIntoView({ behavior: 'smooth', block: b as ScrollLogicalPosition }), block)
    await this.page.waitForTimeout(900)
  }

  async wait(ms: number) { await this.page.waitForTimeout(ms) }

  // ---------------------------------------------------------------- cards (title / architecture / evidence)

  async card(body: string, extraCss = '') {
    await this.page.setContent(cardHtml(body, extraCss))
    await this.page.evaluate(() => document.fonts.ready)
    await this.ensureFrame(this.now())
  }

  /** Makes sure the screencast delivered a frame of the current screen; Chrome can stall the stream after a lost ack. */
  private async ensureFrame(after: number) {
    // only a frame painted after the card was in place counts (late frames of the previous page do not)
    for (let i = 0; i < 8; i++) {
      await this.nudge()
      await this.page.waitForTimeout(120)
      if (this.lastT > after) return
    }
    // stalled: restart the stream on the same page (the recording stays one continuous timeline)
    await this.attach(this.page)
    for (let i = 0; i < 10; i++) {
      await this.page.waitForTimeout(150)
      if (this.lastT > after) return
      await this.nudge()
    }
    throw new Error(`视频 ${this.id}：截屏流在卡片页没有产生新帧`)
  }
}

export const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]!))

const BASE_CSS = `
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{background:#f3ece2;color:#2a221c;font-family:"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;display:flex;flex-direction:column;padding:44px 64px 40px}
.top{display:flex;align-items:center;gap:14px;color:#8a7a6c;font-size:18px;letter-spacing:.04em}
.top b{color:#e8632b;font-family:"Songti SC","STSong",serif;font-size:24px;letter-spacing:.1em}
.top .tag{margin-left:auto;border:1.5px solid #d9c9b6;border-radius:999px;padding:4px 14px;font-size:15px}
h1{font-family:"Songti SC","STSong",serif;font-weight:900;font-size:54px;margin:26px 0 8px;letter-spacing:.04em}
h1 small{font-size:26px;color:#e8632b;margin-left:16px;font-weight:700}
.lead{font-size:22px;color:#5a4c40;margin:0 0 22px;line-height:1.6}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:22px;flex:1;min-height:0}
.box{background:#fffaf3;border:1.5px solid #e4d6c4;border-radius:18px;padding:22px 26px;overflow:hidden}
.box h3{margin:0 0 12px;font-size:19px;color:#e8632b;letter-spacing:.06em}
.box p,.box li{font-size:19px;line-height:1.7;margin:0}
.box ul{margin:0;padding-left:1.1em}
code,.mono{font-family:"SF Mono",Menlo,monospace;font-size:.9em;background:#f1e5d6;border-radius:6px;padding:1px 6px}
.foot{margin-top:18px;color:#8a7a6c;font-size:15px}
`
function cardHtml(body: string, extra: string) {
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>${BASE_CSS}${extra}</style></head><body>${body}</body></html>`
}

export function titleCard(o: { label: string; title: string; question: string; input: string; expected: string; code: string[]; mode: string }) {
  return `<div class="top"><b>街印</b><span>老街文创图案设计助手 · #22 评委逐题演示</span><span class="tag">${esc(o.mode)}</span></div>
  <h1>${esc(o.title)}<small>${esc(o.label)}</small></h1>
  <p class="lead">${esc(o.question)}</p>
  <div class="grid">
    <div class="box"><h3>输入 / 操作</h3><p>${esc(o.input)}</p><h3 style="margin-top:22px">预期</h3><p>${esc(o.expected)}</p></div>
    <div class="box"><h3>相关代码</h3><ul>${o.code.map((c) => `<li><code>${esc(c.split(' — ')[0])}</code>${c.includes(' — ') ? ' — ' + esc(c.split(' — ')[1]) : ''}</li>`).join('')}</ul></div>
  </div>
  <div class="foot">以下为本机实机录屏（前端 http://127.0.0.1:5122 · 后端 http://127.0.0.1:8122），操作经真实界面与接口完成。</div>`
}

export interface Case { id: string; tag: string; input: string; expected: string }
export function cases(): Case[] {
  const raw = JSON.parse(readFileSync(`${ROOT}/docs/fixtures/cases.json`, 'utf8'))
  return (Array.isArray(raw) ? raw : raw.cases) as Case[]
}
