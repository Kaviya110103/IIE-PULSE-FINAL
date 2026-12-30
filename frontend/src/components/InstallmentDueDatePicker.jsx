import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { CalendarDays, X } from 'lucide-react'
import toast from 'react-hot-toast'

export default function InstallmentDueDatePicker({ number, value, minDate, disabled, onConfirm }) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState(value || '')
  const [saving, setSaving] = useState(false)
  const root = useRef(null)
  const input = useRef(null)
  const trigger = useRef(null)

  useEffect(() => {
    if (!open) return
    const outside = event => { if (!root.current?.contains(event.target)) setOpen(false) }
    const escape = event => { if (event.key === 'Escape') { setOpen(false); trigger.current?.focus() } }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  return <div ref={root} style={{ position: 'relative', flexShrink: 0 }}>
    <button ref={trigger} type="button" className="counselor-btn counselor-btn-ghost counselor-btn-icon"
      style={{ width: 32, height: 32, padding: 5, justifyContent: 'center' }} disabled={disabled || saving}
      title={`Set installment ${number} due date`} aria-label={`Set installment ${number} due date`}
      aria-haspopup="dialog" aria-expanded={open}
      onClick={() => {
        if (open) { setOpen(false); return }
        flushSync(() => { setDraft(value || ''); setOpen(true) })
        input.current?.focus()
        try { input.current?.showPicker?.() } catch { /* Keep the native date control available on unsupported browsers. */ }
      }}>
      <CalendarDays size={17} />
    </button>
    {open && !disabled && <div role="dialog" aria-label={`Installment ${number} due date`}
      style={{ position: 'absolute', right: 0, top: 38, zIndex: 5, width: 250, maxWidth: 'calc(100vw - 64px)', padding: 12, background: 'white', color: '#0f1b2d', border: '1px solid #d8dde3', borderRadius: 8, boxShadow: '0 6px 22px rgba(0,0,0,.2)' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
        <strong style={{ fontSize: 12 }}>Due date</strong>
        <button type="button" aria-label="Cancel due date" title="Cancel" onClick={() => { setOpen(false); trigger.current?.focus() }}
          style={{ border: 0, background: 'transparent', color: 'inherit', cursor: 'pointer', padding: 4, display: 'flex' }}><X size={16} /></button>
      </div>
      <input ref={input} autoFocus className="counselor-input" aria-label={`Installment ${number} due date`} type="date" required disabled={saving}
        min={minDate || undefined} value={draft} onChange={event => setDraft(event.target.value)} />
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 10 }}>
        <button type="button" className="counselor-btn counselor-btn-primary counselor-btn-sm" disabled={!draft || saving} style={{ minWidth: 64 }}
          onClick={async () => {
            if (!input.current?.reportValidity()) return
            setSaving(true)
            try {
              await onConfirm(draft)
              setOpen(false)
              toast.success('Due date saved', { position: 'top-right' })
              trigger.current?.focus()
            } catch (error) {
              toast.error(error.response?.data?.error || 'Could not save due date. Please try again.', { position: 'top-right' })
            } finally { setSaving(false) }
          }}>{saving ? 'Saving...' : 'OK'}</button>
      </div>
    </div>}
  </div>
}
