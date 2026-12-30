import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { MoreHorizontal, PauseCircle, CalendarClock, PlayCircle, ChevronDown, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../api/client'

export default function StudentPauseActions({ student, batch, pause, disabled, onChange }) {
  const [menu, setMenu] = useState(null)
  const [action, setAction] = useState(null)
  const [reason, setReason] = useState('')
  const [start, setStart] = useState(new Date().toLocaleDateString('en-CA'))
  const [duration, setDuration] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const trigger = useRef(null)
  const menuNode = useRef(null)
  const dialog = useRef(null)
  const name = `${student.first_name} ${student.last_name || ''}`.trim()

  useEffect(() => {
    if (!menu) return
    const outside = event => { if (!menuNode.current?.contains(event.target) && !trigger.current?.contains(event.target)) setMenu(null) }
    const close = () => setMenu(null)
    const escape = event => { if (event.key === 'Escape') { close(); trigger.current?.focus() } }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    window.addEventListener('resize', close)
    document.addEventListener('wheel', outside, { passive: true })
    document.addEventListener('touchmove', outside, { passive: true })
    menuNode.current?.querySelector('button')?.focus({ preventScroll: true })
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
      window.removeEventListener('resize', close)
      document.removeEventListener('wheel', outside)
      document.removeEventListener('touchmove', outside)
    }
  }, [menu])

  useEffect(() => {
    if (!action) return
    dialog.current?.querySelector('textarea, input, button')?.focus()
    const keys = event => {
      if (event.key === 'Escape' && !saving) { event.stopPropagation(); setAction(null); trigger.current?.focus() }
      if (event.key === 'Tab') {
        const controls = [...dialog.current.querySelectorAll('button:not(:disabled), input:not(:disabled), textarea:not(:disabled)')]
        const first = controls[0], last = controls[controls.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
        if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
      }
    }
    document.addEventListener('keydown', keys, true)
    return () => document.removeEventListener('keydown', keys, true)
  }, [action, saving])

  const choose = value => { setMenu(null); setError(''); setReason(''); setDuration(''); setStart(new Date().toLocaleDateString('en-CA')); setAction(value) }
  const submit = async event => {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      const base = `/batches/${batch.id}/students/${student.id}`
      const response = action === 'reactivate'
        ? await api.post(`${base}/reactivate/`, { pause_id: pause.id })
        : await api.post(`${base}/pause/`, { kind: action, reason: reason.trim(), start_date: start, duration_days: action === 'long_leave' ? duration : undefined })
      onChange(response.data)
      toast.success(action === 'reactivate' ? 'Student reactivated' : action === 'hold' ? 'Student placed on Hold' : 'Long Leave saved')
      setAction(null)
      trigger.current?.focus()
    } catch (failure) { setError(failure.response?.data?.error || 'Could not save this change. Please try again.') }
    finally { setSaving(false) }
  }
  const commandStyle = { display: 'flex', alignItems: 'center', gap: 9, width: '100%', border: 0, background: 'transparent', padding: '10px 12px', textAlign: 'left', cursor: 'pointer', color: 'inherit', fontSize: 13 }

  return <>
    <button ref={trigger} type="button" className="employee-btn employee-btn-ghost" aria-haspopup="menu" aria-expanded={Boolean(menu)}
      aria-label={`Actions for ${name}`} title={disabled ? 'Read-only batch record' : pause ? `${pause.kind === 'hold' ? 'Hold: Unhold' : 'Long Leave: Set Active'} for ${name}` : `Actions for ${name}`} disabled={disabled}
      style={{ width: pause ? 130 : 32, height: 32, padding: pause ? '5px 9px' : 5, display: 'inline-flex', alignItems: 'center', justifyContent: pause ? 'space-between' : 'center', borderColor: pause ? pause.kind === 'hold' ? '#dcb7bd' : '#a7c8bf' : undefined, color: pause ? pause.kind === 'hold' ? '#a33d50' : '#287568' : undefined, background: pause ? pause.kind === 'hold' ? '#fbf0f2' : '#eaf4f0' : undefined, fontSize: 12 }}
      onClick={() => {
        if (menu) { setMenu(null); return }
        const bounds = trigger.current.getBoundingClientRect()
        setMenu({ top: Math.min(bounds.bottom + 4, window.innerHeight - 110), left: Math.max(8, Math.min(bounds.right - 180, window.innerWidth - 188)) })
      }}>{pause ? <><span>{pause.kind === 'hold' ? 'Hold' : 'Long Leave'}</span><ChevronDown size={14} /></> : <MoreHorizontal size={19} />}</button>
    {menu && createPortal(<div ref={menuNode} role="menu" aria-label="Student status" style={{ position: 'fixed', ...menu, width: 180, zIndex: 3100, background: '#fff', color: '#18212b', border: '1px solid #dce1e7', borderRadius: 8, boxShadow: '0 8px 24px rgba(0,0,0,.16)', padding: 4 }}>
      {pause ? <button role="menuitem" style={commandStyle} onClick={() => choose('reactivate')}><PlayCircle size={16} />{pause.kind === 'hold' ? 'Unhold' : 'Set Active'}</button> : <>
        <button role="menuitem" style={commandStyle} onClick={() => choose('hold')}><PauseCircle size={16} />Hold</button>
        <button role="menuitem" style={commandStyle} onClick={() => choose('long_leave')}><CalendarClock size={16} />Long Leave</button>
      </>}
    </div>, document.body)}
    {action && createPortal(<div style={{ position: 'fixed', inset: 0, zIndex: 3200, background: 'rgba(0,0,0,.45)', display: 'grid', placeItems: 'center', padding: 16 }} onClick={event => { if (event.target === event.currentTarget && !saving) setAction(null) }}>
      <div ref={dialog} role="dialog" aria-modal="true" aria-label={action === 'hold' ? 'Hold student' : action === 'long_leave' ? 'Long Leave' : 'Reactivate student'} style={{ background: '#fff', color: '#18212b', width: '100%', maxWidth: 420, borderRadius: 8, maxHeight: '90vh', overflowY: 'auto' }}>
        <form onSubmit={submit}>
          <header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '16px 18px', borderBottom: '1px solid #e4e7eb' }}>
            <strong>{action === 'hold' ? 'Hold Student' : action === 'long_leave' ? 'Long Leave' : pause?.kind === 'hold' ? 'Unhold Student' : 'Reactivate Student'}</strong>
            <button type="button" disabled={saving} title="Close" aria-label="Close status dialog" onClick={() => setAction(null)} style={{ border: 0, background: 'transparent', color: 'inherit', display: 'flex', padding: 4 }}><X size={18} /></button>
          </header>
          <div style={{ padding: 18, display: 'grid', gap: 14 }}>
            <div><strong>{name}</strong><div style={{ fontSize: 12, color: '#66717e', marginTop: 3 }}>{student.student_id} · {batch.batch_code || batch.batch_number}</div></div>
            {action !== 'reactivate' && <>
              <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>Start date<input className="employee-input" type="date" required value={start} onChange={event => setStart(event.target.value)} disabled={saving} /></label>
              {action === 'long_leave' && <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>Duration (days)<input className="employee-input" type="number" min="1" max="3650" step="1" required value={duration} onChange={event => setDuration(event.target.value)} disabled={saving} /></label>}
              <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>Reason{action === 'long_leave' ? ' (optional)' : ''}<textarea className="employee-input" rows={3} required={action === 'hold'} maxLength={2000} value={reason} onChange={event => setReason(event.target.value)} disabled={saving} style={{ resize: 'vertical' }} /></label>
            </>}
            {error && <div role="alert" style={{ color: '#b42318', fontSize: 13 }}>{error}</div>}
            <footer style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" className="employee-btn employee-btn-ghost" disabled={saving} onClick={() => setAction(null)}>Cancel</button>
              <button type="submit" className="employee-btn employee-btn-primary" disabled={saving}>{saving ? 'Saving...' : action === 'reactivate' ? 'Reactivate' : 'Submit'}</button>
            </footer>
          </div>
        </form>
      </div>
    </div>, document.body)}
  </>
}
