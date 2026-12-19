import { useEffect, useState } from 'react'

type T = { id: number; text: string; kind: 'info' | 'ok' | 'bad' }
let push: ((t: Omit<T, 'id'>) => void) | null = null
let seq = 0

export function toast(text: string, kind: T['kind'] = 'info') {
  push?.({ text, kind })
}

export function ToastHost() {
  const [items, setItems] = useState<T[]>([])
  useEffect(() => {
    push = (t) => {
      const id = ++seq
      setItems((x) => [...x.slice(-3), { ...t, id }])
      setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), t.kind === 'bad' ? 9000 : 4000)
    }
    return () => { push = null }
  }, [])
  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.text}</div>)}
    </div>
  )
}
