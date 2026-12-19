// Mirror of backend/app/services/geometry.place() used ONLY for instant feedback while a slider is moving.
// The server response (placement.geometry) is canonical and replaces this as soon as the PATCH returns.
import type { Geometry, Spec } from '../api/types'

export function place(spec: Pick<Spec, 'widthMm' | 'heightMm' | 'bleedMm'>, mw: number, mh: number, sx: number, sy: number, ox: number, oy: number): Geometry {
  const bw = spec.widthMm + 2 * spec.bleedMm
  const bh = spec.heightMm + 2 * spec.bleedMm
  const base = Math.max(bw / mw, bh / mh)
  const w = mw * base * sx
  const h = mh * base * sy
  const x0 = bw / 2 + ox - w / 2
  const y0 = bh / 2 + oy - h / 2
  const E = 1e-6
  const covers = x0 <= E && y0 <= E && x0 + w >= bw - E && y0 + h >= bh - E
  const b = spec.bleedMm
  const coversTrim = x0 <= b + E && y0 <= b + E && x0 + w >= b + spec.widthMm - E && y0 + h >= b + spec.heightMm - E
  const ppi = Math.min(mw / (w / 25.4), mh / (h / 25.4))
  const ix = Math.max(0, Math.min(bw, x0 + w) - Math.max(0, x0))
  const iy = Math.max(0, Math.min(bh, y0 + h) - Math.max(0, y0))
  return { x0, y0, w, h, covers_bleed: covers, covers_trim: coversTrim, effective_ppi: ppi, uncovered_mm2: Math.max(0, bw * bh - ix * iy) }
}

// Where the master image sits (mm) on the face being drawn: the bleed box, or only the trim area (trimOnly).
// PrintBox (flat view + CSS mock-ups) and the 3D preview textures both call this, so every preview uses the server geometry as is.
export function artRectMm(spec: Pick<Spec, 'bleedMm'>, geo: Pick<Geometry, 'x0' | 'y0' | 'w' | 'h'>, trimOnly: boolean) {
  const s = trimOnly ? -spec.bleedMm : 0
  return { x: geo.x0 + s, y: geo.y0 + s, w: geo.w, h: geo.h }
}

export const PRODUCTS = [
  { id: 'postcard', short: '明信片' },
  { id: 'tote-print', short: '帆布袋' },
  { id: 'magnet', short: '冰箱贴' },
] as const

export const shortName = (p: string) => PRODUCTS.find((x) => x.id === p)?.short || p
