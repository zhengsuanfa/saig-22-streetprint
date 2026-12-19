// 3D product preview (three.js, loaded only when the user opens the 3D view). Preview only: nothing here reaches the
// server, the print PDFs, the mock-up PNGs or the ZIP. Every face texture is painted from the same artwork file and
// the same server geometry (artRectMm) as the flat view and the CSS mock-ups, so what turns here is what prints.
import { LocateFixed, RotateCcw, RotateCw } from 'lucide-react'
import { useEffect, useRef } from 'react'
import {
  Box3, BoxGeometry, BufferGeometry, CanvasTexture, CubicBezierCurve3, DirectionalLight, DoubleSide, ExtrudeGeometry, Group,
  HemisphereLight, Mesh, MeshBasicMaterial, MeshPhysicalMaterial, MeshStandardMaterial, Object3D, PCFShadowMap, PerspectiveCamera,
  PlaneGeometry, Raycaster, RepeatWrapping, Scene, ShadowMaterial, Shape, ShapeGeometry, SRGBColorSpace, Texture, TubeGeometry,
  Vector2, Vector3, WebGLRenderer,
} from 'three'
import type { Placement } from '../api/types'
import { artRectMm, shortName } from './geometry'
import { MAGNET_RADIUS_FRAC, TOTE_MM } from './Mockups'

type Product = 'postcard' | 'tote-print' | 'magnet'
const ORDER: Product[] = ['postcard', 'magnet', 'tote-print']
const TEX_PX = 1024
const HOME = { yaw: -0.22, pitch: 0.1 }
const LIMIT = { yaw: 1.1, pitch: 0.35 }
const ACCENT = 0xe8632b // --accent

export interface Mockup3DProps {
  items: Placement[]
  selected: string
  onSelect: (product: string) => void
  /** prefers-reduced-motion: no intro, no idle sway, no tweening; frames are drawn only on demand. */
  reduced: boolean
}

interface Ctl { setItems(items: Placement[]): void; setSelected(p: string): void; turn(dir: -1 | 0 | 1): void }

export default function Mockup3D({ items, selected, onSelect, reduced }: Mockup3DProps) {
  const hostRef = useRef<HTMLDivElement>(null)
  const ctl = useRef<Ctl | null>(null)
  const latest = useRef({ items, selected, onSelect })
  latest.current = { items, selected, onSelect }

  useEffect(() => {
    const host = hostRef.current!
    const owned: { dispose(): void }[] = []
    const own = <T extends { dispose(): void }>(x: T): T => { owned.push(x); return x }
    let disposed = false

    const renderer = new WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true, powerPreference: 'low-power' })
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1))
    renderer.outputColorSpace = SRGBColorSpace
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = PCFShadowMap
    const canvas = renderer.domElement
    canvas.setAttribute('aria-hidden', 'true')
    canvas.style.touchAction = 'pan-y' // vertical swipes still scroll the page; horizontal drags turn the view
    host.appendChild(canvas)

    const scene = new Scene()
    const camera = new PerspectiveCamera(28, 1, 10, 10000)
    scene.add(new HemisphereLight(0xfff4e6, 0xcdb08c, 1.75))
    const sun = new DirectionalLight(0xffffff, 1.75)
    sun.position.set(-420, 560, 900)
    sun.castShadow = true
    sun.shadow.mapSize.set(1024, 1024)
    Object.assign(sun.shadow.camera, { left: -800, right: 800, top: 800, bottom: -800, near: 10, far: 4000 })
    sun.shadow.bias = -0.0006
    sun.shadow.radius = 4
    scene.add(sun)

    const pivot = new Group()
    const content = new Group()
    scene.add(pivot)
    pivot.add(content)
    const wall = new Mesh(own(new PlaneGeometry(4000, 4000)), own(new ShadowMaterial({ opacity: 0.17 })))
    wall.position.z = -16
    wall.receiveShadow = true
    pivot.add(wall)

    // ---- materials shared by the bodies (the printed faces get their own) ----
    const paper = own(new MeshStandardMaterial({ color: 0xfbf7ef, roughness: 0.86 }))
    const paperBack = own(new MeshStandardMaterial({ color: 0xf4eee2, roughness: 0.9 }))
    const magnetEdge = own(new MeshPhysicalMaterial({ color: 0xf7f3ec, roughness: 0.25, clearcoat: 1, clearcoatRoughness: 0.15 }))
    const fabric = own(fabricTexture())
    fabric.repeat.set(TOTE_MM.bagW / 30, TOTE_MM.bagH / 30)
    const cloth = own(new MeshStandardMaterial({ color: 0xf1e6d2, map: fabric, roughness: 0.97, side: DoubleSide }))
    const strap = own(new MeshStandardMaterial({ color: 0xd8c4a2, roughness: 0.95 }))

    // ---- one body per product; rebuilt only if the factory size changes ----
    interface Built { root: Group; lift: Group; face: Mesh; faceMat: MeshStandardMaterial; frame: Mesh; frameMat: MeshBasicMaterial; dims: string; geos: BufferGeometry[]; tex: CanvasTexture | null; key: string }
    const built: Partial<Record<Product, Built>> = {}

    function build(prod: Product, w: number, h: number): Built {
      const dims = `${w}x${h}`
      const old = built[prod]
      if (old && old.dims === dims) return old
      if (old) { content.remove(old.root); old.geos.forEach((g) => g.dispose()); old.faceMat.dispose(); old.frameMat.dispose(); old.tex?.dispose() }
      const root = new Group()
      const lift = new Group()
      root.add(lift)
      root.userData.product = prod
      const geos: BufferGeometry[] = []
      const g = <T extends BufferGeometry>(x: T): T => { geos.push(x); return x }
      let face: Mesh
      let faceMat: MeshStandardMaterial
      if (prod === 'postcard') {
        faceMat = new MeshStandardMaterial({ color: 0xffffff, roughness: 0.78 })
        face = new Mesh(g(new BoxGeometry(w, h, 0.9)), [paper, paper, paper, paper, faceMat, paperBack])
        face.castShadow = true
        lift.add(face)
      } else if (prod === 'magnet') {
        const shape = roundedRect(w, h, MAGNET_RADIUS_FRAC * w)
        const body = new Mesh(g(new ExtrudeGeometry(shape, { depth: 2.4, bevelEnabled: true, bevelThickness: 0.8, bevelSize: 0.6, bevelSegments: 4, curveSegments: 14 })), magnetEdge)
        body.castShadow = true
        faceMat = new MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.3, clearcoat: 1, clearcoatRoughness: 0.12 })
        const fg = g(new ShapeGeometry(shape, 14))
        remapUv(fg, w, h)
        face = new Mesh(fg, faceMat)
        face.position.z = 2.4 + 0.8 + 0.06
        lift.add(body, face)
      } else {
        const { bagW, bagH, printTop } = TOTE_MM
        const bulge = (x: number, y: number) => 7 * Math.sin(Math.PI * clamp01((x + bagW / 2) / bagW)) * Math.pow(Math.sin(Math.PI * clamp01((y + bagH / 2) / bagH)), 0.8)
        const bodyGeo = g(new PlaneGeometry(bagW, bagH, 32, 32))
        displace(bodyGeo, 0, bulge)
        const body = new Mesh(bodyGeo, cloth)
        body.castShadow = true
        const cy = bagH / 2 - printTop - h / 2
        const pg = g(new PlaneGeometry(w, h, 18, 18))
        displace(pg, cy, (x, y) => bulge(x, y) + 0.35)
        faceMat = new MeshStandardMaterial({ color: 0xffffff, roughness: 0.94 })
        face = new Mesh(pg, faceMat)
        face.position.y = cy
        lift.add(body, face)
        const hx = bagW * 0.2
        for (const z of [2.5, -2.5]) {
          const curve = new CubicBezierCurve3(new Vector3(-hx, bagH / 2 - 10, z), new Vector3(-hx, bagH / 2 + 190, z), new Vector3(hx, bagH / 2 + 190, z), new Vector3(hx, bagH / 2 - 10, z))
          const handle = new Mesh(g(new TubeGeometry(curve, 48, 5, 10, false)), strap)
          handle.castShadow = true
          lift.add(handle)
        }
      }
      face.userData.face = true
      // accent outline around the printed area of the product being edited (fades in/out with the selection)
      const frameMat = new MeshBasicMaterial({ color: ACCENT, transparent: true, opacity: 0, depthWrite: false })
      const frame = new Mesh(g(frameGeometry(w, h, 3, 2.4)), frameMat)
      frame.position.set(0, prod === 'tote-print' ? face.position.y : 0, prod === 'tote-print' ? 8.5 : prod === 'magnet' ? 3.3 : 0.5)
      frame.visible = false
      lift.add(frame)
      const b: Built = { root, lift, face, faceMat, frame, frameMat, dims, geos, tex: null, key: '' }
      built[prod] = b
      content.add(root)
      return b
    }

    // ---- layout (true relative sizes) + camera fit that keeps clear of the toolbar and the footer note ----
    function layout() {
      const W = Math.max(1, host.clientWidth)
      const H = Math.max(1, host.clientHeight)
      const narrow = W / H < 0.95
      const P = narrow
        ? { postcard: { x: -78, y: -300, rz: -0.05 }, magnet: { x: 112, y: -292, rz: 0.06 }, 'tote-print': { x: 0, y: 0, rz: 0 } }
        : { postcard: { x: -190, y: 70, rz: -0.07 }, magnet: { x: -150, y: -150, rz: 0.05 }, 'tote-print': { x: 175, y: -20, rz: 0 } }
      for (const p of ORDER) {
        const b = built[p]
        if (!b) continue
        b.root.position.set(P[p].x, P[p].y, 0)
        b.root.rotation.z = P[p].rz
      }
      content.position.set(0, 0, 0)
      const saved = ORDER.map((p) => built[p]?.lift.position.clone())
      ORDER.forEach((p) => built[p]?.lift.position.set(0, 0, 0))
      const box = new Box3().setFromObject(content)
      ORDER.forEach((p, i) => { const s = saved[i]; if (s) built[p]?.lift.position.copy(s) })
      if (box.isEmpty()) return
      const c = box.getCenter(new Vector3())
      const size = box.getSize(new Vector3())
      const bar = (host.parentElement?.querySelector('.m3d-bar') as HTMLElement | null)?.offsetHeight ?? 0
      const top = bar + 20
      const bottom = 52
      const availH = Math.max(80, H - top - bottom)
      const t = Math.tan((camera.fov * Math.PI) / 360)
      const dist = Math.max((size.y * H) / (2 * t * availH), (size.x * H) / (2 * t * Math.max(80, W - 32))) * 1.06 + 40
      const worldPerPx = (2 * dist * t) / H
      content.position.set(-c.x, -c.y - ((top - bottom) / 2) * worldPerPx, 0)
      camera.aspect = W / H
      camera.position.set(0, 0, dist)
      camera.near = dist / 20
      camera.far = dist * 4
      camera.lookAt(0, 0, 0)
      camera.updateProjectionMatrix()
    }

    // ---- textures: same file + same geometry as the flat view ----
    const images = new Map<string, Promise<HTMLImageElement>>()
    const loadImage = (url: string) => {
      let pr = images.get(url)
      if (!pr) {
        pr = new Promise<HTMLImageElement>((res, rej) => { const im = new Image(); im.decoding = 'async'; im.onload = () => res(im); im.onerror = () => rej(new Error(url)); im.src = url })
        images.set(url, pr)
      }
      return pr
    }
    const painted = new Set<Product>()
    function paint(prod: Product, p: Placement, img: HTMLImageElement | null) {
      const b = built[prod]
      if (!b) return
      const k = TEX_PX / Math.max(p.spec.widthMm, p.spec.heightMm)
      const W = Math.round(p.spec.widthMm * k)
      const H = Math.round(p.spec.heightMm * k)
      const c = document.createElement('canvas')
      c.width = W
      c.height = H
      const ctx = c.getContext('2d')!
      ctx.fillStyle = '#ffffff'
      ctx.fillRect(0, 0, W, H)
      if (img && p.geometry) {
        const r = artRectMm(p.spec, p.geometry, true)
        ctx.imageSmoothingQuality = 'high'
        ctx.drawImage(img, r.x * k, r.y * k, r.w * k, r.h * k)
      }
      b.tex?.dispose() // texture storage is immutable in WebGL2, so a new canvas means a new texture
      const tex = new CanvasTexture(c)
      tex.colorSpace = SRGBColorSpace
      tex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy())
      b.tex = tex
      b.faceMat.map = tex
      b.faceMat.needsUpdate = true
    }
    function setItems(list: Placement[]) {
      let relayout = false
      for (const p of list) {
        const prod = p.product as Product
        if (!ORDER.includes(prod)) continue
        const before = built[prod]?.dims
        const b = build(prod, p.spec.widthMm, p.spec.heightMm)
        if (before !== b.dims) relayout = true
        const url = p.thumb?.url || p.master?.url || ''
        const geo = p.geometry
        const r = geo ? artRectMm(p.spec, geo, true) : null
        const key = [url, p.spec.widthMm, p.spec.heightMm, p.spec.bleedMm, r ? [r.x, r.y, r.w, r.h].map((v) => v.toFixed(3)).join(',') : '-'].join('|')
        if (b.key === key) continue
        b.key = key
        host.setAttribute(`data-geo-${prod}`, r ? [r.x, r.y, r.w, r.h].map((v) => v.toFixed(2)).join(',') : '')
        if (!url || !r) { paint(prod, p, null); kick(); continue }
        loadImage(url).then((img) => {
          if (disposed || built[prod]?.key !== key) return
          paint(prod, p, img)
          painted.add(prod)
          host.dataset.painted = String(painted.size)
          kick()
        }).catch(() => { if (!disposed) host.dataset.imageError = '1' })
      }
      if (relayout) { layout(); introStart = performance.now() }
      kick()
    }

    // ---- motion state ----
    const cur = { yaw: HOME.yaw, pitch: HOME.pitch }
    const target = { ...HOME }
    let sel = latest.current.selected
    const liftCur: Record<Product, number> = { postcard: 0, magnet: 0, 'tote-print': 0 }
    let introStart = performance.now()
    let lastInteract = -1e9
    let swayT = 0
    let hidden = document.visibilityState === 'hidden'
    let inView = true
    let raf = 0
    let last = performance.now()
    let frames = 0

    const easeOut = (x: number) => 1 - Math.pow(1 - x, 3)
    function step(dt: number, now: number) {
      const a = reduced ? 1 : 1 - Math.exp(-dt * 7)
      if (!reduced && now - lastInteract > 4000) swayT += dt
      const sway = reduced ? 0 : 0.09 * Math.sin((swayT / 9) * Math.PI * 2)
      cur.yaw += (target.yaw - cur.yaw) * a
      cur.pitch += (target.pitch - cur.pitch) * a
      pivot.rotation.set(cur.pitch, cur.yaw + sway, 0)
      ORDER.forEach((p, i) => {
        const b = built[p]
        if (!b) return
        const want = p === sel ? 1 : 0
        liftCur[p] += (want - liftCur[p]) * a
        const intro = reduced ? 1 : easeOut(Math.min(1, Math.max(0, (now - introStart - i * 110) / 650)))
        b.lift.position.set(0, -50 * (1 - intro), 16 * liftCur[p])
        b.lift.scale.setScalar((0.94 + 0.06 * intro) * (1 + 0.035 * liftCur[p]))
        b.frameMat.opacity = 0.95 * liftCur[p] * intro
        b.frame.visible = b.frameMat.opacity > 0.01
      })
    }
    const settled = () => Math.abs(target.yaw - cur.yaw) < 1e-3 && Math.abs(target.pitch - cur.pitch) < 1e-3
    const loopWanted = () => !hidden && inView && !reduced
    function setState() {
      host.dataset.state = hidden || !inView ? 'paused' : reduced ? 'still' : 'running'
      host.dataset.frames = String(frames)
    }
    function hints() {
      const r = host.getBoundingClientRect()
      for (const p of ORDER) {
        const b = built[p]
        if (!b) continue
        const v = new Vector3()
        b.face.getWorldPosition(v)
        v.project(camera)
        host.setAttribute(`data-hit-${p}`, `${Math.round(((v.x + 1) / 2) * r.width)},${Math.round(((1 - v.y) / 2) * r.height)}`)
      }
    }
    function tick(now: number) {
      raf = 0
      const dt = Math.min(0.1, (now - last) / 1000)
      last = now
      step(dt, now)
      renderer.render(scene, camera)
      frames++
      if (reduced || frames % 12 === 0 || settled()) hints()
      setState()
      if (loopWanted()) raf = requestAnimationFrame(tick)
    }
    function kick() {
      if (disposed || raf || hidden) return
      last = performance.now()
      raf = requestAnimationFrame(tick)
    }

    // ---- size, visibility ----
    const ro = new ResizeObserver(() => {
      const w = Math.max(1, host.clientWidth)
      const h = Math.max(1, host.clientHeight)
      renderer.setSize(w, h)
      layout()
      kick()
    })
    ro.observe(host)
    const onVis = () => {
      hidden = document.visibilityState === 'hidden'
      if (hidden && raf) { cancelAnimationFrame(raf); raf = 0 }
      setState()
      if (!hidden) kick()
    }
    document.addEventListener('visibilitychange', onVis)
    const io = new IntersectionObserver((es) => {
      inView = es.some((e) => e.isIntersecting)
      if (!inView && raf) { cancelAnimationFrame(raf); raf = 0 }
      setState()
      if (inView) kick()
    })
    io.observe(host)

    // ---- pointer: drag turns, a click picks the product to edit ----
    const ray = new Raycaster()
    let drag: { x: number; y: number; yaw: number; pitch: number; moved: boolean } | null = null
    const onDown = (e: PointerEvent) => {
      drag = { x: e.clientX, y: e.clientY, yaw: target.yaw, pitch: target.pitch, moved: false }
      lastInteract = performance.now()
    }
    const onMove = (e: PointerEvent) => {
      if (!drag) return
      const dx = e.clientX - drag.x
      const dy = e.clientY - drag.y
      if (!drag.moved && Math.hypot(dx, dy) > 4) { drag.moved = true; canvas.setPointerCapture(e.pointerId) }
      if (!drag.moved) return
      target.yaw = clampAbs(drag.yaw + dx * 0.006, LIMIT.yaw)
      target.pitch = clampAbs(drag.pitch + dy * 0.004, LIMIT.pitch)
      lastInteract = performance.now()
      kick()
    }
    const onUp = (e: PointerEvent) => {
      const d = drag
      drag = null
      if (!d || d.moved) return
      const r = canvas.getBoundingClientRect()
      ray.setFromCamera(new Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera)
      const hit = ray.intersectObjects(content.children, true)[0]
      let o: Object3D | null = hit?.object ?? null
      while (o && !o.userData.product) o = o.parent
      if (o) latest.current.onSelect(o.userData.product as string)
    }
    const onCancel = () => { drag = null }
    canvas.addEventListener('pointerdown', onDown)
    canvas.addEventListener('pointermove', onMove)
    canvas.addEventListener('pointerup', onUp)
    canvas.addEventListener('pointercancel', onCancel)

    ctl.current = {
      setItems,
      setSelected(p) { sel = p; host.dataset.selected = p; kick() },
      turn(dir) {
        lastInteract = performance.now()
        if (dir === 0) Object.assign(target, HOME)
        else target.yaw = clampAbs(target.yaw + dir * 0.45, LIMIT.yaw)
        kick()
      },
    }
    host.dataset.selected = sel
    host.dataset.motion = reduced ? 'reduced' : 'full'
    setItems(latest.current.items)
    setState()

    return () => {
      disposed = true
      ctl.current = null
      if (raf) cancelAnimationFrame(raf)
      ro.disconnect()
      io.disconnect()
      document.removeEventListener('visibilitychange', onVis)
      canvas.removeEventListener('pointerdown', onDown)
      canvas.removeEventListener('pointermove', onMove)
      canvas.removeEventListener('pointerup', onUp)
      canvas.removeEventListener('pointercancel', onCancel)
      for (const p of ORDER) { const b = built[p]; if (b) { b.geos.forEach((g) => g.dispose()); b.faceMat.dispose(); b.frameMat.dispose(); b.tex?.dispose() } }
      owned.forEach((x) => x.dispose())
      renderer.dispose()
      renderer.forceContextLoss()
      canvas.remove()
      host.dataset.state = 'disposed'
    }
  }, [reduced])

  useEffect(() => { ctl.current?.setItems(items) }, [items])
  useEffect(() => { ctl.current?.setSelected(selected) }, [selected])

  const label = `三件商品的 3D 预览（仅预览，不进入生产稿）：${items.map((p) => `${shortName(p.product)} ${p.spec.widthMm}×${p.spec.heightMm} mm`).join('，')}`
  return (
    <div className="m3d" data-testid="mockup-3d">
      <div ref={hostRef} className="m3d-canvas" role="img" aria-label={label} data-testid="mockup-3d-canvas" />
      <div className="m3d-bar">
        <span className="chip gray">按真实尺寸比例 · 拖动旋转 · 点选商品切换编辑对象{reduced ? ' · 已按系统设置减少动态' : ''}</span>
        <div className="m3d-tools" role="group" aria-label="3D 视角">
          <button type="button" className="btn small ghost" onClick={() => ctl.current?.turn(-1)} aria-label="向左旋转 3D 视角"><RotateCcw size={16} />左转</button>
          <button type="button" className="btn small ghost" onClick={() => ctl.current?.turn(1)} aria-label="向右旋转 3D 视角"><RotateCw size={16} />右转</button>
          <button type="button" className="btn small ghost" onClick={() => ctl.current?.turn(0)} aria-label="复位 3D 视角"><LocateFixed size={16} />复位</button>
        </div>
      </div>
    </div>
  )
}

function clamp01(x: number) { return Math.min(1, Math.max(0, x)) }
function clampAbs(x: number, m: number) { return Math.min(m, Math.max(-m, x)) }

function roundedRect(w: number, h: number, r: number): Shape {
  const s = new Shape()
  const x = -w / 2
  const y = -h / 2
  s.moveTo(x + r, y)
  s.lineTo(x + w - r, y)
  s.quadraticCurveTo(x + w, y, x + w, y + r)
  s.lineTo(x + w, y + h - r)
  s.quadraticCurveTo(x + w, y + h, x + w - r, y + h)
  s.lineTo(x + r, y + h)
  s.quadraticCurveTo(x, y + h, x, y + h - r)
  s.lineTo(x, y + r)
  s.quadraticCurveTo(x, y, x + r, y)
  return s
}

/** A flat rectangular ring `t` mm wide, `gap` mm outside a w×h face. */
function frameGeometry(w: number, h: number, gap: number, t: number): ShapeGeometry {
  const ow = w / 2 + gap + t
  const oh = h / 2 + gap + t
  const iw = w / 2 + gap
  const ih = h / 2 + gap
  const s = new Shape()
  s.moveTo(-ow, -oh); s.lineTo(ow, -oh); s.lineTo(ow, oh); s.lineTo(-ow, oh); s.lineTo(-ow, -oh)
  const hole = new Shape()
  hole.moveTo(-iw, -ih); hole.lineTo(-iw, ih); hole.lineTo(iw, ih); hole.lineTo(iw, -ih); hole.lineTo(-iw, -ih)
  s.holes.push(hole)
  return new ShapeGeometry(s)
}

/** ShapeGeometry UVs are in shape units; map them to 0..1 over the face so the texture covers the trim exactly. */
function remapUv(g: BufferGeometry, w: number, h: number) {
  const pos = g.attributes.position
  const uv = g.attributes.uv
  for (let i = 0; i < uv.count; i++) uv.setXY(i, (pos.getX(i) + w / 2) / w, (pos.getY(i) + h / 2) / h)
  uv.needsUpdate = true
}

/** Pushes plane vertices out along +z (cloth bulge). `oy` is the plane's y offset inside the bag. */
function displace(g: BufferGeometry, oy: number, f: (x: number, y: number) => number) {
  const pos = g.attributes.position
  for (let i = 0; i < pos.count; i++) pos.setZ(i, f(pos.getX(i), pos.getY(i) + oy))
  pos.needsUpdate = true
  g.computeVertexNormals()
}

/** A small procedural canvas weave so the bag reads as cloth (no image file, nothing to license). */
function fabricTexture(): Texture {
  const c = document.createElement('canvas')
  c.width = c.height = 64
  const ctx = c.getContext('2d')!
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, 64, 64)
  for (let i = 0; i < 64; i += 2) {
    ctx.fillStyle = `rgba(120,90,50,${i % 4 ? 0.05 : 0.09})`
    ctx.fillRect(0, i, 64, 1)
    ctx.fillStyle = `rgba(120,90,50,${i % 4 ? 0.04 : 0.07})`
    ctx.fillRect(i, 0, 1, 64)
  }
  const t = new CanvasTexture(c)
  t.wrapS = t.wrapT = RepeatWrapping
  t.colorSpace = SRGBColorSpace
  return t
}

