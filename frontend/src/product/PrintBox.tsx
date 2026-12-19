import type { Geometry, KeyRegion, Spec } from '../api/types'
import { artRectMm } from './geometry'

// Renders the bleed box (or only the trim area) at `pxPerMm`, placing the master exactly where the server geometry says.
export function PrintBox({
  spec, geo, src, pxPerMm, guides = false, regions = [], trimOnly = false, onPointerDown, alt, ease = false,
}: {
  spec: Spec; geo: Geometry | null; src?: string; pxPerMm: number; guides?: boolean; regions?: KeyRegion[]; trimOnly?: boolean; ease?: boolean
  onPointerDown?: (e: React.PointerEvent<HTMLDivElement>) => void; alt?: string
}) {
  const b = spec.bleedMm
  const bw = spec.widthMm + 2 * b
  const bh = spec.heightMm + 2 * b
  const k = pxPerMm
  const W = (trimOnly ? spec.widthMm : bw) * k
  const H = (trimOnly ? spec.heightMm : bh) * k
  const r = geo ? artRectMm(spec, geo, trimOnly) : null
  return (
    <div className={`printbox${ease ? ' ease' : ''}`} style={{ width: W, height: H, cursor: onPointerDown ? 'grab' : undefined, touchAction: onPointerDown ? 'none' : undefined }} onPointerDown={onPointerDown}>
      {r && src && (
        <img src={src} alt={alt || ''} draggable={false} style={{ left: r.x * k, top: r.y * k, width: r.w * k, height: r.h * k }} />
      )}
      {guides && (
        <svg className="guides" width={W} height={H} viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
          <rect x={1} y={1} width={bw * k - 2} height={bh * k - 2} fill="none" stroke="#d81f1f" strokeWidth={2} />
          <rect x={b * k} y={b * k} width={spec.widthMm * k} height={spec.heightMm * k} fill="none" stroke="#111" strokeWidth={1.6} />
          <rect x={(b + spec.safeInsetMm) * k} y={(b + spec.safeInsetMm) * k} width={(spec.widthMm - 2 * spec.safeInsetMm) * k} height={(spec.heightMm - 2 * spec.safeInsetMm) * k}
            fill="none" stroke="#1d9a45" strokeWidth={1.6} strokeDasharray="7 5" />
          {geo && regions.map((r) => {
            const [x0, y0, x1, y1] = r.box
            return (
              <g key={r.name}>
                <rect x={(geo.x0 + x0 * geo.w) * k} y={(geo.y0 + y0 * geo.h) * k} width={(x1 - x0) * geo.w * k} height={(y1 - y0) * geo.h * k} fill="none" stroke="#f08a24" strokeWidth={1.4} strokeDasharray="4 3" />
                <text x={(geo.x0 + x0 * geo.w) * k + 4} y={(geo.y0 + y0 * geo.h) * k + 14} fontSize={12} fill="#c25e0c">{r.name}</text>
              </g>
            )
          })}
        </svg>
      )}
    </div>
  )
}
