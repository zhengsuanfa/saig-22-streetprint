import { X } from 'lucide-react'
import { ReactNode, useEffect, useRef } from 'react'

export function Dialog({ open, title, onClose, children, footer, wide }: { open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])
  return (
    <dialog ref={ref} className="dlg" onClose={onClose} onCancel={(e) => { e.preventDefault(); onClose() }} aria-label={title} style={wide ? { width: 'min(1100px, 96vw)' } : undefined}>
      {open && (
        <>
          <div className="dlg-h"><h3>{title}</h3><button className="iconbtn" aria-label="关闭" onClick={onClose}><X size={20} /></button></div>
          <div className="dlg-b">{children}</div>
          {footer && <div className="dlg-f">{footer}</div>}
        </>
      )}
    </dialog>
  )
}
