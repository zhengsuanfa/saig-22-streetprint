import { ArrowLeft, ArrowRight, Download, FileUp, History, Pencil, Printer, RefreshCw, ZoomIn, ZoomOut } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, ApiError, downloadFile, errText } from '../api/client'
import type { Check, Spec } from '../api/types'
import { Dialog } from '../ui/Dialog'
import { toast } from '../ui/toast'
import { PRODUCTS, shortName } from './geometry'
import { PrintBox } from './PrintBox'
import { provenance, useApp } from './ProductApp'
import { ReviewDialog } from './SourcesTab'

const ZOOMS = [50, 75, 100, 150, 200]

export default function CheckTab() {
  const { project, revision, placements, preflight, reload, refreshPreflight, param, setParam, go } = useApp()
  const product = param('product') || 'postcard'
  const slot = (param('slot') as 'A' | 'B' | 'C') || 'A'
  const [zoom, setZoom] = useState(100)
  const [editing, setEditing] = useState<Spec | null>(null)
  const [importing, setImporting] = useState(false)
  const [hist, setHist] = useState<string | null>(null)
  const [busy, setBusy] = useState('')
  const [review, setReview] = useState<string | null>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const [wrapW, setWrapW] = useState(900)
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setWrapW(el.clientWidth))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  if (!project) return null
  const specs = project.specs
  const spec = specs.find((s) => s.product === product) || specs[0]
  const pl = placements.find((p) => p.slot === slot && p.product === product)
  const item = preflight?.items.find((i) => i.slot === slot && i.product === product)
  const prov = provenance(revision)
  const fit = Math.min((wrapW - 60) / spec.bleedSizeMm[0], 520 / spec.bleedSizeMm[1])
  const k = fit * zoom / 100

  const recheck = async () => {
    setBusy('pf')
    try { await api.runPreflight(project.id); await refreshPreflight(); toast('已重新检查 9 件') } catch (e) { toast(errText(e), 'bad') } finally { setBusy('') }
  }
  const proof = async () => {
    if (!pl) return
    setBusy('proof')
    try {
      const f = await api.proof(pl.id)
      await downloadFile(f.downloadUrl || f.url, f.name)
      toast(`校对稿已下载：${f.name}`, 'ok')
    } catch (e) { toast(errText(e), 'bad') } finally { setBusy('') }
  }
  const archVersion = pl?.designVersionId

  return (
    <div className="work">
      <section className="card panel" aria-labelledby="spec-h">
        <div className="panel-h"><Printer size={24} color="var(--accent)" /><h2 id="spec-h">印刷规格</h2></div>
        <div role="radiogroup" aria-label="产品">
          {PRODUCTS.map((p) => {
            const s = specs.find((x) => x.product === p.id)!
            return (
              <button key={p.id} className="speccard" role="radio" aria-checked={product === p.id} onClick={() => setParam('product', p.id)}>
                <SpecIcon product={p.id} />
                <span><b>{p.short}</b><span className="hint" style={{ fontSize: 16 }}>{p.id === 'tote-print' ? '印花区 ' : ''}{s.widthMm} × {s.heightMm} mm{s.origin !== 'example' && <span className="chip warn" style={{ marginLeft: 6, fontSize: 12 }}>已改</span>}</span></span>
                <span className="radio" aria-hidden="true" />
              </button>
            )
          })}
        </div>
        <hr className="sep" />
        <div className="row between"><h3 className="serif" style={{ fontSize: 22, margin: 0 }}>{shortName(spec.product)}参数</h3><span className="hint">v{spec.version} · {spec.origin === 'example' ? '题面示例' : spec.origin === 'import' ? '导入' : '手动修改'}</span></div>
        <div className="kv" style={{ marginTop: 12 }}>
          <div><span>成品尺寸</span><span>{spec.widthMm} × {spec.heightMm} mm</span></div>
          <div><span>四边出血</span><span>各 {spec.bleedMm} mm</span></div>
          <div><span>含出血</span><span>{spec.bleedSizeMm[0]} × {spec.bleedSizeMm[1]} mm</span></div>
          <div><span>安全内缩</span><span>{spec.safeInsetMm} mm</span></div>
          <div><span>分辨率 / 像素下限</span><span>{spec.dpi} dpi · {spec.rasterPx[0]} × {spec.rasterPx[1]} px</span></div>
        </div>
        <div className="row" style={{ marginTop: 14, flexWrap: 'wrap' }}>
          <button className="btn small outline" onClick={() => setEditing(spec)}><Pencil size={16} />修改规格</button>
          <button className="btn small ghost" onClick={() => setImporting(true)}><FileUp size={16} />导入厂家规格</button>
          <button className="btn small ghost" onClick={() => setHist(spec.product)}><History size={16} />规格历史</button>
        </div>
        <div className="hint" style={{ marginTop: 10 }}>像素下限 = ceil(含出血 mm × dpi ÷ 25.4)。色彩：sRGB RGB 输出；CMYK / ICC / PDF/X 未接入真实转换，已禁用（见打样说明）。</div>
      </section>

      <section className="card main" aria-labelledby="check-h">
        <div className="panel-h">
          <h2 id="check-h">印刷检查</h2>
          <span className={`chip ${prov.cls}`}>{prov.text}</span>
          <div className="tools" style={{ flexWrap: 'wrap' }}>
            <div className="seg" role="group" aria-label="方案">
              {(revision?.designs || []).map((d) => <button key={d.slot} aria-pressed={slot === d.slot} onClick={() => setParam('slot', d.slot)}>{d.slot}</button>)}
            </div>
            <div className="seg" role="group" aria-label="缩放">
              <button aria-label="缩小" onClick={() => setZoom(ZOOMS[Math.max(0, ZOOMS.indexOf(zoom) - 1)])}><ZoomOut size={18} /></button>
              <select aria-label="缩放比例" value={zoom} onChange={(e) => setZoom(Number(e.target.value))} style={{ border: 0, background: 'none', minHeight: 40, padding: '0 6px' }}>
                {ZOOMS.map((z) => <option key={z} value={z}>{z}%</option>)}
              </select>
              <button aria-label="放大" onClick={() => setZoom(ZOOMS[Math.min(ZOOMS.length - 1, ZOOMS.indexOf(zoom) + 1)])}><ZoomIn size={18} /></button>
            </div>
          </div>
        </div>
        <div ref={wrapRef}>
          <div className="flatwrap" style={{ minHeight: 420, maxHeight: 640 }}>
            {pl ? <PrintBox spec={pl.spec} geo={pl.geometry} src={pl.master?.url || pl.thumb?.url} pxPerMm={k} guides regions={pl.keyRegions} alt={`${pl.slot} ${pl.designName} ${pl.spec.label} 校对视图`} />
              : <div className="empty">此方案还没有可检查的图案</div>}
          </div>
          <div className="legend"><span><i style={{ borderColor: '#d81f1f' }} />出血线</span><span><i style={{ borderColor: '#111' }} />裁切线</span><span><i style={{ borderColor: '#1d9a45', borderTopStyle: 'dashed' }} />安全线</span><span><i style={{ borderColor: '#f08a24', borderTopStyle: 'dashed', width: 30 }} />关键内容</span></div>
        </div>

        <div className="row between" style={{ marginTop: 18 }}>
          <h3 className="serif" style={{ margin: 0, fontSize: 20 }}>预检结果 {item && <span className={`chip ${item.status === 'ready' ? 'ok' : 'bad'}`} style={{ fontFamily: 'var(--sans)' }}>{item.status === 'ready' ? '可进入生产' : '已阻止生产'}</span>}</h3>
          <div className="row">
            <button className="btn small ghost" onClick={recheck} disabled={busy === 'pf'}><RefreshCw size={16} />重新检查</button>
            <button className="btn small outline" onClick={proof} disabled={!pl || busy === 'proof'}>{busy === 'proof' ? <span className="spinner" style={{ width: 16, height: 16, margin: 0, borderWidth: 2 }} /> : <Download size={16} />}下载校对稿 PDF</button>
          </div>
        </div>
        <div className="checklist" style={{ marginTop: 10 }}>
          {!item && <div className="hint">尚无预检结果</div>}
          {item?.checks.map((c) => <CheckRow key={c.id} c={c} onReview={c.id === 'architecture' && c.status === 'fail' && archVersion ? () => setReview(archVersion) : undefined} />)}
        </div>

        <div className="foot" style={{ marginTop: 18 }}>
          <span className="label">{pl ? `${pl.slot} ${pl.designName} · ${shortName(pl.product)}` : '—'}</span>
          <div className="actions">
            <button className="btn outline" onClick={() => go('apply', { slot, product })}><ArrowLeft size={20} />返回套用</button>
            <button className="btn primary" onClick={() => go('sources')}>素材来源<ArrowRight size={20} /></button>
          </div>
        </div>
      </section>
      {editing && <SpecDialog spec={editing} projectId={project.id} onClose={() => setEditing(null)} onSaved={async () => { setEditing(null); await reload({ quiet: true }) }} />}
      <ImportDialog open={importing} projectId={project.id} onClose={() => setImporting(false)} onDone={async () => { setImporting(false); await reload({ quiet: true }) }} />
      {hist && <SpecHistoryDialog projectId={project.id} product={hist} onClose={() => setHist(null)} />}
      {review && <ReviewDialog versionId={review} onClose={() => setReview(null)} onDone={async () => { setReview(null); await reload({ quiet: true }) }} />}
    </div>
  )
}

export function CheckRow({ c, onReview }: { c: Check; onReview?: () => void }) {
  const icon = { pass: '✓', fail: '✕', warn: '!', na: '–' }[c.status]
  return (
    <div className={`ci ${c.status === 'fail' ? 'fail' : c.status === 'warn' ? 'warn' : ''}`}>
      <span className={`st-${c.status}`} aria-label={{ pass: '通过', fail: '未通过', warn: '提示', na: '不适用' }[c.status]} style={{ fontWeight: 700 }}>{icon}</span>
      <b style={{ fontWeight: 600 }}>{c.label}{c.blocking && c.status === 'fail' && <span className="sr-only">（阻止生产）</span>}</b>
      <span>{c.detail}{onReview && <button className="btn small outline" style={{ marginLeft: 8, minHeight: 32 }} onClick={onReview}>去审核</button>}</span>
    </div>
  )
}

function SpecIcon({ product }: { product: string }) {
  const box = { width: 72, height: 60, borderRadius: 8, background: '#f3e6d6', display: 'grid', placeItems: 'center', flex: 'none' } as const
  const r = product === 'postcard' ? { w: 52, h: 35 } : product === 'tote-print' ? { w: 34, h: 41 } : { w: 38, h: 38 }
  return <span style={box} aria-hidden="true"><span style={{ width: r.w, height: r.h, border: '2px solid #a57c58', borderRadius: product === 'magnet' ? 8 : 3, background: '#fffaf2' }} /></span>
}

function SpecDialog({ spec, projectId, onClose, onSaved }: { spec: Spec; projectId: string; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ widthMm: String(spec.widthMm), heightMm: String(spec.heightMm), bleedMm: String(spec.bleedMm), safeInsetMm: String(spec.safeInsetMm), dpi: String(spec.dpi), label: spec.label })
  const [err, setErr] = useState<{ field?: string; message: string } | null>(null)
  const [saving, setSaving] = useState(false)
  const n = (v: string) => Number(v)
  const bw = n(f.widthMm) + 2 * n(f.bleedMm)
  const bh = n(f.heightMm) + 2 * n(f.bleedMm)
  const save = async () => {
    setSaving(true); setErr(null)
    try {
      await api.putSpec(projectId, spec.product, { label: f.label, widthMm: n(f.widthMm), heightMm: n(f.heightMm), bleedMm: n(f.bleedMm), safeInsetMm: n(f.safeInsetMm), dpi: n(f.dpi), version: spec.version })
      toast('规格已保存，相关预检已失效需重新检查', 'ok'); onSaved()
    } catch (e) {
      if (e instanceof ApiError) {
        const d = e.details as { field?: string } | null
        setErr({ field: d?.field, message: `${e.message}（原规格保留未改）` })
      } else setErr({ message: errText(e) })
    } finally { setSaving(false) }
  }
  const fields: [keyof typeof f, string, string][] = [['widthMm', '成品宽 (mm)', 'width_mm'], ['heightMm', '成品高 (mm)', 'height_mm'], ['bleedMm', '单边出血 (mm)', 'bleed_mm'], ['safeInsetMm', '安全内缩 (mm)', 'safe_inset_mm'], ['dpi', '分辨率 (dpi)', 'dpi']]
  return (
    <Dialog open title={`修改${shortName(spec.product)}规格`} onClose={onClose} footer={<><button className="btn ghost" onClick={onClose}>取消</button><button className="btn primary" onClick={save} disabled={saving}>保存规格</button></>}>
      <div className="banner info"><span className="grow">仅当厂家实际规格与题面示例不同时修改。保存后旧规格进入历史，可追溯；预检和导出按新规格重新计算。</span></div>
      <label className="f" htmlFor="sp-label">名称</label>
      <input id="sp-label" className="input" value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} />
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0 12px' }}>
        {fields.map(([key, label, sf]) => (
          <div key={key}>
            <label className="f" htmlFor={`sp-${key}`}>{label}</label>
            <input id={`sp-${key}`} className="input" type="number" step="0.1" value={f[key]} aria-invalid={err?.field === sf} onChange={(e) => setF({ ...f, [key]: e.target.value })} />
          </div>
        ))}
      </div>
      <div className="hint" style={{ marginTop: 10 }}>含出血 {isFinite(bw) ? `${bw} × ${bh}` : '—'} mm · 像素下限 {isFinite(bw) ? `${Math.ceil(bw * n(f.dpi) / 25.4 - 1e-9)} × ${Math.ceil(bh * n(f.dpi) / 25.4 - 1e-9)}` : '—'} px（以服务端计算为准）</div>
      {err && <div className="banner bad" role="alert" style={{ marginTop: 12 }}><span className="grow">{err.message}</span></div>}
    </Dialog>
  )
}

function ImportDialog({ open, projectId, onClose, onDone }: { open: boolean; projectId: string; onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const onFile = async (file: File | undefined) => {
    if (!file) return
    if (file.size > 200_000) { setErr('文件过大（规格文件应小于 200 KB）'); return }
    setText(await file.text())
  }
  const submit = async () => {
    setErr('')
    let data: unknown
    try { data = JSON.parse(text) } catch { setErr('不是有效的 JSON'); return }
    if (!Array.isArray(data)) { setErr('规格文件需为数组（与 print-spec.json 相同结构）'); return }
    setBusy(true)
    try { await api.importSpecs(projectId, data); toast(`已导入 ${data.length} 项规格`, 'ok'); setText(''); onDone() } catch (e) { setErr(`${errText(e)}（全部未导入，原规格保留）`) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} title="导入厂家规格" onClose={onClose} footer={<><button className="btn ghost" onClick={onClose}>取消</button><button className="btn primary" onClick={submit} disabled={!text.trim() || busy}>导入</button></>}>
      <p className="hint">格式同 print-spec.json：[{'{'}"id":"postcard","widthMm":148,"heightMm":100,"bleedMm":3,"safeInsetMm":5,"dpi":300{'}'}, …]。整体校验，任一项非法则全部不导入。仅在本机解析与保存，无外部调用、无费用。</p>
      <input type="file" accept=".json,application/json" aria-label="选择规格 JSON 文件" onChange={(e) => onFile(e.target.files?.[0])} />
      <textarea className="input mono" style={{ marginTop: 10, minHeight: 200 }} value={text} onChange={(e) => setText(e.target.value)} aria-label="规格 JSON" placeholder="粘贴 JSON" />
      {err && <div className="banner bad" role="alert" style={{ marginTop: 10 }}><span className="grow">{err}</span></div>}
    </Dialog>
  )
}

function SpecHistoryDialog({ projectId, product, onClose }: { projectId: string; product: string; onClose: () => void }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.specHistory>> | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { api.specHistory(projectId, product).then(setData).catch((e) => setErr(errText(e))) }, [projectId, product])
  return (
    <Dialog open title={`${shortName(product)}规格历史`} onClose={onClose}>
      {err && <div className="banner bad">{err}</div>}
      {!data && !err && <div className="empty"><div className="spinner" /></div>}
      {data && (
        <table className="tbl">
          <thead><tr><th>版本</th><th>尺寸</th><th>出血</th><th>安全</th><th>dpi</th><th>来源 / 时间</th></tr></thead>
          <tbody>
            <tr><td>v{data.current.version}（当前）</td><td>{data.current.widthMm}×{data.current.heightMm}</td><td>{data.current.bleedMm}</td><td>{data.current.safeInsetMm}</td><td>{data.current.dpi}</td><td>{data.current.origin} · {new Date(data.current.updatedAt).toLocaleString()}</td></tr>
            {data.history.map((h) => (
              <tr key={h.version}><td>v{h.version}</td><td>{String(h.data.width_mm)}×{String(h.data.height_mm)}</td><td>{String(h.data.bleed_mm)}</td><td>{String(h.data.safe_inset_mm)}</td><td>{String(h.data.dpi)}</td><td>{String(h.data.origin || '')} · 替换于 {new Date(h.replacedAt).toLocaleString()}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </Dialog>
  )
}
