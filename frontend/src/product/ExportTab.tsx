import { CheckSquare, Download, FileText, FolderOpen, History, Lock, SlidersHorizontal } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, ApiError, downloadFile, errText, STATIC_DEMO, waitJob } from '../api/client'
import type { BlockedItem, ExportRec, Job } from '../api/types'
import { Dialog } from '../ui/Dialog'
import { toast } from '../ui/toast'
import { PRODUCTS, shortName } from './geometry'
import { ProductMock } from './Mockups'
import { useWidth } from './useWidth'
import { provenance, useApp } from './ProductApp'

export default function ExportTab() {
  const { project, revision, placements, preflight, refreshPreflight, go } = useApp()
  const [includeProof, setIncludeProof] = useState(true)
  const [job, setJob] = useState<Job | null>(null)
  const [blocked, setBlocked] = useState<BlockedItem[] | null>(null)
  const [preview, setPreview] = useState(false)
  const [history, setHistory] = useState<ExportRec[]>([])
  const [last, setLast] = useState<ExportRec | null>(null)
  const [err, setErr] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  const [cellRef, cellW] = useWidth<HTMLDivElement>()

  const loadHistory = async () => { if (project) { try { const h = await api.exports(project.id); setHistory(h); setLast((cur) => cur || h.find((x) => x.status === 'ready') || null) } catch { /* ignore */ } } }
  useEffect(() => { refreshPreflight(); loadHistory() }, [project?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => abortRef.current?.abort(), [])

  if (!project) return null
  const prov = provenance(revision)
  const designs = revision?.designs || []
  const ready = preflight?.readyCount ?? 0
  const total = preflight?.total ?? 9
  const running = !!job && (job.status === 'queued' || job.status === 'running')
  const zipName = `${project.theme}_打样包.zip`

  const start = async (mode: 'production' | 'proof' = 'production') => {
    setErr(''); setBlocked(null)
    try {
      const out = await api.createExport(project.id, { mode, includeProof: mode === 'proof' ? true : includeProof })
      if (!out.job) { setLast(out.export); return }
      setJob(out.job)
      abortRef.current?.abort()
      const ctrl = new AbortController()
      abortRef.current = ctrl
      const final = await waitJob(out.job.id, setJob, ctrl.signal)
      if (final.status === 'succeeded') {
        const rec = await api.getExport(out.export.id)
        setLast(rec); toast(mode === 'proof' ? '校验包已生成（非正式出稿）' : '打样包已生成', 'ok')
      } else if (final.status === 'failed') setErr(`导出失败：${final.error?.message || ''}`)
      else toast('已取消导出')
      setJob(null); loadHistory()
    } catch (e) {
      setJob(null)
      if (e instanceof ApiError && e.code === 'EXPORT_BLOCKED') {
        const d = e.details as { blocked?: BlockedItem[] } | null
        setBlocked(d?.blocked || []); loadHistory()
      } else if (e instanceof ApiError && e.code === 'CANCELLED') { /* left page */ } else setErr(errText(e))
    }
  }
  const cancel = async () => { if (job) { try { await api.cancelJob(job.id); toast('正在取消导出…') } catch (e) { toast(errText(e), 'bad') } } }
  const dl = async (rec: ExportRec) => {
    if (!rec.file) return
    try { await downloadFile(rec.file.downloadUrl || rec.file.url, rec.file.name); toast(`已下载 ${rec.file.name}（SHA-256 ${rec.file.sha256.slice(0, 12)}…）`, 'ok') } catch (e) { toast(errText(e), 'bad') }
  }

  return (
    <div className="work">
      <section className="card panel" aria-labelledby="exs-h">
        <div className="panel-h"><SlidersHorizontal size={24} color="var(--accent)" /><h2 id="exs-h">导出设置</h2></div>
        <label className="f" htmlFor="ex-fmt">格式</label>
        <select id="ex-fmt" className="input select" defaultValue="pdf">
          <option value="pdf">PDF 1.4 · TrimBox / BleedBox · 9 份独立</option>
          <option value="pdfx" disabled>PDF/X-4 — 未做合规验证，已禁用</option>
        </select>
        <label className="f" htmlFor="ex-color">色彩</label>
        <select id="ex-color" className="input select" defaultValue="rgb">
          <option value="rgb">sRGB（RGB 位图，交印厂按其 ICC 转换）</option>
          <option value="cmyk" disabled>CMYK — 未接入真实色彩转换，已禁用</option>
        </select>
        <label className="f" htmlFor="ex-dpi">分辨率</label>
        <select id="ex-dpi" className="input select" defaultValue="spec" disabled>
          <option value="spec">按各品类规格（{[...new Set(project.specs.map((s) => s.dpi))].join(' / ')} dpi）</option>
        </select>
        <hr className="sep" />
        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 14, fontSize: 18 }}>
          {['包含出血（实际延展内容）', '裁切标记（成品外）', '素材来源表 CSV', '打样说明 + 校验和', 'AI 标识（含 AI 内容时自动印入）'].map((t) => (
            <li key={t} className="row"><CheckSquare size={24} color="var(--accent)" aria-hidden="true" />{t}<span className="hint" style={{ marginLeft: 'auto' }}><Lock size={14} /> 必含</span></li>
          ))}
          <li className="row">
            <label className="row" style={{ cursor: 'pointer' }}><input type="checkbox" checked={includeProof} onChange={(e) => setIncludeProof(e.target.checked)} style={{ width: 22, height: 22, accentColor: 'var(--accent)' }} />附带校对稿（安全线、关键内容框）</label>
          </li>
        </ul>
        <div className="hint" style={{ marginTop: 14 }}>生产 PDF 只含成品图案、出血和裁切标记；样机、阴影、参考线与界面不进入生产稿。</div>
      </section>

      <section className="card main" aria-labelledby="pkg-h">
        <div className="panel-h">
          <h2 id="pkg-h">打样包</h2>
          <span className={`chip ${prov.cls}`}>{prov.text}</span>
          <div className="tools"><span className="serif" style={{ fontSize: 20 }}>{designs.length} 套 · {placements.length} 件</span>
            <span className={`chip ${ready === total && total > 0 ? 'ok' : 'bad'}`}>可生产 {ready}/{total}</span></div>
        </div>
        {placements.length === 0 ? <div className="empty">还没有套用配置</div> : (
          <div className="matrix" role="table" aria-label="3 方案 × 3 品类">
            <div className="mh" role="columnheader">方案</div>
            {PRODUCTS.map((p) => <div key={p.id} className="mh" role="columnheader">{p.short}</div>)}
            {designs.map((d) => (
              <div key={d.id} style={{ display: 'contents' }} role="row">
                <div className="rowh" role="rowheader"><span style={{ color: 'var(--accent-ink)' }}>{d.slot}</span>{d.name}</div>
                {PRODUCTS.map((p, i) => {
                  const pl = placements.find((x) => x.slot === d.slot && x.product === p.id)
                  const it = preflight?.items.find((x) => x.slot === d.slot && x.product === p.id)
                  const fails = it?.checks.filter((c) => c.blocking && c.status === 'fail') || []
                  return (
                    <div key={p.id} className="cell" role="cell" ref={i === 0 && d.slot === 'A' ? cellRef : undefined}>
                      <button className="cellbtn" onClick={() => go('check', { slot: d.slot, product: p.id })} aria-label={`${d.slot} ${d.name} ${p.short}：${it?.status === 'ready' ? '可生产' : `阻止：${fails.map((f) => f.label).join('、')}`}，打开印刷检查`}>
                        {pl && <div style={{ transform: 'scale(0.82)' }}><ProductMock p={pl} width={p.id === 'tote-print' ? cellW * 0.42 : p.id === 'magnet' ? cellW * 0.42 : cellW * 0.7} /></div>}
                        {it && <span className={`badge ${it.status === 'ready' ? 'ok' : 'bad'}`}>{it.status === 'ready' ? '可生产' : fails[0]?.label || '阻止'}</span>}
                      </button>
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        )}
        {err && <div className="banner bad" role="alert" style={{ marginTop: 12 }}><span className="grow">{err}</span><button className="btn small ghost" onClick={() => start('production')}>重试</button></div>}
        {running && job && (
          <div className="banner info" role="status" style={{ marginTop: 12 }}>
            <span className="spinner" style={{ width: 20, height: 20, margin: 0, borderWidth: 2 }} />
            <span className="grow">正在生成 9 份生产 PDF 与打样包… {Math.round((job.progress || 0) * 100)}%<div className="progress" style={{ width: 260 }}><i style={{ width: `${Math.round((job.progress || 0) * 100)}%` }} /></div></span>
            <button className="btn small ghost" onClick={cancel} disabled={job.cancelRequested}>{job.cancelRequested ? '正在取消…' : '取消'}</button>
          </div>
        )}
        {last?.file && !running && (
          <div className="banner ok" style={{ marginTop: 12 }}>
            <span className="grow">{last.mode === 'proof' ? '最近一次校验包（非正式出稿）' : '最近一次打样包'}：<b>{last.file.name}</b> · {(last.file.size / 1024 / 1024).toFixed(1)} MB · {last.items.length} 份 PDF · SHA-256 <span className="mono">{last.file.sha256.slice(0, 16)}…</span></span>
            <button className="btn small outline" onClick={() => dl(last)}><Download size={16} />下载 ZIP</button>
          </div>
        )}
        <div className="foot" style={{ marginTop: 14, border: '1px solid var(--line)', borderRadius: 14, padding: '10px 16px' }}>
          <FolderOpen size={26} color="var(--accent)" /><span style={{ fontSize: 18 }}>{zipName}</span>
          <div className="actions" style={{ flexWrap: 'wrap' }}>
            <button className="btn small ghost" onClick={() => setPreview(true)}><History size={16} />导出历史</button>
            <button className="btn outline" onClick={() => setPreview(true)}><FileText size={18} />预览清单</button>
            <button className="btn primary" onClick={() => start('production')} disabled={running || placements.length === 0}><Download size={20} />导出打样包</button>
          </div>
        </div>
      </section>

      <Dialog open={!!blocked} title="已阻止生产导出" onClose={() => setBlocked(null)} wide footer={<>
        <button className="btn ghost" onClick={() => start('proof')} title="同样 9 份 PDF 与校验稿，目录与说明标明「校验包（非正式出稿）」，供印厂/复核人核对，不能当正式打样稿">导出校验包（非正式出稿）</button>
        <button className="btn primary" onClick={() => setBlocked(null)}>知道了</button></>}>
        <div className="banner bad"><span className="grow">{blocked?.length} 件未通过预检，未生成任何生产文件。按下表逐项处理后再导出（可先下载单件校对稿核对）。</span></div>
        {STATIC_DEMO && <p className="muted" style={{ margin: '8px 0' }}>线上静态演示版：这里重放的是本地真实运行时服务端返回的 409 拒绝（演示版重放本地真实运行时的响应），不是线上实时判断。</p>}
        <table className="tbl">
          <thead><tr><th>方案</th><th>品类</th><th>问题</th><th></th></tr></thead>
          <tbody>
            {(blocked || []).map((b) => (
              <tr key={b.placementId}>
                <td>{b.slot} {b.design}</td><td>{shortName(b.product)}</td>
                <td>{b.problems.map((p) => <div key={p.id}><b>{p.label}</b>：{p.detail}</div>)}</td>
                <td><button className="btn small ghost" onClick={() => { setBlocked(null); go(b.problems.some((p) => p.id === 'sources' || p.id === 'architecture' || p.id === 'ai_label') ? 'sources' : 'check', { slot: b.slot, product: b.product }) }}>去处理</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Dialog>

      <Dialog open={preview} title="打样清单与导出历史" onClose={() => setPreview(false)} wide>
        <h4 className="serif" style={{ fontSize: 18, margin: '0 0 8px' }}>本次将输出的 9 件（按当前规格与套用）</h4>
        <div style={{ overflowX: 'auto' }}>
          <table className="tbl">
            <thead><tr><th>方案</th><th>品类</th><th>成品 / 含出血 mm</th><th>像素下限</th><th>有效 ppi</th><th>预检</th></tr></thead>
            <tbody>
              {(preflight?.items || []).map((it) => {
                const pl = placements.find((p) => p.id === it.placementId)
                return (
                  <tr key={it.placementId}>
                    <td>{it.slot} {it.designName}</td><td>{it.productLabel}</td>
                    <td>{pl ? `${pl.spec.widthMm}×${pl.spec.heightMm} / ${pl.spec.bleedSizeMm.join('×')}` : '—'}</td>
                    <td>{pl ? pl.spec.rasterPx.join('×') : '—'}</td>
                    <td>{pl?.geometry ? Math.round(pl.geometry.effective_ppi) : '—'}</td>
                    <td><span className={`chip ${it.status === 'ready' ? 'ok' : 'bad'}`}>{it.status === 'ready' ? '可生产' : '阻止'}</span></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <h4 className="serif" style={{ fontSize: 18, margin: '18px 0 8px' }}>导出历史</h4>
        {history.length === 0 && <div className="hint">还没有导出记录</div>}
        {history.map((h) => (
          <div key={h.id} style={{ borderBottom: '1px solid var(--line)', padding: '10px 0' }}>
            <div className="row" style={{ flexWrap: 'wrap' }}>
              <span className={`chip ${h.status === 'ready' ? 'ok' : h.status === 'blocked' || h.status === 'failed' ? 'bad' : 'gray'}`}>{{ ready: '已完成', blocked: '被阻止', failed: '失败', queued: '排队', running: '进行中', cancelled: '已取消' }[h.status] || h.status}</span>
              <span>{new Date(h.createdAt).toLocaleString()}</span><span className="mono">{h.id}</span>
              {h.file && <button className="btn small outline" style={{ marginLeft: 'auto' }} onClick={() => dl(h)}><Download size={16} />ZIP</button>}
            </div>
            {h.status === 'ready' && (
              <div className="row" style={{ flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                {h.items.map((it) => it.fileUrl && (
                  <button key={it.itemId} className="btn small ghost" style={{ minHeight: 32 }} onClick={() => downloadFile(it.fileUrl!, it.file.split('/').pop() || it.file).catch((e) => toast(errText(e), 'bad'))}>{it.slot}·{shortName(it.product)} PDF</button>
                ))}
              </div>
            )}
            {h.status === 'blocked' && <div className="hint">{h.blocked.length} 件被阻止：{h.blocked.slice(0, 3).map((b) => `${b.slot}${shortName(b.product)}·${b.problems.map((p) => p.label).join('/')}`).join('；')}</div>}
          </div>
        ))}
      </Dialog>
    </div>
  )
}
