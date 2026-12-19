import { expect, test } from '@playwright/test'
import { existsSync, readFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { CURSOR_SCRIPT, Director, ROOT, esc } from './director'

const API = process.env.VIDEO_API || 'http://127.0.0.1:8122'

// Every path shown on the cards is checked on disk at record time, so the video cannot show a stale tree.
function tree(rows: [string, string][]) {
  return rows.map(([p, note]) => {
    if (!existsSync(`${ROOT}/${p.replace(/\/$/, '')}`)) throw new Error(`目录卡片里的路径不存在：${p}`)
    const depth = p.replace(/\/$/, '').split('/').length - 1
    const name = p.replace(/\/$/, '').split('/').pop() + (p.endsWith('/') ? '/' : '')
    return `<div class="row" style="padding-left:${depth * 26}px"><span class="nm${p.endsWith('/') ? ' d' : ''}">${esc(name)}</span><span class="nt">${esc(note)}</span></div>`
  }).join('')
}
const TREE_CSS = `.tree{background:#fffaf3;border:1.5px solid #e4d6c4;border-radius:18px;padding:18px 26px;flex:1;columns:2;column-gap:48px}
.row{display:flex;gap:16px;align-items:baseline;font-size:19px;line-height:1.78;break-inside:avoid}
.nm{font-family:"SF Mono",Menlo,monospace;font-size:18px;min-width:170px}.nm.d{color:#e8632b;font-weight:700}.nt{color:#6b5b4e}`

test('00 技术架构与目录', async ({ page }) => {
  // the numbers on this card are read from the committed test report, not typed in
  const report = readFileSync(`${ROOT}/evidence/test-report.md`, 'utf8')
  const rows = report.slice(report.indexOf('## 1.'), report.indexOf('## 2.')).split('\n').filter((l) => /^\| (静态|单元|API|进程级|独立|盲测|浏览器|真实外部)/.test(l))
    .map((l) => l.split('|').map((x) => x.trim())).map((c) => `${c[1].replace(/（.*$/, '')}：${c[3]}/${c[2]} 通过，失败 ${c[4]}`)
  expect(rows.length).toBe(8)
  const ranAt = /运行：`scripts\/sp test`，(\d{4}-\d{2}-\d{2} \d{2}:\d{2})/.exec(report)?.[1]
  expect(ranAt, '测试报告里有本次全量运行时间').toBeTruthy()
  await page.addInitScript(CURSOR_SCRIPT)
  const d = new Director(page, '00')
  await page.goto('/judge')
  await d.start()

  await d.seg('intro', () => d.card(`<div class="top"><b>街印</b><span>老街文创图案设计助手 · #22 评委演示视频</span><span class="tag">00 · 技术架构与目录</span></div>
    <div style="flex:1;display:flex;flex-direction:column;justify-content:center">
      <h1 style="font-size:72px">技术架构与前后端目录</h1>
      <p class="lead" style="font-size:26px">之后 8 段视频对应评委逐题实测 22-01 ～ 22-08，每段都是本机实机录屏。</p>
      <p class="lead">仓库 <code>saig-22-streetprint</code> · 分支 <code>feat/saig-22</code> · 本地运行，不部署</p>
    </div>`))

  await d.seg('arch', () => d.card(`<div class="top"><b>街印</b><span>技术架构</span><span class="tag">00 · 技术架构与目录</span></div>
    <h1 style="font-size:44px;margin:18px 0 18px">前后端分离 · 可恢复任务 · 服务端模型适配</h1>
    <div class="arch">
      <div class="col"><div class="n">浏览器</div><div class="k">设计台 / 评委专页<br>React 18 + TypeScript</div></div>
      <div class="ar">→</div>
      <div class="col"><div class="n">前端 · Vite</div><div class="k">127.0.0.1:5122<br><code>/api</code> 同源代理</div></div>
      <div class="ar">→</div>
      <div class="col big"><div class="n">后端 · FastAPI</div><div class="k">127.0.0.1:8122 · OpenAPI<br>前缀 <code>/api/v1</code><br>路由 → 业务服务 → 存储</div></div>
      <div class="stack">
        <div class="col"><div class="n">SQLite + Alembic</div><div class="k">Project / Revision / Design / Source<br>Placement / Preflight / Export / Job</div></div>
        <div class="col"><div class="n">文件目录</div><div class="k">图案母版 · PDF · ZIP（含 SHA-256）</div></div>
        <div class="col"><div class="n">worker 进程</div><div class="k">生成 / 导出 / 评委用例<br>可取消 · 重试退避 · 重启恢复</div></div>
        <div class="col ai"><div class="n">SAIG 网关（服务端适配）</div><div class="k">qwen-image-2.0 出图 · qwen4-max 文本/视觉<br>密钥只在后端 .env</div></div>
      </div>
    </div>
    <div class="foot">另有本机程序生成器（免费，标注「程序生成 · 非 AI」）；未配置 AI 时如实显示「未配置」，不伪装新生成。</div>`,
  `.arch{display:flex;align-items:center;gap:14px;flex:1}.col{background:#fffaf3;border:1.5px solid #e4d6c4;border-radius:16px;padding:16px 18px;min-width:190px}
   .col.big{min-width:250px;border-color:#e8632b;border-width:2px}.col.ai{border-color:#e8632b;border-style:dashed}
   .n{font-weight:800;font-size:21px;margin-bottom:6px}.k{font-size:16.5px;line-height:1.6;color:#5a4c40}.ar{font-size:36px;color:#e8632b}
   .stack{display:flex;flex-direction:column;gap:12px;margin-left:8px;border-left:3px solid #e8632b;padding-left:20px}`))

  await d.seg('front', () => d.card(`<div class="top"><b>街印</b><span>前端目录</span><span class="tag">00 · 技术架构与目录</span></div>
    <h1 style="font-size:44px;margin:18px 0 16px">frontend/ · React + TypeScript + Vite</h1>
    <div class="tree">${tree([
      ['frontend/', 'package.json + package-lock.json'],
      ['frontend/src/', ''],
      ['frontend/src/api/', '唯一的接口客户端'],
      ['frontend/src/api/client.ts', '可配置 API 基址、令牌、错误'],
      ['frontend/src/product/', '设计台五个画面'],
      ['frontend/src/product/CreateTab.tsx', '图案创作'],
      ['frontend/src/product/ApplyTab.tsx', '商品套用'],
      ['frontend/src/product/Mockup3D.tsx', 'three.js 3D 预览'],
      ['frontend/src/product/CheckTab.tsx', '印刷检查'],
      ['frontend/src/product/SourcesTab.tsx', '素材来源'],
      ['frontend/src/product/ExportTab.tsx', '打样导出'],
      ['frontend/src/judge/', '评委专页 /judge'],
      ['frontend/src/judge/CasesPanel.tsx', '逐题实测'],
      ['frontend/src/ui/', '对话框、提示、SAIG 面板'],
      ['frontend/e2e/', 'Playwright 端到端'],
      ['frontend/e2e-real/', '真实 SAIG 联调'],
      ['frontend/e2e-video/', '本组演示视频录制'],
    ])}</div>`, TREE_CSS))

  await d.seg('back', () => d.card(`<div class="top"><b>街印</b><span>后端目录</span><span class="tag">00 · 技术架构与目录</span></div>
    <h1 style="font-size:44px;margin:18px 0 16px">backend/ · Python FastAPI + SQLAlchemy + Alembic</h1>
    <div class="tree">${tree([
      ['backend/app/', 'main.py · config.py · models.py · worker.py'],
      ['backend/app/api/', '路由层（/api/v1）'],
      ['backend/app/services/', '业务层'],
      ['backend/app/services/procedural.py', '程序生成三套'],
      ['backend/app/services/saig.py', 'SAIG 网关客户端'],
      ['backend/app/services/compose.py', 'AI 原图 → 印刷母版'],
      ['backend/app/services/geometry.py', '毫米级排版'],
      ['backend/app/services/pdfgen.py', 'Trim/Bleed 框 PDF'],
      ['backend/app/services/preflight.py', '印刷预检'],
      ['backend/app/services/sources.py', '来源与原貌复核'],
      ['backend/app/services/exporter.py', '九件打样包'],
      ['backend/app/services/judge.py', '评委用例执行'],
      ['backend/migrations/', 'Alembic 迁移'],
      ['backend/tests/', '单元/接口/集成/独立/盲测'],
      ['backend/tests_real/', '真实服务补测'],
      ['scripts/sp', '启动/测试/重置一条命令'],
      ['scripts/verify_package.py', 'ZIP 独立核验'],
    ])}</div>`, TREE_CSS))

  await d.seg('docs', async () => {
    await page.goto(`${API}/api/v1/docs`)
    await expect(page.locator('.swagger-ui .opblock').first()).toBeVisible({ timeout: 30_000 })
    await d.wait(1200)
    await d.scrollTo(page.locator('.opblock-tag-section').nth(2), 'start')
    const op = page.locator('.opblock-summary-path', { hasText: '/api/v1/projects/{project_id}/generations' }).first()
    if (await op.count()) { await d.scrollTo(op); await d.click(op, 900) }
  })

  await d.seg('ready', async () => {
    await page.goto(`${API}/api/v1/ready`)
    await d.wait(400)
    const pretty = page.getByRole('checkbox')
    if (await pretty.count()) await d.click(pretty.first(), 500)
    await page.evaluate(() => { document.body.style.zoom = '1.45' }) // Chrome's JSON viewer only; enlarges text for the video
    await d.hover(page.locator('body'), 300)
  })

  await d.seg('judge', async () => {
    await page.goto('/judge#status')
    const probe = page.getByRole('button', { name: /校验连通/ })
    await expect(probe).toBeVisible()
    await d.scrollTo(probe)
    await d.click(probe, 600)
    await expect(probe).toBeEnabled({ timeout: 90_000 }) // the probe finished (success or timeout is shown as is)
    await expect(page.getByText(/真实可用|可用|已连通/).first()).toBeVisible({ timeout: 30_000 })
  })

  // local git only (no GitHub page): tracked top-level entries, branch, recent commits and the HEAD commit's stat, read at record time
  const git = (...a: string[]) => execFileSync('git', ['-c', 'core.quotepath=false', ...a], { cwd: ROOT, encoding: 'utf8' }).trim()
  const tops = [...new Set(git('ls-files').split('\n').map((l) => l.split('/')[0] + (l.includes('/') ? '/' : '')))].sort((x, y) => Number(y.endsWith('/')) - Number(x.endsWith('/')) || x.localeCompare(y))
  const branch = git('rev-parse', '--abbrev-ref', 'HEAD')
  const log = git('log', '--format=%h %ad %s', '--date=format:%m-%d %H:%M', '-9').split('\n').map((l) => l.length > 58 ? l.slice(0, 57) + '…' : l)
  const stat = git('show', '--stat', '--format=', 'HEAD').split('\n').pop()!.trim()
  expect(tops).toContain('frontend/')
  expect(tops).toContain('backend/')
  await d.seg('git', () => d.card(`<div class="top"><b>街印</b><span>本地文件夹与 Git</span><span class="tag">00 · 技术架构与目录</span></div>
    <h1 style="font-size:40px;margin:14px 0 14px">本机项目文件夹 · 本地提交记录</h1>
    <div class="grid" style="grid-template-columns:0.8fr 1.4fr"><div class="box"><h3>saig-22-streetprint/（git ls-files 顶层）</h3><ul style="columns:2;list-style:none;padding-left:0">${tops.map((t) => `<li><code>${esc(t)}</code></li>`).join('')}</ul></div>
      <div class="box"><h3>git log · 分支 ${esc(branch)}</h3><pre style="font-size:15px;line-height:1.6;margin:0;white-space:pre-wrap">${esc(log.join('\n'))}</pre>
      <h3 style="margin-top:14px">git show --stat HEAD</h3><pre style="font-size:15px;margin:0">${esc(stat)}</pre></div></div>`))

  await d.seg('cmds', () => d.card(`<div class="top"><b>街印</b><span>运行与测试</span><span class="tag">00 · 技术架构与目录</span></div>
    <h1 style="font-size:44px;margin:18px 0 18px">一条命令启动、测试、补测</h1>
    <div class="grid"><div class="box"><h3>命令</h3><ul>
      <li><code>scripts/sp init</code> 安装依赖、迁移、载入样本</li>
      <li><code>scripts/sp start</code> / <code>stop</code> 前端 5122 · 后端 8122 · worker</li>
      <li><code>scripts/sp test</code> 全量自动化（隔离端口 6122 / 9122）</li>
      <li><code>scripts/sp test-real</code> 真实 SAIG 联调（单独执行）</li>
      <li><code>scripts/sp video</code> 本组视频的配音、录屏与合成</li></ul></div>
      <div class="box"><h3>最近一次全量结果（evidence/test-report.md，${esc(ranAt!)}）</h3><ul>${rows.map((r) => `<li>${esc(r)}</li>`).join('')}</ul></div></div>`))
  await d.stop()
})
