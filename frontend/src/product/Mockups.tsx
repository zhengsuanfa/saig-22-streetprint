import type { Placement } from '../api/types'
import { PrintBox } from './PrintBox'

// Preview-only product mock-ups (shadows, handles, gloss are CSS). Production PDFs never contain any of this.
// The 3D preview (Mockup3D) builds the same bodies from these numbers so the two previews agree.
export const MAGNET_RADIUS_FRAC = 0.12
export const TOTE_MM = { bagW: 380, bagH: 420, printTop: 70 } as const
export function MockFace({ p, width }: { p: Placement; width: number }) {
  const k = width / p.spec.widthMm
  return <PrintBox spec={p.spec} geo={p.geometry} src={p.thumb?.url || p.master?.url} pxPerMm={k} trimOnly alt={`${p.slot} ${p.designName} ${p.spec.label}`} />
}

export function Postcard({ p, width }: { p: Placement; width: number }) {
  return (
    <div style={{ background: '#fbf7ef', padding: width * 0.035, boxShadow: '0 18px 30px rgba(90,60,30,.28), 0 2px 4px rgba(90,60,30,.2)', borderRadius: 3 }}>
      <MockFace p={p} width={width} />
    </div>
  )
}

export function Magnet({ p, width }: { p: Placement; width: number }) {
  return (
    <div style={{ position: 'relative', borderRadius: width * MAGNET_RADIUS_FRAC, overflow: 'hidden', boxShadow: '0 16px 26px rgba(90,60,30,.35), inset 0 0 0 2px rgba(255,255,255,.5)' }}>
      <MockFace p={p} width={width} />
      <div style={{ position: 'absolute', inset: 0, background: 'linear-gradient(135deg, rgba(255,255,255,.45) 0%, rgba(255,255,255,.08) 38%, rgba(255,255,255,0) 60%)', pointerEvents: 'none' }} />
    </div>
  )
}

export function Tote({ p, width }: { p: Placement; width: number }) {
  // bag body ~ 380 × 420 mm; print area is the spec size, centred slightly high
  const bagW = width
  const k = bagW / TOTE_MM.bagW
  const bagH = TOTE_MM.bagH * k
  const printW = p.spec.widthMm * k
  return (
    <div style={{ position: 'relative', width: bagW, height: bagH + 150 * k }}>
      <svg width={bagW} height={160 * k} style={{ position: 'absolute', top: 0, left: 0 }} aria-hidden="true">
        <path d={`M ${bagW * 0.28} ${160 * k} C ${bagW * 0.28} ${10 * k}, ${bagW * 0.45} ${10 * k}, ${bagW * 0.45} ${160 * k}`} stroke="#d8c4a2" strokeWidth={20 * k} fill="none" />
        <path d={`M ${bagW * 0.55} ${160 * k} C ${bagW * 0.55} ${10 * k}, ${bagW * 0.72} ${10 * k}, ${bagW * 0.72} ${160 * k}`} stroke="#d8c4a2" strokeWidth={20 * k} fill="none" />
      </svg>
      <div style={{ position: 'absolute', top: 150 * k, left: 0, width: bagW, height: bagH, background: 'linear-gradient(180deg,#f4ecdc,#ece1cc)', borderRadius: 10 * k,
        boxShadow: '0 22px 40px rgba(90,60,30,.25)', display: 'grid', justifyItems: 'center', paddingTop: TOTE_MM.printTop * k }}>
        <div style={{ boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.04)' }}><MockFace p={p} width={printW} /></div>
      </div>
    </div>
  )
}

export function ProductMock({ p, width }: { p: Placement; width: number }) {
  if (p.product === 'tote-print') return <Tote p={p} width={width} />
  if (p.product === 'magnet') return <Magnet p={p} width={width} />
  return <Postcard p={p} width={width} />
}
