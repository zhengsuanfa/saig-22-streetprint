import { useCallback, useRef, useState } from 'react'

// Callback ref + ResizeObserver: works even when the measured element mounts after the first render.
export function useWidth<T extends HTMLElement>(initial = 600): [(el: T | null) => void, number] {
  const [w, setW] = useState(initial)
  const ro = useRef<ResizeObserver | null>(null)
  const ref = useCallback((el: T | null) => {
    ro.current?.disconnect()
    if (!el) return
    setW(el.clientWidth)
    ro.current = new ResizeObserver(() => setW(el.clientWidth))
    ro.current.observe(el)
  }, [])
  return [ref, w]
}
