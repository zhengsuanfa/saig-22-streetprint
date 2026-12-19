import { AlignCenterVertical, ArrowLeft, ArrowRight, Frame, RefreshCw, ShoppingBag, SlidersHorizontal, Square, Undo2 } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError, errText } from '../api/client'
import type { Placement } from '../api/types'
import { ErrorBoundary } from '../ui/ErrorBoundary'
import { toast } from '../ui/toast'
import { place, PRODUCTS, shortName } from './geometry'
import { ProductMock } from './Mockups'
import { PrintBox } from './PrintBox'
import { usePrefersReducedMotion, webglAvailable } from './motion'
import { useWidth } from './useWidth'
import { provenance, useApp } from './ProductApp'

// three.js lives only in this lazily loaded chunk: it is fetched when someone opens the 3D view, never on first paint.
const Mockup3D = lazy(() => import('./Mockup3D'))

const ICONS: Record<string, JSX.Element> = { postcard: <Frame size={28} />, 'tote-print': <ShoppingBag size={28} />, magnet: <Square size={28} /> }

export default function ApplyTab() {
  const { project, revision, placements, reload, param, setParam, go, setSaveState } = useApp()
  const slot = (param('slot') as 'A' | 'B' | 'C') || 'A'
  const product = param('product') || 'postcard'
  const serverP = placements.find((p) => p.slot === slot && p.product === product) || null
  const [local, setLocal] = useState<Placement | null>(serverP)
  const [saving, setSaving] = useState(false)
  const [ease, setEase] = useState(false) // animate the artwork only for button moves (居中/撤销/重置), never while dragging
  const reduced = usePrefersReducedMotion()
  const [wrapRef, wrapW] = useWidth<HTMLDivElement>()
  const timer = useRef<number | null>(null)
  const pendingPatch = useRef<Record<string, unknown>>({})
  const verRef = useRef<{ id: string; version: number } | null>(null)
  if (local) verRef.current = { id: local.id, version: Math.max(local.version, verRef.current?.id === local.id ? verRef.current.version : 0) }

  useEffect(() => { setLocal(serverP) }, [serverP?.id, serverP?.version]) // eslint-disable-line react-hooks/exhaustive-deps

  const flush = useCallback(async () => {
    const cur = verRef.current
    if (!cur || !Object.keys(pendingPatch.current).length) return
    const body = { ...pendingPatch.current, version: cur.version }
    pendingPatch.current = {}
    setSaving(true); setSaveState('saving')
    try {
      const out = await api.patchPlacement(cur.id, body)
      verRef.current = { id: out.id, version: out.version }
      setLocal(out)
      await reload({ quiet: true })
      setSaveState('saved')
    } catch (e) {
      setSaveState('error')
      if (e instanceof ApiError && e.code === 'CONFLICT') { toast('该配置已在别处修改，已载入最新值', 'bad'); await reload({ quiet: true }) }
      else { toast(errText(e), 'bad'); setLocal(serverP) }
    } finally { setSaving(false) }
  }, [reload, serverP, setSaveState])

  const change = (patch: Partial<Placement>, commit: 'now' | 'later' = 'later') => {
    if (!local) return
    setEase(false)
    const next = { ...local, ...patch }
    if (next.masterW && next.masterH) next.geometry = place(next.spec, next.masterW, next.masterH, next.scaleX, next.scaleY, next.offsetXMm, next.offsetYMm)
    setLocal(next)
    setSaveState('dirty')
    Object.assign(pendingPatch.current, patch)
    if (timer.current) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => { flush() }, commit === 'now' ? 0 : 450)
  }

  const act = async (fn: () => Promise<Placement>, msg: string) => {
    setEase(true)
    try { const out = await fn(); verRef.current = { id: out.id, version: out.version }; setLocal(out); await reload({ quiet: true }); toast(msg) } catch (e) { toast(errText(e), 'bad') }
  }

  const designs = revision?.designs || []
  const prov = provenance(revision)
  const slotPlacements = placements.filter((p) => p.slot === slot)
  const sceneItems = useMemo(() => slotPlacements.map((p) => (p.id === local?.id ? local : p)), [placements, slot, local]) // eslint-disable-line react-hooks/exhaustive-deps
  const pickProduct = useCallback((pr: string) => setParam('product', pr), [setParam])
  const readyCount = placements.filter((p) => p.geometry && p.master).length
  const g = local?.geometry
  const warn = useMemo(() => {
    if (!local || !g) return []
    const w: string[] = []
    if (!g.covers_bleed) w.push('图案未铺满出血区（会出现白边），预检将阻止出稿')
    if (g.effective_ppi < local.spec.dpi) w.push(`有效分辨率 ${Math.round(g.effective_ppi)} ppi，低于 ${local.spec.dpi} ppi`)
    return w
  }, [local, g])

  const flat = local?.viewMode === 'flat'
  const view3d = !flat && param('view') === '3d'
  const glOk = useMemo(() => (view3d ? webglAvailable() : true), [view3d])

  if (!project) return null
  if (!revision || !placements.length) return <div className="work"><div className="card main" style={{ gridColumn: '1 / -1' }}><div className="empty">还没有可套用的图案。<button className="btn primary" onClick={() => go('create')}>去生成图案</button></div></div></div>

  const scalePct = local ? Math.round(local.scaleX * 100) : 100

  // drag to move (flat mode). Pixels → mm with the current px/mm.
  const k = local ? Math.min((wrapW - 80) / (local.spec.widthMm + 2 * local.spec.bleedMm), 520 / (local.spec.heightMm + 2 * local.spec.bleedMm)) : 1
  const onDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!local) return
    setEase(false)
    const start = { x: e.clientX, y: e.clientY, ox: local.offsetXMm, oy: local.offsetYMm }
    const el = e.currentTarget
    el.setPointerCapture(e.pointerId)
    let last = { ox: start.ox, oy: start.oy }
    const move = (ev: PointerEvent) => {
      last = { ox: +(start.ox + (ev.clientX - start.x) / k).toFixed(1), oy: +(start.oy + (ev.clientY - start.y) / k).toFixed(1) }
      setLocal((cur) => cur && { ...cur, offsetXMm: last.ox, offsetYMm: last.oy, geometry: place(cur.spec, cur.masterW, cur.masterH, cur.scaleX, cur.scaleY, last.ox, last.oy) })
    }
    const up = () => {
      el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up)
      change({ offsetXMm: last.ox, offsetYMm: last.oy }, 'now')
    }
    el.addEventListener('pointermove', move); el.addEventListener('pointerup', up)
  }

  return (
    <div className="work">
      <section className="card panel" aria-labelledby="apply-h">
        <div className="panel-h"><SlidersHorizontal size={24} color="var(--accent)" /><h2 id="apply-h">套用设置</h2></div>
        <label className="f" htmlFor="slot-sel">方案</label>
        <select id="slot-sel" className="input select" value={slot} onChange={(e) => setParam('slot', e.target.value)}>
          {designs.map((d) => <option key={d.slot} value={d.slot}>{d.slot} {d.name}{d.activeVersion ? ` · v${d.activeVersion.number}` : ''}</option>)}
        </select>
        <label className="f">编辑对象</label>
        <div className="tiles" role="group" aria-label="编辑对象">
          {PRODUCTS.map((p) => (
            <button key={p.id} className="tile" aria-pressed={product === p.id} onClick={() => setParam('product', p.id)}>{ICONS[p.id]}{p.short}</button>
          ))}
        </div>
        {local && (
          <>
            <div className="row between" style={{ marginTop: 18 }}>
              <span style={{ fontSize: 17 }}>{product === 'tote-print' ? '印花区' : '成品尺寸'}</span>
              <span className="chip gray">{local.spec.widthMm} × {local.spec.heightMm} mm · 出血 {local.spec.bleedMm}</span>
            </div>
            <div className="row between" style={{ marginTop: 16 }}>
              <label htmlFor="scale" style={{ fontSize: 17 }}>图案缩放{!local.lockRatio && '（横向）'}</label>
              <span><input aria-label="缩放百分比" className="input" type="number" min={20} max={400} value={scalePct} style={{ width: 84, minHeight: 36, padding: '4px 8px' }}
                onChange={(e) => { const v = Number(e.target.value) / 100; if (v >= 0.2 && v <= 4) change(local.lockRatio ? { scaleX: v, scaleY: v } : { scaleX: v }) }} />%</span>
            </div>
            <input id="scale" className="range" type="range" min={50} max={250} value={scalePct}
              onChange={(e) => { const v = Number(e.target.value) / 100; change(local.lockRatio ? { scaleX: v, scaleY: v } : { scaleX: v }) }} />
            {!local.lockRatio && (
              <>
                <div className="row between"><label htmlFor="scaley" style={{ fontSize: 17 }}>图案缩放（纵向）</label><span>{Math.round(local.scaleY * 100)}%</span></div>
                <input id="scaley" className="range" type="range" min={50} max={250} value={Math.round(local.scaleY * 100)} onChange={(e) => change({ scaleY: Number(e.target.value) / 100 })} />
              </>
            )}
            <div className="row between"><label htmlFor="ox" style={{ fontSize: 17 }}>水平位移</label><span className="mono">{local.offsetXMm.toFixed(1)} mm</span></div>
            <input id="ox" className="range" type="range" min={-60} max={60} step={0.5} value={local.offsetXMm} onChange={(e) => change({ offsetXMm: Number(e.target.value) })} />
            <div className="row between"><label htmlFor="oy" style={{ fontSize: 17 }}>垂直位移</label><span className="mono">{local.offsetYMm.toFixed(1)} mm</span></div>
            <input id="oy" className="range" type="range" min={-60} max={60} step={0.5} value={local.offsetYMm} onChange={(e) => change({ offsetYMm: Number(e.target.value) })} />
            <div className="row between" style={{ marginTop: 10 }}>
              <span style={{ fontSize: 17 }}>对齐</span>
              <button className="btn small outline" style={{ minWidth: 180 }} onClick={() => act(() => api.patchPlacement(local.id, { center: true, version: verRef.current?.version ?? local.version }), '已居中')}><AlignCenterVertical size={18} />居中</button>
            </div>
            <div className="row between" style={{ marginTop: 16 }}>
              <span style={{ fontSize: 17 }} id="lock-l">锁定比例</span>
              <label className="switch"><input type="checkbox" aria-labelledby="lock-l" checked={local.lockRatio} onChange={(e) => change({ lockRatio: e.target.checked, ...(e.target.checked ? { scaleY: local.scaleX } : {}) }, 'now')} /><span className="track" aria-hidden="true" /></label>
            </div>
            {warn.length > 0 && <div className="banner warn" style={{ marginTop: 14 }}><span className="grow">{warn.map((w) => <div key={w}>{w}</div>)}</span></div>}
            <hr className="sep" />
            <div className="row">
              <button className="btn ghost" style={{ flex: 1 }} disabled={!local.canUndo || saving} onClick={() => act(() => api.undoPlacement(local.id), '已撤销')}><Undo2 size={18} />撤销</button>
              <button className="btn outline" style={{ flex: 2 }} onClick={() => act(() => api.resetPlacement(local.id), '已重置位置')}><RefreshCw size={18} />重置位置</button>
            </div>
            <div className="hint" style={{ marginTop: 10 }}>每次修改自动保存到服务端（第 {local.version} 版），生产 PDF 使用同一几何变换。</div>
          </>
        )}
      </section>

      <section className="card main" aria-labelledby="preview-h">
        <div className="panel-h">
          <h2 id="preview-h">商品预览</h2>
          <span className={`chip ${prov.cls}`}>{prov.text}</span>
          <div className="tools">
            <div className="seg" role="group" aria-label="预览方式">
              <button aria-pressed={!flat && !view3d} onClick={() => { setParam('view', '2d'); if (local && flat) change({ viewMode: 'scene' }, 'now') }}>实景</button>
              <button aria-pressed={view3d} title="三件商品的 3D 预览：同一图案与同一几何变换，仅预览" onClick={() => { setParam('view', '3d'); if (local && flat) change({ viewMode: 'scene' }, 'now') }}>3D</button>
              <button aria-pressed={flat} onClick={() => local && change({ viewMode: 'flat' }, 'now')}>平面</button>
            </div>
          </div>
        </div>
        <div ref={wrapRef} style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
          {!flat ? (
            <div className={`scene${view3d && glOk ? ' is-3d' : ''}`} aria-label="实景样机（仅预览，不进入生产稿）" key={view3d ? '3d' : '2d'}>
              {view3d && glOk ? (
                <ErrorBoundary fallback={<><SceneLayout items={sceneItems} width={wrapW} selected={product} onSelect={pickProduct} /><span className="chip warn m3d-note" data-testid="m3d-fallback">3D 预览载入失败，已显示静态样机</span></>}>
                  <Suspense fallback={<><SceneLayout items={sceneItems} width={wrapW} selected={product} onSelect={pickProduct} /><span className="chip gray m3d-note" data-testid="m3d-loading">正在载入 3D 预览…</span></>}>
                    <Mockup3D items={sceneItems} selected={product} onSelect={pickProduct} reduced={reduced} />
                  </Suspense>
                </ErrorBoundary>
              ) : (
                <SceneLayout items={sceneItems} width={wrapW} selected={product} onSelect={pickProduct} />
              )}
              {view3d && !glOk && <span className="chip warn m3d-note" data-testid="m3d-fallback">此浏览器无法使用 WebGL，已显示静态样机</span>}
              <span className="chip gray" style={{ position: 'absolute', left: 14, bottom: 14 }}>{view3d && glOk ? '3D 与实景样机仅用于预览，不会印入生产稿' : '实景样机仅用于预览，阴影/样机不会印入生产稿'}</span>
            </div>
          ) : local && (
            <>
              <div className="flatwrap">
                <PrintBox spec={local.spec} geo={local.geometry} src={local.master?.url || local.thumb?.url} pxPerMm={k} guides ease={ease} regions={local.keyRegions} onPointerDown={onDrag} alt={`${local.slot} ${local.designName} 在 ${local.spec.label} 上的排版`} />
              </div>
              <div className="legend"><span><i style={{ borderColor: '#d81f1f' }} />出血线</span><span><i style={{ borderColor: '#111' }} />裁切线</span><span><i style={{ borderColor: '#1d9a45', borderTopStyle: 'dashed' }} />安全线</span><span className="hint">拖动画面可移动图案</span></div>
            </>
          )}
        </div>
        <div className="foot" style={{ marginTop: 18 }}>
          <span className="label">已套用 {readyCount} 件 <span className="hint">（3 方案 × 3 品类）</span></span>
          <div className="actions">
            <button className="btn ghost" onClick={() => go('create')}><ArrowLeft size={20} />返回创作</button>
            <button className="btn primary" onClick={() => go('check', { product })}>印刷检查<ArrowRight size={20} /></button>
          </div>
        </div>
      </section>
    </div>
  )
}

function SceneLayout({ items, width, selected, onSelect }: { items: Placement[]; width: number; selected: string; onSelect: (p: string) => void }) {
  const W = Math.max(300, width)
  const narrow = W < 620
  const pos: Record<string, React.CSSProperties> = narrow
    ? { postcard: { left: '6%', top: 24 }, magnet: { left: '8%', top: 250 }, 'tote-print': { right: '4%', top: 200 } }
    : { postcard: { left: '5%', top: 50, transform: 'rotate(-4deg)' }, magnet: { left: '14%', top: 340, transform: 'rotate(3deg)' }, 'tote-print': { right: '7%', top: 16 } }
  const toteW = Math.min(narrow ? W * 0.5 : W * 0.34, 340)
  const widths: Record<string, number> = narrow ? { postcard: W * 0.6, magnet: W * 0.3, 'tote-print': toteW } : { postcard: Math.min(W * 0.4, 430), magnet: Math.min(W * 0.15, 160), 'tote-print': toteW }
  return (
    <>
      {items.map((p) => (
        <button key={p.id} className={`mock ${selected === p.product ? 'sel' : ''}`} style={pos[p.product]} onClick={() => onSelect(p.product)} aria-pressed={selected === p.product} aria-label={`编辑 ${shortName(p.product)}`}>
          <ProductMock p={p} width={widths[p.product]} />
        </button>
      ))}
    </>
  )
}
