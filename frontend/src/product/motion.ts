// Small motion helpers that must NOT pull three.js into the first-screen bundle.
import { useEffect, useState } from 'react'

let glCache: boolean | null = null

/** True when this browser can create a WebGL context. Probes once and releases the probe context at once. */
export function webglAvailable(): boolean {
  if (glCache !== null) return glCache
  try {
    const c = document.createElement('canvas')
    const gl = (c.getContext('webgl2') || c.getContext('webgl')) as WebGLRenderingContext | null
    glCache = !!gl
    gl?.getExtension('WEBGL_lose_context')?.loseContext()
  } catch {
    glCache = false
  }
  return glCache
}

/** Follows the system "reduce motion" setting live. */
export function usePrefersReducedMotion(): boolean {
  const q = '(prefers-reduced-motion: reduce)'
  const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && !!window.matchMedia?.(q).matches)
  useEffect(() => {
    const m = window.matchMedia?.(q)
    if (!m) return
    const on = () => setReduced(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  return reduced
}
