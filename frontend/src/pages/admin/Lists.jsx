import { useState, useEffect, useCallback, useRef } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import api from '../../api/client'
import { ConfirmModal } from '../../components/common/index.jsx'
import { useAuth } from '../../context/AuthContext'
import toast from 'react-hot-toast'
import SearchableSelect from '../../components/common/SearchableSelect'
import { CheckCircle2 } from 'lucide-react'
import { savedInstallments, editInstallment } from '../../feeInstallments'

// ── Design tokens (match AdminPages) ─────────────────────────────────────────
const T = {
  navy: '#0f1b2d',
  navyMid: '#1a2e4a',
  navyLight: '#243b55',
  amber: '#f4a940',
  amberLight: '#fcd17a',
  teal: '#2ec4b6',
  rose: '#e84855',
  sage: '#4caf81',
  slate: '#8099b3',
  slateLight: '#b8ccdf',
  white: '#f8fafc',
  border: 'rgba(15,27,45,0.08)',
  shadow: '0 4px 24px rgba(15,27,45,0.10)',
  shadowMd: '0 8px 40px rgba(15,27,45,0.14)',
}
const parseCourseDuration = (duration) => {
  const value = String(duration || '').trim().toLowerCase()
  const match = value.match(/^([1-9]\d*)\s*(day|days|month|months)$/)
  if (!match) {
    return {
      error: 'Selected course has missing or invalid duration. Please update the course duration first.',
    }
  }
  return { amount: Number(match[1]), unit: match[2] }
}

const formatDateInput = (date) => {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) return ''
  const year = String(date.getFullYear()).padStart(4, '0')
  if (!/^\d{4}$/.test(year) || Number(year) < 1000) return ''
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

const isValidDateInput = (value) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ''))) return false
  const [year, month, day] = value.split('-').map(Number)
  const date = new Date(year, month - 1, day)
  return date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day
}

const addCalendarMonths = (startDate, months) => {
  if (!isValidDateInput(startDate)) return ''
  const [year, month, day] = startDate.split('-').map(Number)
  const targetMonthIndex = month - 1 + months
  const targetYear = year + Math.floor(targetMonthIndex / 12)
  const targetMonth = ((targetMonthIndex % 12) + 12) % 12
  const lastDay = new Date(targetYear, targetMonth + 1, 0).getDate()
  return formatDateInput(new Date(targetYear, targetMonth, Math.min(day, lastDay)))
}

const getBatchDisplayName = (batch) => batch?.batch_code || batch?.display_name || batch?.batch_number || 'N/A'

const calculateBatchEndDate = (duration, startDate) => {
  if (!startDate) return { endDate: '', error: '' }
  if (!isValidDateInput(startDate)) return { endDate: '', error: 'Enter a valid start date in YYYY-MM-DD format.' }
  const parsed = parseCourseDuration(duration)
  if (parsed.error) return { endDate: '', error: parsed.error }

  if (parsed.unit.startsWith('month')) {
    return { endDate: addCalendarMonths(startDate, parsed.amount), error: '' }
  }

  const [year, month, day] = startDate.split('-').map(Number)
  const date = new Date(year, month - 1, day)
  date.setDate(date.getDate() + parsed.amount)
  const endDate = formatDateInput(date)
  return { endDate, error: endDate ? '' : 'Calculated end date is invalid.' }
}

const css = `
  @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600;700&family=DM+Sans:wght@300;400;500;600&display=swap');

  .ls-root { font-family: 'DM Sans', sans-serif; color: ${T.navy}; }
  .ls-root h1, .ls-root h2, .ls-root h3, .ls-root h4, .ls-root h5 { font-family: 'Playfair Display', serif; }

  .ls-card {
    background: #fff; border-radius: 16px;
    box-shadow: ${T.shadow}; border: 1px solid ${T.border}; overflow: hidden;
  }
  .ls-card-header {
    padding: 16px 22px; border-bottom: 1px solid ${T.border};
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px;
  }
  .ls-card-header h5 { margin: 0; font-family: 'Playfair Display'; font-size: 17px; font-weight: 600; }

  .ls-page-header {
    margin-bottom: 24px; padding-bottom: 18px; border-bottom: 2px solid ${T.border};
    display: flex; align-items: flex-start; justify-content: space-between; flex-wrap: wrap; gap: 12px;
  }
  .ls-page-header h3 {
    margin: 0 0 4px; font-size: 24px;
    background: linear-gradient(135deg,${T.navy},${T.navyLight});
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
  }
  .ls-page-header p { margin: 0; color: ${T.slate}; font-size: 13.5px; }

  .ls-table { width: 100%; border-collapse: collapse; }
  .ls-table th {
    background: linear-gradient(135deg,${T.navy},${T.navyMid});
    color: white; font-size: 11px; font-weight: 600;
    letter-spacing: .7px; text-transform: uppercase;
    padding: 13px 14px; text-align: left; white-space: nowrap;
  }
  .ls-table td {
    padding: 12px 14px; border-bottom: 1px solid ${T.border};
    font-size: 13.5px; color: ${T.navy};
  }
  .ls-table tr:last-child td { border-bottom: none; }
  .ls-table tr { transition: background .15s; }
  .ls-table tr:hover td { background: rgba(244,169,64,.04); }

  .ls-btn {
    display: inline-flex; align-items: center; gap: 7px;
    padding: 9px 18px; border-radius: 10px; border: none;
    font-family: 'DM Sans'; font-weight: 600; font-size: 13px;
    cursor: pointer; transition: all .18s; white-space: nowrap;
  }
  .ls-btn-primary { background: ${T.amber}; color: ${T.navy}; }
  .ls-btn-primary:hover { background: ${T.amberLight}; transform: translateY(-1px); box-shadow: 0 4px 14px rgba(244,169,64,.35); }
  .ls-btn-ghost { background: transparent; color: ${T.slate}; border: 1.5px solid ${T.border}; }
  .ls-btn-ghost:hover { background: ${T.white}; color: ${T.navy}; border-color: ${T.slateLight}; }
  .ls-btn-danger { background: ${T.rose}; color: white; }
  .ls-btn-danger:hover { filter: brightness(1.1); }
  .ls-btn-teal { background: ${T.teal}; color: white; }
  .ls-btn-teal:hover { filter: brightness(1.08); }
  .ls-btn-sm { padding: 5px 12px; font-size: 12px; border-radius: 8px; }
  .ls-btn-icon { padding: 7px 10px; border-radius: 8px; }

  .ls-input {
    padding: 9px 13px; border: 1.5px solid ${T.border};
    border-radius: 10px; font-family: 'DM Sans'; font-size: 13px;
    outline: none; transition: border .18s, box-shadow .18s; background: ${T.white};
    width: 100%; box-sizing: border-box; color: ${T.navy};
  }
  .ls-input:focus { border-color: ${T.amber}; box-shadow: 0 0 0 3px rgba(244,169,64,.15); }
  .ls-input:read-only { background: #f5f7fa; color: ${T.slate}; }

  .ls-select {
    padding: 9px 13px; border: 1.5px solid ${T.border};
    border-radius: 10px; font-family: 'DM Sans'; font-size: 13px;
    outline: none; transition: border .18s; background: ${T.white};
    width: 100%; box-sizing: border-box; color: ${T.navy};
    -webkit-appearance: none; appearance: none;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='8' viewBox='0 0 12 8'%3E%3Cpath d='M1 1l5 5 5-5' stroke='%238099b3' stroke-width='1.5' fill='none' stroke-linecap='round'/%3E%3C/svg%3E");
    background-repeat: no-repeat; background-position: right 12px center; padding-right: 32px;
  }
  .ls-select:focus { border-color: ${T.amber}; box-shadow: 0 0 0 3px rgba(244,169,64,.15); }

  .ls-label { display: block; font-weight: 600; font-size: 13px; margin-bottom: 5px; color: ${T.navy}; }
  .ls-fg { margin-bottom: 16px; }
  .ls-hint { color: ${T.slate}; font-size: 11.5px; margin-top: 4px; display: block; }
  .ls-req { color: ${T.rose}; margin-left: 3px; }

  /* Modal - Normal full page behavior */
  .ls-modal-overlay {
    position: fixed; inset: 0;
    background: rgba(0,0,0,0.5);
    z-index: 1000;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow-y: auto;
  }
  .ls-modal {
    background: #fff;
    border-radius: 20px;
    width: 100%;
    max-height: 90vh;
    margin: 20px;
    display: flex;
    flex-direction: column;
    box-shadow: 0 20px 60px rgba(0,0,0,0.3);
  }
  .ls-modal-header {
    padding: 20px 28px;
    background: #fff;
    border-bottom: 1px solid ${T.border};
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-radius: 20px 20px 0 0;
  }
  .ls-modal-header h5 {
    margin: 0;
    font-family: 'Playfair Display', serif;
    font-size: 20px;
    font-weight: 600;
    color: ${T.navy};
  }
  .ls-modal-close {
    background: #f1f5f9;
    border: none;
    width: 36px;
    height: 36px;
    border-radius: 50%;
    cursor: pointer;
    font-size: 16px;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: all 0.2s ease;
    color: ${T.slate};
  }
  .ls-modal-close:hover {
    background: #e2e8f0;
    color: ${T.navy};
  }
  .ls-modal-body {
    padding: 28px;
    overflow-y: auto;
    flex: 1;
  }

  /* Badge */
  .ls-badge {
    display: inline-flex; align-items: center; padding: 3px 10px;
    border-radius: 20px; font-size: 11.5px; font-weight: 600; white-space: nowrap; letter-spacing: .2px;
  }

  .ls-avatar {
    display: flex; align-items: center; justify-content: center;
    font-weight: 700; color: white; flex-shrink: 0; font-family: 'DM Sans';
  }

  .ls-empty { padding: 60px; text-align: center; color: ${T.slate}; }
  .ls-empty-icon { font-size: 36px; opacity: .18; margin-bottom: 12px; }

  .ls-alert-info { background: #e4f2fd; border: none; border-radius: 10px; padding: 10px 14px; font-size: 13px; color: #1260a0; }
  .ls-alert-success { background: #e8f8f0; border: none; border-radius: 10px; padding: 10px 14px; font-size: 13px; color: #1a6b3e; }
  .ls-alert-warning { background: #fef5e4; border: none; border-radius: 10px; padding: 10px 14px; font-size: 13px; color: #8a5a00; }

  .ls-divider { border: none; border-top: 1px solid ${T.border}; margin: 20px 0; }

  .ls-row-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  @media(max-width:640px) { .ls-row-grid-2 { grid-template-columns: 1fr; } }
`

// ── Shared components ─────────────────────────────────────────────────────────
function Styles() { return <style>{css}</style> }

const Spin = () => (
  <div style={{ padding: 56, textAlign: 'center' }}>
    <div style={{ width: 34, height: 34, border: `3px solid ${T.border}`, borderTopColor: T.amber, borderRadius: '50%', animation: 'lsSpin 1s linear infinite', margin: '0 auto' }} />
    <style>{`@keyframes lsSpin{to{transform:rotate(360deg)}}`}</style>
  </div>
)

const Empty = ({ msg = 'No data found.' }) => (
  <div className="ls-empty"><div className="ls-empty-icon"><i className="fas fa-inbox" /></div><p style={{ margin: 0, fontFamily: "'Playfair Display'", fontSize: 16 }}>{msg}</p></div>
)

const gradients = [
  'linear-gradient(135deg,#f4a940,#e8843a)',
  'linear-gradient(135deg,#2ec4b6,#1a9e93)',
  'linear-gradient(135deg,#e84855,#c62d39)',
  'linear-gradient(135deg,#4caf81,#2d8a5e)',
  'linear-gradient(135deg,#667eea,#764ba2)',
]
const avatarGrad = (name = '') => gradients[(name.charCodeAt(0) || 0) % gradients.length]

function Avatar({ name = '', size = 34, radius = 9 }) {
  return (
    <div className="ls-avatar" style={{ width: size, height: size, borderRadius: radius, background: avatarGrad(name), fontSize: size * 0.38 }}>
      {name?.[0]?.toUpperCase() || '?'}
    </div>
  )
}
function Badge({ text, variant = 'default' }) {
  const variants = {
    success: { bg: '#e8f8f0', color: '#1a6b3e' },
    danger: { bg: '#fdeaec', color: '#9b1c27' },
    warning: { bg: '#fef5e4', color: '#8a5a00' },
    info: { bg: '#e4f2fd', color: '#1260a0' },
    teal: { bg: '#e0f7f5', color: '#1a7a72' },
    primary: { bg: '#fef0d9', color: '#8a5a00' },
    default: { bg: '#f0f3f7', color: T.slate },
  }
  const s = variants[variant] || variants.default
  return <span className="ls-badge" style={{ background: s.bg, color: s.color }}>{text}</span>
}

// Form field helper
const FG = ({ label, required, children, hint }) => (
  <div className="ls-fg">
    <label className="ls-label">{label}{required && <span className="ls-req">*</span>}</label>
    {children}
    {hint && <span className="ls-hint">{hint}</span>}
  </div>
)

const Inp = (props) => <input className="ls-input" {...props} />
const Sel = ({ children, ...props }) => <SearchableSelect className="ls-select" {...props}>{children}</SearchableSelect>

// Modal - Normal full page behavior, no animations
function Modal({ open, onClose, title, children, size = 'lg' }) {
  if (!open) return null
  const maxW = { xl: 960, lg: 820, md: 600, sm: 460 }[size] || 820
  return (
    <div className="ls-modal-overlay" onClick={e => e.target === e.currentTarget && onClose()}>
      <div className="ls-modal" style={{ maxWidth: maxW }}>
        <div className="ls-modal-header">
          <h5>{title}</h5>
          <button className="ls-modal-close" onClick={onClose}>✕</button>
        </div>
        <div className="ls-modal-body">{children}</div>
      </div>
    </div>
  )
}

// Page header
function PH({ title, sub, btn, compactActions = false }) {
  return (
    <div className="ls-page-header" style={compactActions ? { justifyContent: 'flex-start', alignItems: 'center', gap: 24 } : undefined}>
      <div><h3>{title}</h3>{sub && <p>{sub}</p>}</div>
      {btn}
    </div>
  )
}

// Section header (table header bar)
function SH({ title, count, actions }) {
  return (
    <div className="ls-card-header">
      <h5>{title}{count != null && <span style={{ color: T.slate, fontWeight: 400, fontFamily: "'DM Sans'", fontSize: 14, marginLeft: 8 }}>({count})</span>}</h5>
      {actions}
    </div>
  )
}

// ── Designation badge helper ──────────────────────────────────────────────────
const desigVariant = { counselor: 'info', trainer: 'teal', mentor: 'primary', hr: 'warning', admin_staff: 'default' }

// ══════════════════════════════════════════════════════════════════════════════
// EMPLOYEES LIST
// ══════════════════════════════════════════════════════════════════════════════
export function EmployeesList() {
  const [data, setData] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [showForm, setShowForm] = useState(false)
  const [editItem, setEditItem] = useState(null)
  const [deleteId, setDeleteId] = useState(null)
  const [nextStaffId, setNextStaffId] = useState('')

const designation = new URLSearchParams(window.location.search).get('designation')

const load = useCallback(() => {
  setLoading(true)

  api.get('/employees/')
    .then(r => {
      let data = r.data.results || r.data || []

      if (designation) {
        data = data.filter(
          emp => emp.designation?.toLowerCase().trim() === designation.toLowerCase().trim()
        )
      }

      setData(data)
    })
    .catch(err => {
      console.error('Employees load error:', err)
      setData([])
    })
    .finally(() => setLoading(false))
}, [designation])

useEffect(() => {
  load()
}, [load])
  const openAdd = async () => {
    try { const r = await api.get('/generate/staff-id/'); setNextStaffId(r.data.staff_id) } catch { setNextStaffId('') }
    setEditItem(null); setShowForm(true)
  }

  const filtered = data.filter(e =>
    `${e.first_name} ${e.last_name} ${e.staff_id} ${e.designation} ${e.email}`.toLowerCase().includes(search.toLowerCase())
  )

  return (
    <div className="ls-root">
      <Styles />
      <PH title="👨‍💼 Employees" sub="Manage trainers, mentors, counselors & staff"
        btn={<button className="ls-btn ls-btn-primary" onClick={openAdd}><i className="fas fa-plus" />Add Employee</button>} />

      <div className="ls-card">
        <SH title="All Employees" count={filtered.length} actions={
          <div style={{ display: 'flex', gap: 8 }}>
            <input className="ls-input" style={{ width: 220 }} placeholder="Search employees..." value={search} onChange={e => setSearch(e.target.value)} />
            <button className="ls-btn ls-btn-ghost ls-btn-icon" onClick={load}><i className="fas fa-sync-alt" /></button>
          </div>
        } />
        {loading ? <Spin /> : filtered.length === 0 ? <Empty msg="No employees found." /> : (
          <div style={{ overflowX: 'auto' }}>
            <table className="ls-table">
              <thead>
                <tr><th>#</th><th>Employee</th><th>Designation</th><th>Branch</th><th>Email</th><th>Mobile</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {filtered.map((e, i) => (
                  <tr key={e.id}>
                    <td style={{ color: T.slate, fontSize: 12 }}>{i + 1}</td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <Avatar name={e.first_name} />
                        <div>
                          <div style={{ fontWeight: 600 }}>{e.first_name} {e.last_name || ''}</div>
                          <div style={{ fontSize: 11, color: T.slate }}>{e.staff_id}</div>
                        </div>
                      </div>
                    </td>
                    <td><Badge text={e.designation} variant={desigVariant[e.designation] || 'default'} /></td>
                    <td style={{ fontSize: 13 }}>{e.branch}</td>
                    <td style={{ fontSize: 12, color: T.slate }}>{e.email}</td>
                    <td style={{ fontSize: 13 }}>{e.mobile_no}</td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button className="ls-btn ls-btn-ghost ls-btn-sm" onClick={() => { setEditItem(e); setShowForm(true) }}><i className="fas fa-edit" /> Edit</button>
                        <button className="ls-btn ls-btn-danger ls-btn-sm" onClick={() => setDeleteId(e.id)}><i className="fas fa-trash-alt" /></button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {showForm && <EmployeeForm item={editItem} nextStaffId={nextStaffId} onClose={() => setShowForm(false)}
        onSaved={(newId) => { setShowForm(false); load(); if (newId) setNextStaffId(newId) }} />}
      <ConfirmModal open={!!deleteId} onClose={() => setDeleteId(null)} onConfirm={async () => {
        try { await api.delete(`/employees/${deleteId}/`); toast.success('Employee deleted'); setDeleteId(null); load() }
        catch { toast.error('Delete failed') }
      }} title="Delete Employee" message="Are you sure? This cannot be undone." danger />
    </div>
  )
}

function EmployeeForm({ item, nextStaffId, onClose, onSaved }) {
  const isEdit = !!item
  const [form, setForm] = useState({
    employee_name: item ? `${item.first_name} ${item.last_name || ''}`.trim() : '',
    email: item?.email || '',
    role: item?.designation || 'mentor',
    mobile_no: item?.mobile_no || '',
    date_of_birth: item?.date_of_birth || '',
    branch: item?.branch || '100ft',
    address: item?.address || '',
    gender: item?.gender || 'Male',
  })
  const [photo, setPhoto] = useState(null)
  const [idProof, setIdProof] = useState(null)
  const [signature, setSignature] = useState(null)
  const [saving, setSaving] = useState(false)
  const f = (k, v) => setForm(p => ({ ...p, [k]: v }))

  const save = async e => {
    e.preventDefault(); setSaving(true)
    try {
      const fd = new FormData()
      if (isEdit) {
        const parts = form.employee_name.trim().split(' ', 2)
        fd.append('first_name', parts[0] || '')
        fd.append('last_name', parts[1] || '')
        fd.append('email', form.email)
        fd.append('designation', form.role)
        fd.append('mobile_no', form.mobile_no)
        fd.append('date_of_birth', form.date_of_birth)
        fd.append('branch', form.branch)
        fd.append('address', form.address)
        fd.append('gender', form.gender)
        if (photo) fd.append('photo', photo)
        if (idProof) fd.append('id_proof', idProof)
        if (signature) fd.append('signature', signature)
        await api.patch(`/employees/${item.id}/`, fd)
        toast.success('Employee updated!')
        onSaved()
      } else {
        Object.entries(form).forEach(([k, v]) => { if (v) fd.append(k, v) })
        if (photo) fd.append('photo', photo)
        if (idProof) fd.append('id_proof', idProof)
        if (signature) fd.append('signature', signature)
        const r = await api.post('/employees/create/', fd)
        toast.success(r.data.message || 'Employee added!')
        onSaved(r.data.next_staff_id)
      }
    } catch (err) {
      const d = err.response?.data || {}
      toast.error(d.error || d.detail || Object.values(d)[0]?.[0] || 'Save failed')
    } finally { setSaving(false) }
  }

  return (
    <Modal open onClose={onClose} title={isEdit ? `Edit Employee — ${item.staff_id}` : 'Add Employee'}>
      <form onSubmit={save} encType="multipart/form-data">
        <div className="ls-row-grid-2">
          <div>
            <FG label="Staff ID" hint="Auto-generated by system">
              <Inp value={isEdit ? item.staff_id : (nextStaffId || 'Auto-generated')} readOnly />
            </FG>
            <FG label="Employee Name" required>
              <Inp value={form.employee_name} onChange={e => f('employee_name', e.target.value)} placeholder="Full name" required />
            </FG>
            <FG label="Email" required>
              <Inp type="email" value={form.email} onChange={e => f('email', e.target.value)} placeholder="email@example.com" required />
            </FG>
            <FG label="Role" required>
              <Sel value={form.role} onChange={e => f('role', e.target.value)} required>
                <option value="" disabled>Select Role</option>
                {['counselor', 'mentor'].map(r => <option key={r} value={r}>{r.charAt(0).toUpperCase() + r.slice(1).replace('_', ' ')}</option>)}
              </Sel>
            </FG>
            <FG label="Mobile No" required>
              <Inp type="tel" maxLength={10} value={form.mobile_no} onChange={e => f('mobile_no', e.target.value)} placeholder="10-digit number" required />
            </FG>
            <FG label="Date of Birth" required>
              <Inp type="date" value={form.date_of_birth} onChange={e => f('date_of_birth', e.target.value)} required />
            </FG>
            {!isEdit && (
              <div className="ls-alert-info">
                <i className="fas fa-info-circle" style={{ marginRight: 8 }} />
                Login: <strong>Username</strong> = Email &nbsp;·&nbsp; <strong>Password</strong> = Mobile No
              </div>
            )}
          </div>
          <div>
            <FG label="Profile Photo" hint="Optional — JPG, PNG">
              <Inp type="file" accept="image/*" onChange={e => setPhoto(e.target.files[0])} />
            </FG>
            <FG label="ID Proof" hint="Optional — PDF, JPG, PNG">
              <Inp type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={e => setIdProof(e.target.files[0])} />
            </FG>
            <FG label="Signature" hint="Optional — image under 2 MB">
              <Inp type="file" accept="image/*" onChange={e => setSignature(e.target.files[0])} />
              <small>Please provide your digital signature. It will appear on your students' course completion certificates.</small>
            </FG>
            <FG label="Branch" required>
              <Sel value={form.branch} onChange={e => f('branch', e.target.value)} required>
                <option value="" disabled>Select Branch</option>
                <option value="100ft">100 Feet</option>
                <option value="hopes">Hopes</option>
                <option value="kuniyamuthur">Kuniyamuthur</option>
              </Sel>
            </FG>
            <FG label="Address">
              <Inp value={form.address} onChange={e => f('address', e.target.value)} placeholder="Optional" />
            </FG>
            <FG label="Gender" required>
              <Sel value={form.gender} onChange={e => f('gender', e.target.value)} required>
                <option value="" disabled>Select Gender</option>
                <option value="Male">Male</option>
                <option value="Female">Female</option>
                <option value="Other">Other</option>
              </Sel>
            </FG>
          </div>
        </div>
        <hr className="ls-divider" />
        <div style={{ display: 'flex', justifyContent: 'center', gap: 12 }}>
          <button type="submit" className="ls-btn ls-btn-primary" disabled={saving}>
            <i className={`fas ${saving ? 'fa-spinner fa-spin' : 'fa-user-plus'}`} />
            {saving ? 'Saving...' : isEdit ? 'Update Employee' : 'Add Employee'}
          </button>
          <button type="button" className="ls-btn ls-btn-ghost" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  )
}

// ══════════════════════════════════════════════════════════════════════════════
// STUDENTS LIST - with role-based permissions
// ══════════════════════════════════════════════════════════════════════════════
export function StudentsList({ adminView = true }) {
  const { user } = useAuth()
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialBranch = searchParams.get('branch') || ''
  const [data, setData] = useState([])
  const [courses, setCourses] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [branchFilter, setBranchFilter] = useState(initialBranch)
  const [batchFilter, setBatchFilter] = useState('')
  const [courseFilter, setCourseFilter] = useState('')
  const [trainerFilter, setTrainerFilter] = useState('')
  const [showForm, setShowForm] = useState(false)
  const [editItem, setEditItem] = useState(null)
  const [publicUserPrefill, setPublicUserPrefill] = useState(null)
  const [deleteId, setDeleteId] = useState(null)
  const [assignModal, setAssignModal] = useState(null)
  const [completingId, setCompletingId] = useState(null)
  const [completeTarget, setCompleteTarget] = useState(null)
  const [completionBatchId, setCompletionBatchId] = useState('')

  // Determine user role
  const isAdmin = user?.user_type === 'admin'
  const isCounselor = user?.designation === 'counselor'

  // Permissions based on role
  const canEdit = isCounselor        // Only counselor can edit
  const canDelete = isCounselor      // Only counselor can delete
  const canAssign = isCounselor      // Only counselor can assign
  const canAdd = isAdmin || isCounselor
  const canComplete = isAdmin || isCounselor

  const clearPublicUserIntent = useCallback(() => {
    const next = new URLSearchParams(searchParams)
    next.delete('public_user')
    next.delete('open_add')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams])

  const load = useCallback(() => {
    if (!user) return
    setLoading(true)

    const studentUrl = isCounselor && user?.branch
      ? `/students/?branch=${encodeURIComponent(user.branch)}`
      : '/students/'

    Promise.all([
      api.get(studentUrl),
      api.get('/courses/'),
    ])
      .then(([sr, cr]) => {
        setData(sr.data.results || sr.data || [])
        setCourses(cr.data.results || cr.data || [])
      })
      .catch(err => {
        console.error('Error loading students or courses:', err)
        toast.error('Failed to load students')
        setData([])
        setCourses([])
      })
      .finally(() => setLoading(false))
  }, [user, isCounselor])

  useEffect(() => {
    if (user) load()
  }, [user, load])

  useEffect(() => {
    setBranchFilter(searchParams.get('branch') || '')
  }, [searchParams])

  useEffect(() => {
    const publicUserId = searchParams.get('public_user')
    if (!publicUserId || !canAdd) return

    const statePublicUser = location.state?.publicUser
    if (statePublicUser && String(statePublicUser.id) === String(publicUserId)) {
      setEditItem(null)
      setPublicUserPrefill(statePublicUser)
      setShowForm(true)
      return
    }

    let alive = true
    api.get(`/admin/public-users/?public_user_id=${publicUserId}`)
      .then(res => {
        if (!alive) return
        setEditItem(null)
        setPublicUserPrefill(res.data?.data || null)
        setShowForm(true)
      })
      .catch(err => toast.error(err.response?.data?.error || 'Failed to load public user'))
    return () => { alive = false }
  }, [searchParams, canAdd, location.state])

  const updateBranchFilter = (branch) => {
    setBranchFilter(branch)
    const next = new URLSearchParams(searchParams)
    if (branch) next.set('branch', branch)
    else next.delete('branch')
    setSearchParams(next, { replace: true })
  }

  const completionOptions = (student) => {
    const options = new Map()
    ;(student?.enrolled_courses || []).forEach(course => {
      if (course.is_active === false) return
      ;(course.batches || []).forEach(batch => options.set(String(batch.id), {
        id: String(batch.id), label: `${course.course_name} - ${batch.batch_code || batch.batch_number || batch.id}`,
      }))
    })
    if (!options.size && student?.assigned_batch) {
      options.set(String(student.assigned_batch), { id: String(student.assigned_batch), label: student.course })
    }
    return [...options.values()]
  }

  const handleCompleteStudent = async () => {
    if (!completeTarget || completingId || !completionBatchId) return
    const student = completeTarget
    setCompletingId(student.id)
    try {
      await api.post(`/students/${student.id}/mark-completed/`, { batch_id: completionBatchId })
      toast.success('Course moved to completed students')
      setCompleteTarget(null)
      load()
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to complete student')
    } finally {
      setCompletingId(null)
    }
  }

  const trainerNamesForStudent = (student) => {
    const names = []
    const addName = name => {
      const value = String(name || '').trim()
      if (value && !names.includes(value)) names.push(value)
    }
    ;(student.enrolled_courses || []).forEach(course => {
      ;(course.batches || []).forEach(batch => {
        ;(batch.trainer_names || []).forEach(addName)
        ;(batch.trainers || []).forEach(trainer => addName(trainer.name))
      })
    })
    ;(student.assigned_batches || []).forEach(batch => {
      ;(batch.trainer_names || []).forEach(addName)
      ;(batch.trainers || []).forEach(trainer => addName(trainer.name))
    })
    addName(student.assigned_staff_name)
    return names
  }

  const batchCodesForStudent = (student) => {
    const codes = []
    const addCode = batch => {
      const value = batch?.batch_code || batch?.display_name || ''
      if (value && !codes.includes(value)) codes.push(value)
    }
    ;(student.enrolled_courses || []).forEach(course => (course.batches || []).forEach(addCode))
    ;(student.assigned_batches || []).forEach(addCode)
    if (!codes.length && student.assigned_batch_code) codes.push(student.assigned_batch_code)
    return codes
  }

  const branches = [...new Set(data.map(s => s.branch).filter(Boolean))].sort()
  const batchOptions = [...new Set(data.flatMap(batchCodesForStudent).filter(Boolean))].sort()
  const courseOptions = [...new Set(data.flatMap(s => s.course_names || [s.course_name || s.course]).filter(Boolean))].sort()
  const trainerOptions = [...new Set(data.flatMap(trainerNamesForStudent).filter(Boolean))].sort()
  const filtered = data.filter(s => {
    const studentCourses = s.course_names || [s.course_name || s.course]
    const courseText = studentCourses.join(' ')
    const ms = `${s.first_name} ${s.last_name} ${s.student_id} ${s.email} ${courseText}`.toLowerCase().includes(search.toLowerCase())
    const mb = !branchFilter || s.branch === branchFilter
    const mba = !batchFilter || batchCodesForStudent(s).includes(batchFilter)
    const mc = !courseFilter || studentCourses.includes(courseFilter)
    const mt = !trainerFilter || trainerNamesForStudent(s).includes(trainerFilter)
    return ms && mb && mba && mc && mt
  })

  const clearAllFilters = () => {
    setSearch('')
    updateBranchFilter('')
    setBatchFilter('')
    setCourseFilter('')
    setTrainerFilter('')
  }

  return (
    <div className={`ls-root ${isCounselor ? 'counselor-students-list' : ''}`}>
      <Styles />
      <style>{`
        .counselor-students-list .ls-card-header{align-items:flex-start;justify-content:flex-start;gap:16px}
        .counselor-students-list .ls-card-header>h5{width:100%;margin:0}
        .counselor-students-list .student-list-filters{width:100%;justify-content:flex-start;align-items:center}
        .counselor-students-list .student-list-filters input{width:220px!important;max-width:100%}
        .counselor-students-list .student-list-filters select{width:150px!important;max-width:100%}
        .counselor-students-list .ls-card{border-radius:8px;box-shadow:none;min-width:0}
        .counselor-students-list div:has(>.ls-table){max-height:none;overflow:visible!important;scrollbar-gutter:auto}
        .counselor-students-list .table-top-scrollbar{display:none!important}
        .counselor-students-list .ls-table{table-layout:fixed;width:100%}
        .counselor-students-list .ls-table th{font-size:10px;letter-spacing:0;white-space:normal;padding:12px 8px}
        .counselor-students-list .ls-table td{font-size:12px;padding:12px 8px;overflow-wrap:anywhere;vertical-align:middle}
        .counselor-students-list .ls-table td>div{min-width:0!important;flex-wrap:wrap}
        .counselor-students-list .ls-table .ls-btn{max-width:100%;white-space:normal;padding:6px 8px;font-size:11px;margin:2px 0}
        .counselor-students-list .ls-table th:first-child{width:35px}
        .counselor-students-list .ls-table th:nth-child(2){width:15%}
        .counselor-students-list .ls-table th:last-child{width:90px}
        .counselor-students-list .ls-table .ls-btn-icon{width:32px;height:32px;padding:0;justify-content:center;flex-shrink:0}
        .counselor-students-list td[data-label="Batch"]{overflow:hidden}
        .counselor-students-list .student-batch-label{display:block;min-width:0;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
        .counselor-students-list .student-batch-label .ls-badge{display:block;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
        @media(max-width:1200px){
          .counselor-students-list .ls-table thead{display:none}
          .counselor-students-list .ls-table,.counselor-students-list .ls-table tbody{display:block}
          .counselor-students-list .ls-table tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));border-bottom:1px solid ${T.border};padding:12px 8px}
          .counselor-students-list .ls-table td{display:block;border:0}
          .counselor-students-list .ls-table td::before{content:attr(data-label);display:block;font-size:10px;color:${T.slate};margin-bottom:5px}
        }
        @media(max-width:650px){.counselor-students-list .ls-table tr{grid-template-columns:repeat(2,minmax(0,1fr))}.counselor-students-list .student-list-filters input{width:100%!important}.counselor-students-list .student-list-filters select{flex:1 1 130px}}
      `}</style>
      <PH title="👨‍🎓 Students" sub="Manage enrolled students" compactActions
        btn={canAdd && <button className="ls-btn ls-btn-primary" onClick={() => { setEditItem(null); setPublicUserPrefill(null); clearPublicUserIntent(); setShowForm(true) }}><i className="fas fa-user-plus" />Add Student</button>} />

      <div className="ls-card">
        <SH title="All Students" count={filtered.length} actions={
          <div className="student-list-filters" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <input className="ls-input" style={{ width: 200 }} placeholder="Search..." value={search} onChange={e => setSearch(e.target.value)} />
            <select className="ls-select" style={{ width: 150 }} value={branchFilter} onChange={e => updateBranchFilter(e.target.value)}>
              <option value="">All Branches</option>
              {branches.map(branch => <option key={branch} value={branch}>{branch}</option>)}
            </select>
            <select className="ls-select" aria-label="Filter by batch" style={{ width: 150 }} value={batchFilter} onChange={e => setBatchFilter(e.target.value)}>
              <option value="">All Batches</option>
              {batchOptions.map(batch => <option key={batch} value={batch}>{batch}</option>)}
            </select>
            <select className="ls-select" aria-label="Filter by course" style={{ width: 160 }} value={courseFilter} onChange={e => setCourseFilter(e.target.value)}>
              <option value="">All Courses</option>
              {courseOptions.map(course => <option key={course} value={course}>{course}</option>)}
            </select>
            <select className="ls-select" style={{ width: 170 }} value={trainerFilter} onChange={e => setTrainerFilter(e.target.value)}>
              <option value="">All Trainers</option>
              {trainerOptions.map(trainer => <option key={trainer} value={trainer}>{trainer}</option>)}
            </select>
            <button className="ls-btn ls-btn-ghost ls-btn-sm" onClick={clearAllFilters}><i className="fas fa-times" /> Clear</button>
            <button className="ls-btn ls-btn-ghost ls-btn-icon" onClick={load}><i className="fas fa-sync-alt" /></button>
          </div>
        } />
        {branchFilter && (
          <div style={{ padding: '12px 22px', borderBottom: `1px solid ${T.border}`, display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <span style={{ color: T.slate, fontSize: 13, fontWeight: 700 }}>Showing branch:</span>
            <Badge text={branchFilter} variant="info" />
            <button type="button" className="ls-btn ls-btn-ghost ls-btn-sm" onClick={() => updateBranchFilter('')}>
              <i className="fas fa-times" /> Clear
            </button>
          </div>
        )}
        {loading ? <Spin /> : filtered.length === 0 ? <Empty msg="No students found." /> : (
          <div style={{ overflowX: 'auto' }}>
            <table className="ls-table">
              <thead>
                <tr>
                  <th>#</th><th>Student</th><th>Mobile</th><th>Course</th><th>Student Mode</th>
                  <th>Branch</th><th>Assigned Staff</th><th>Batch</th>
                  {/* Show action columns only for counselor (not admin) */}
                  {canEdit && <><th>Assign to Staff</th><th>Actions</th></>}
                </tr>
              </thead>
              <tbody>
                {filtered.map((s, i) => (
<tr key={s.id}>
                    <td data-label="Index" style={{ color: T.slate, fontSize: 12 }}>{i + 1}</td>
                    <td data-label="Student">
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <Avatar name={s.first_name} />
                        <div>
                          <div style={{ fontWeight: 600 }}>{s.first_name} {s.last_name}</div>
                          <div style={{ fontSize: 11, color: T.slate }}>{s.student_id}</div>
                        </div>
                      </div>
                    </td>
                    <td data-label="Mobile" style={{ fontSize: 13 }}>{s.mobile_no}</td>
                    <td data-label="Course" style={{ fontSize: 13 }}>{(s.course_names || [s.course]).filter(Boolean).join(', ')}</td>
                    <td data-label="Student Mode"><Badge text={s.student_mode === 'online' ? 'Online' : 'Classroom'} variant={s.student_mode === 'online' ? 'info' : 'teal'} /></td>
                    <td data-label="Branch" style={{ fontSize: 13 }}>{s.branch}</td>
                    <td data-label="Assigned Trainer">
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, minWidth: 115 }}>
                        {trainerNamesForStudent(s).length
                          ? trainerNamesForStudent(s).map(name => <Badge key={name} text={name} variant="teal" />)
                          : <Badge text="Not Assigned" variant="warning" />}
                      </div>
                    </td>
                    <td data-label="Batch">
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, minWidth: 115 }}>
                        {batchCodesForStudent(s).length
                          ? batchCodesForStudent(s).map(code => <span key={code} className="student-batch-label" title={code}><Badge text={code} variant="info" /></span>)
                          : <Badge text="—" />}
                      </div>
                    </td>

                    {canEdit && (
                      <>
                        <td data-label="Assign to Staff">
                          <div style={{ display: 'flex', gap: 5, flexDirection: 'column', alignItems: 'flex-start' }}>
                            {canAssign && (
                              <button className="ls-btn ls-btn-teal ls-btn-sm" onClick={() => setAssignModal(s)}>
                                <i className="fas fa-user-plus" /> Assign
                              </button>
                            )}

                            {canComplete && (
                              <button className="ls-btn ls-btn-teal ls-btn-sm" disabled={Boolean(completingId)} onClick={() => {
                                setCompleteTarget(s)
                                setCompletionBatchId(completionOptions(s)[0]?.id || '')
                              }}>
                                <CheckCircle2 size={14} /> Complete
                              </button>
                            )}
                          </div>
                        </td>
                        <td data-label="Actions">
                          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                            <button className="ls-btn ls-btn-ghost ls-btn-icon" title="Edit student" aria-label="Edit student"
                              onClick={() => { setEditItem(s); setPublicUserPrefill(null); setShowForm(true) }}>
                              <i className="fas fa-edit" aria-hidden="true" />
                            </button>
                            <button className="ls-btn ls-btn-danger ls-btn-icon" title="Delete student" aria-label="Delete student" onClick={() => setDeleteId(s.id)}>
                              <i className="fas fa-trash-alt" aria-hidden="true" />
                            </button>
                          </div>
                        </td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {completeTarget && <Modal open title="Complete Student" onClose={() => { if (!completingId) setCompleteTarget(null) }}>
        <p>Complete {completeTarget.first_name} {completeTarget.last_name || ''} for the selected course?</p>
        <FG label="Course / Batch" required>
          <Sel aria-label="Completion course and batch" value={completionBatchId} onChange={event => setCompletionBatchId(event.target.value)} disabled={Boolean(completingId)}>
            <option value="">Select course / batch</option>
            {completionOptions(completeTarget).map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
          </Sel>
        </FG>
        {!completionOptions(completeTarget).length && <p>Assign a course batch before completing this student.</p>}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 16 }}>
          <button className="ls-btn ls-btn-ghost" disabled={Boolean(completingId)} onClick={() => setCompleteTarget(null)}>Cancel</button>
          <button className="ls-btn ls-btn-teal" disabled={!completionBatchId || Boolean(completingId)} onClick={handleCompleteStudent}>
            <CheckCircle2 size={16} /> {completingId ? 'Completing...' : 'Complete'}
          </button>
        </div>
      </Modal>}
      {/* Forms - only show for counselor */}
      {canAdd && showForm && <StudentForm item={editItem} publicUser={publicUserPrefill} courses={courses} counselorBranch={isCounselor ? user?.branch : null} onClose={() => { setShowForm(false); setPublicUserPrefill(null); clearPublicUserIntent() }} onSaved={() => { setShowForm(false); setPublicUserPrefill(null); clearPublicUserIntent(); load() }} />}
      {canAssign && assignModal && (<AssignModalV2
        student={assignModal}
        counselorBranch={user?.branch}
        onClose={() => setAssignModal(null)}
        onSaved={() => { setAssignModal(null); load() }}
      />
      )}
      {/* // Replace your current Delete ConfirmModal with this: */}


      {canDelete && <ConfirmModal
        open={!!deleteId}
        onClose={() => setDeleteId(null)}
        onConfirm={() => {
          const idToDelete = deleteId;
          setDeleteId(null);

          // Optimistically remove from UI immediately
          setData(prevData => prevData.filter(s => s.id !== idToDelete));
          toast.success('Student removed successfully');

          // Fire and forget - don't wait for response
          api.delete(`/students/${idToDelete}/`)
            .catch(err => {
              console.error('Delete error (ignored):', err);
              // Even on error, we already removed from UI
              // But reload to ensure consistency
              load();
            });

          // Reload in background to ensure data consistency
          setTimeout(() => load(), 1000);
        }}
        title="Remove Student"
        message="Remove this student? This cannot be undone."
        danger
      />}
    </div>
  )
}

function InstallmentAmountInput({ amount, number, onSave }) {
  const [draft, setDraft] = useState(String(amount / 100))
  useEffect(() => { setDraft(String(amount / 100)) }, [amount])
  const save = () => {
    if (draft === String(amount / 100)) return
    try { onSave(draft) } catch (error) { toast.error(error.message); setDraft(String(amount / 100)) }
  }
  return <Inp type="number" min="0" step="1" value={draft} aria-label={`Installment ${number} amount`}
    onChange={event => setDraft(event.target.value)} onBlur={save}
    onKeyDown={event => {
      if (event.key === 'Enter') { event.preventDefault(); save(); event.currentTarget.blur() }
      if (event.key === 'Escape') { event.preventDefault(); setDraft(String(amount / 100)) }
    }} />
}

function StudentForm({ item, publicUser, courses, counselorBranch, onClose, onSaved }) {
  const isEdit = !!item
  const initializedEditCourses = useRef(false)
  const publicNameParts = !item && publicUser?.name ? String(publicUser.name).trim().split(/\s+/) : []
  const [form, setForm] = useState({
    student_id: item?.student_id || '',
    first_name: item?.first_name || publicNameParts[0] || '',
    last_name: item?.last_name || publicNameParts.slice(1).join(' ') || '',
    email: item?.email || publicUser?.email || '',
    mobile_no: item?.mobile_no || publicUser?.mobile || '',
    date_of_birth: item?.date_of_birth || '',
    city: item?.city || '',
    state: item?.state || '',
    qualification: item?.qualification || publicUser?.qualification || '',
    course: item?.course || '',
    gender: item?.gender || 'Male',
    branch: counselorBranch || item?.branch || '',
    student_mode: item?.student_mode || 'classroom',
  })
  const [courseIds, setCourseIds] = useState(() => {
    const names = item?.course_names || (item?.course ? String(item.course).split(',').map(x => x.trim()) : [])
    const resolved = (courses || []).filter(c => names.includes(c.course_name)).map(c => String(c.id))
    if (resolved.length) return resolved
    const ids = item?.course_ids || []
    if (ids.length) return ids.map(String)
    return resolved.length ? resolved : ['']
  })
  const [feeAdjustments, setFeeAdjustments] = useState(() => {
    const values = {}
    ;(item?.enrolled_courses || []).forEach(course => {
      values[String(course.course_id)] = {
        course_fee: course.course_fee ?? course.fee ?? '',
        eligible_discount: course.eligible_discount ?? 0,
      }
    })
    return values
  })
  const [paymentPlans, setPaymentPlans] = useState({})
  const [photo, setPhoto] = useState(null)
  const [saving, setSaving] = useState(false)
  const f = (k, v) => setForm(p => ({ ...p, [k]: v }))

  useEffect(() => {
    if (!item || !courses?.length || initializedEditCourses.current) return
    initializedEditCourses.current = true
    const names = item?.course ? String(item.course).split(',').map(x => x.trim()).filter(Boolean) : (item?.course_names || [])
    const resolved = courses.filter(c => names.includes(c.course_name)).map(c => String(c.id))
    if (resolved.length) {
      setCourseIds([...new Set(resolved)])
    } else if (item?.course_ids?.length) {
      setCourseIds([...new Set(item.course_ids.map(String))])
    } else {
      setCourseIds([''])
    }
  }, [courses, item])

  const ensureCourseFeeAdjustment = (value) => {
    const course = courses.find(c => String(c.id) === String(value))
    if (!course) return
    setFeeAdjustments(prev => prev[value] ? prev : ({
      ...prev,
      [value]: { course_fee: course.fee || 0, eligible_discount: 0 },
    }))
  }

  const updateCourseSelection = (index, id) => {
    const value = String(id || '')
    if (value && courseIds.some((courseId, i) => i !== index && String(courseId) === value)) {
      toast.error('This course is already selected')
      return
    }
    setCourseIds(prev => {
      const next = [...prev]
      next[index] = value
      return next
    })
    if (value) ensureCourseFeeAdjustment(value)
  }

  const addCourseRow = () => {
    setCourseIds(prev => [...prev, ''])
  }

  const removeCourseRow = (index) => {
    setCourseIds(prev => {
      const next = prev.filter((_, i) => i !== index)
      return next.length ? next : ['']
    })
  }

  useEffect(() => {
    const selectedIds = courseIds.filter(Boolean)
    if (!courses?.length || !selectedIds.length) return
    setFeeAdjustments(prev => {
      let changed = false
      const next = { ...prev }
      selectedIds.forEach(id => {
        if (!next[id]) {
          const course = courses.find(c => String(c.id) === String(id))
          next[id] = { course_fee: course?.fee || 0, eligible_discount: 0 }
          changed = true
        }
      })
      return changed ? next : prev
    })
  }, [courses, courseIds])

  const feeValue = (value) => {
    const amount = Number(value || 0)
    return Number.isFinite(amount) ? amount : 0
  }

  const actualCourseFee = (courseId, courseFee) => {
    const adjustment = feeAdjustments[String(courseId)] || {}
    const baseFee = feeValue(adjustment.course_fee || courseFee)
    const discount = feeValue(adjustment.eligible_discount)
    return Math.max(baseFee - discount, 0)
  }
  const today = new Date().toLocaleDateString('en-CA')
  const installmentsAllowed = id => {
    const course = courses.find(course => String(course.id) === String(id))
    return feeValue(feeAdjustments[String(id)]?.course_fee || course?.fee) > 18900
  }
  const planFor = id => {
    const plan = paymentPlans[String(id)] || { registration_amount: '', payment_plan: 'installments', installment_1_due_date: '', installment_2_due_date: '', installment_3_due_date: '', full_amount: '' }
    return installmentsAllowed(id) ? plan : { ...plan, payment_plan: 'full', installment_2_due_date: '' }
  }
  const updatePlan = (id, key, value) => setPaymentPlans(prev => ({ ...prev, [String(id)]: { ...planFor(id), [key]: value } }))

  const selectedCourseIds = courseIds.filter(Boolean)
  const selectedCourses = selectedCourseIds
    .map(id => courses.find(c => String(c.id) === String(id)))
    .filter(Boolean)

  const updateCourseDiscount = (course, value) => {
    const id = String(course.id)
    const baseFee = feeValue(feeAdjustments[id]?.course_fee || course.fee)
    const cleaned = String(value || '').replace(/[^\d.]/g, '')
    const parts = cleaned.split('.')
    const amountText = parts.length > 1 ? `${parts[0]}.${parts.slice(1).join('')}` : cleaned
    setFeeAdjustments(prev => ({
      ...prev,
      [id]: {
        course_fee: baseFee,
        eligible_discount: amountText,
      },
    }))
  }

  const handleBranchChange = async (branch) => {
    f('branch', branch)
    if (!isEdit && branch) {
      try { const r = await api.get(`/generate/student-id/?branch=${branch}`); f('student_id', r.data.student_id) } catch { }
    }
  }

  useEffect(() => {
    if (!isEdit && form.branch) {
      api.get(`/generate/student-id/?branch=${form.branch}`).then(r => f('student_id', r.data.student_id)).catch(() => { })
    }
  }, [])

  const save = async e => {
    e.preventDefault(); setSaving(true)
    try {
      const validCourseIds = courseIds.filter(Boolean)
      if (validCourseIds.length === 0) {
        toast.error('Select at least one course')
        return
      }
      const fd = new FormData()
      // A counselor can keep this form open while another counselor adds a
      // student. Refresh the generated ID at submit time to avoid sending a
      // stale, now-occupied ID.
      let latestStudentId = form.student_id
      if (!isEdit && form.branch) {
        try {
          const idResponse = await api.get(`/generate/student-id/?branch=${form.branch}`)
          latestStudentId = idResponse.data.student_id || latestStudentId
          if (latestStudentId !== form.student_id) f('student_id', latestStudentId)
        } catch {
          // The server remains the final validator when the ID helper is unavailable.
        }
      }
      const selectedNames = validCourseIds
        .map(id => courses.find(c => String(c.id) === String(id)))
        .filter(Boolean)
        .map(c => c.course_name)
      Object.entries({ ...form, student_id: latestStudentId, course: selectedNames.join(', ') }).forEach(([k, v]) => { if (v !== '' && v !== undefined) fd.append(k, v) })
      validCourseIds.forEach(id => fd.append('course_ids', id))
      const feePayload = {}
      validCourseIds.forEach(id => {
        const course = courses.find(c => String(c.id) === String(id))
        if (!course) return
        const baseFee = feeValue(feeAdjustments[id]?.course_fee || course.fee)
        const rawDiscount = feeValue(feeAdjustments[id]?.eligible_discount)
        const discount = Math.min(Math.max(rawDiscount, 0), baseFee)
        feePayload[id] = {
          course_fee: baseFee,
          eligible_discount: discount,
          actual_fee: Math.max(baseFee - discount, 0),
        }
        if (!isEdit) {
          const plan = planFor(id)
          const remainingCents = Math.round((baseFee - discount - feeValue(plan.registration_amount)) * 100)
          if (remainingCents < 0) throw new Error('Registration cannot exceed actual course fee')
          if (plan.payment_plan === 'full' && Math.round(feeValue(plan.full_amount) * 100) !== remainingCents) throw new Error('Full payment amount must equal the remaining fee')
          if (remainingCents > 0 && (!plan.installment_1_due_date || plan.installment_1_due_date < today)) throw new Error('Choose a current or future first payment due date')
          if (plan.payment_plan === 'installments' && remainingCents > 0 && (!plan.installment_2_due_date || plan.installment_2_due_date < plan.installment_1_due_date)) throw new Error('Choose a second due date on or after the first')
          Object.assign(feePayload[id], { ...plan, registration_amount: feeValue(plan.registration_amount), installment_1_amount: plan.payment_plan === 'full' ? remainingCents / 100 : Math.floor(remainingCents / 2) / 100 })
          if (plan.payment_plan === 'installments') {
            if (remainingCents % 100 !== 0) throw new Error('Use whole rupee fee and discount amounts for an installment plan')
            if (remainingCents > 0 && (!plan.installment_3_due_date || plan.installment_3_due_date < plan.installment_2_due_date)) throw new Error('Choose a third due date on or after the second')
            savedInstallments(plan, remainingCents).forEach((amount, index) => { feePayload[id][`installment_${index + 1}_amount`] = amount / 100 })
          }
        }
      })
      fd.append('course_fee_overrides', JSON.stringify(feePayload))
      if (!isEdit && publicUser?.id) fd.append('public_user_id', String(publicUser.id))
      if (photo) fd.append('photo', photo)
      if (isEdit) { await api.patch(`/students/${item.id}/`, fd); toast.success('Student updated!') }
      else {
        const r = await api.post('/students/create/', fd)
        toast.success(r.data.message || 'Student added!')
        if (r.data.email_status !== 'queued') {
          toast.error(r.data.email_error || 'Student created, but welcome email was not sent. Check email configuration.')
        }
      }
      onSaved()
    } catch (err) {
      const d = err.response?.data || {}
      const firstValidationError = Object.values(d).flat().find(value => typeof value === 'string')
      toast.error(d.error || d.detail || firstValidationError || err.message || 'Save failed')
    } finally { setSaving(false) }
  }

  return (
    <Modal open onClose={onClose} title={isEdit ? 'Edit Student' : 'Add Student'}>
      <form onSubmit={save}>
        <div className="ls-row-grid-2">
          <div>
            <FG label="Student ID" required hint="Auto-generated based on branch">
              <Inp value={form.student_id} readOnly />
            </FG>
            <FG label="First Name" required><Inp value={form.first_name} onChange={e => f('first_name', e.target.value)} placeholder="First name" required /></FG>
            <FG label="Last Name"><Inp value={form.last_name} onChange={e => f('last_name', e.target.value)} placeholder="Last name" /></FG>
            <FG label="Email" required><Inp type="email" value={form.email} onChange={e => f('email', e.target.value)} placeholder="email@example.com" required /></FG>
            <FG label="Mobile No" required><Inp type="tel" maxLength={10} value={form.mobile_no} onChange={e => f('mobile_no', e.target.value)} placeholder="10-digit number" required /></FG>
            <FG label="Date of Birth" required><Inp type="date" value={form.date_of_birth} onChange={e => f('date_of_birth', e.target.value)} required /></FG>
            <FG label="Photo" hint="Optional"><Inp type="file" accept="image/*" onChange={e => setPhoto(e.target.files[0])} /></FG>
            {!isEdit && <div className="ls-alert-info"><i className="fas fa-info-circle" style={{ marginRight: 8 }} />Login: <strong>Username</strong> = Email · <strong>Password</strong> = Mobile</div>}
            <FG label="Qualification" required><Inp value={form.qualification} onChange={e => f('qualification', e.target.value)} placeholder="e.g. B.Sc Computer Science" required /></FG>
            <FG label="Course" required>
              <div style={{ display: 'grid', gap: 8 }}>
                {courseIds.map((courseId, index) => (
                  <div key={index} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <Sel
                      integrated
                      value={courseId}
                      onChange={e => updateCourseSelection(index, e.target.value)}
                      required={index === 0}
                      style={{ flex: 1 }}
                    >
                      <option value="" disabled>Select Course</option>
                      {courses.map(c => {
                        const disabled = courseIds.some((id, i) => i !== index && String(id) === String(c.id))
                        return (
                          <option key={c.id} value={c.id} disabled={disabled}>
                            {c.course_name}
                          </option>
                        )
                      })}
                    </Sel>
                    {courseIds.length > 1 && (
                      <button
                        type="button"
                        className="ls-btn ls-btn-danger"
                        onClick={() => removeCourseRow(index)}
                        title="Remove course"
                        style={{ minWidth: 42, padding: '10px 12px' }}
                      >
                        <i className="fas fa-times" />
                      </button>
                    )}
                  </div>
                ))}
                <button
                  type="button"
                  className="ls-btn ls-btn-ghost"
                  onClick={addCourseRow}
                  disabled={courseIds.filter(Boolean).length >= courses.length}
                  style={{ width: 'fit-content', padding: '8px 12px' }}
                >
                  <i className="fas fa-plus" /> Add Course
                </button>
              </div>
              {courses.length === 0 && (
                <span className="ls-hint" style={{ color: T.rose, marginTop: 4, display: 'block' }}>No courses found. Please add courses in Admin Courses.</span>
              )}
            </FG>
            {selectedCourses.length > 0 && <section style={{ marginBottom: 18 }}>
              <h3 style={{ margin: '0 0 12px', color: T.navy }}>Course Fee</h3>
                <div style={{ display: 'grid', gap: 10 }}>
                  {selectedCourses.map(c => {
                    const baseFee = feeValue(feeAdjustments[String(c.id)]?.course_fee || c.fee)
                    const discount = feeValue(feeAdjustments[String(c.id)]?.eligible_discount)
                    const actualFee = actualCourseFee(c.id, c.fee)
                    return (
                      <div key={c.id} style={{ padding: 12, borderRadius: 8, border: `1px solid ${T.border}`, background: 'rgba(244,169,64,.08)' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, marginBottom: 10, flexWrap: 'wrap' }}>
                          <strong style={{ color: T.navy }}>{c.course_name}</strong>
                          <span style={{ color: T.sage, fontSize: 12, fontWeight: 900 }}>Course Fee: ₹{baseFee.toLocaleString('en-IN')}</span>
                        </div>
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginBottom: 8 }}>
                          <div style={{ padding: 10, borderRadius: 8, background: 'rgba(76,175,129,.12)', border: '1px solid rgba(76,175,129,.22)' }}>
                            <div style={{ fontSize: 10, color: T.slate, fontWeight: 800, textTransform: 'uppercase' }}>Course Fee</div>
                            <div style={{ fontSize: 14, fontWeight: 900, color: T.sage }}>₹{baseFee.toLocaleString('en-IN')}</div>
                          </div>
                          <div style={{ padding: 10, borderRadius: 8, background: 'rgba(15,27,45,.06)', border: `1px solid ${T.border}` }}>
                            <div style={{ fontSize: 10, color: T.slate, fontWeight: 800, textTransform: 'uppercase' }}>Actual Course Fee</div>
                            <div style={{ fontSize: 14, fontWeight: 900, color: T.navy }}>₹{actualFee.toLocaleString('en-IN')}</div>
                          </div>
                        </div>
                        <label style={{ display: 'grid', gap: 5 }}>
                          <span style={{ fontSize: 11, color: T.slate, fontWeight: 800 }}>Eligible Discount</span>
                          <Inp
                            type="text"
                            inputMode="decimal"
                            value={feeAdjustments[String(c.id)]?.eligible_discount ?? ''}
                            onChange={e => updateCourseDiscount(c, e.target.value)}
                            placeholder="Enter discount amount"
                          />
                        </label>
                        {isEdit && (() => {
                          const saved = item.enrolled_courses?.find(course => String(course.course_id) === String(c.id))
                          if (!saved) return null
                          const balance = Math.max(0, Number(saved.actual_fee ?? actualFee) - Number(saved.registration_amount || 0))
                          return <div style={{ display: 'grid', gap: 10, marginTop: 12 }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}><span>Registration amount</span><strong>₹{Number(saved.registration_amount || 0).toLocaleString('en-IN')}</strong></div>
                            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}><span>Balance</span><strong>₹{balance.toLocaleString('en-IN')}</strong></div>
                            <strong>{saved.payment_plan === 'full' ? 'Full payment' : saved.payment_plan === 'installments' ? 'Installments' : 'Existing payment plan'}</strong>
                            {(saved.payment_plan === 'full' ? [1] : saved.installment_3_amount != null ? [1, 2, 3] : [1, 2]).map(number => <div key={number} style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 12 }}><span>{saved.payment_plan === 'full' ? 'Full payment' : `Installment ${number}`}</span><strong>{saved[`installment_${number}_amount`] == null ? '-' : `₹${Number(saved[`installment_${number}_amount`]).toLocaleString('en-IN')}`}</strong><span>{saved[`installment_${number}_due_date`] || 'No due date'}</span></div>)}
                          </div>
                        })()}
                        {!isEdit && (() => {
                          const plan = planFor(c.id)
                          const remainingCents = Math.max(0, Math.round((actualFee - feeValue(plan.registration_amount)) * 100))
                          const amounts = savedInstallments(plan, remainingCents)
                          const saveAmount = (index, value) => {
                            const edited = editInstallment(amounts, index, value)
                            setPaymentPlans(previous => ({ ...previous, [String(c.id)]: { ...planFor(c.id), installment_amounts: edited, installment_balance_cents: remainingCents } }))
                          }
                          return <div style={{ display: 'grid', gap: 10, marginTop: 12 }}>
                            <div className="ls-row-grid-2">
                              <label style={{ display: 'grid', gap: 5 }}>Registration amount<Inp type="number" min="0" max={actualFee} step="1" value={plan.registration_amount} onChange={e => updatePlan(c.id, 'registration_amount', e.target.value === '' ? '' : String(Math.max(0, Math.trunc(Number(e.target.value) || 0))))} /></label>
                              <div style={{ alignSelf: 'end', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, minHeight: 42, padding: '0 12px', border: `1px solid ${T.border}`, borderRadius: 8, background: 'white' }}>
                                <span style={{ color: T.slate, fontSize: 13, fontWeight: 700 }}>Balance</span>
                                <strong style={{ color: T.navy, fontSize: 16, fontVariantNumeric: 'tabular-nums' }}>₹{(remainingCents / 100).toLocaleString('en-IN', { maximumFractionDigits: 0 })}</strong>
                              </div>
                            </div>
                            <div>
                              <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 6 }}>Payment schedule</div>
                              <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap' }}>
                                {(installmentsAllowed(c.id) ? [['full', 'Full payment'], ['installments', 'Installments']] : [['full', 'Full payment']]).map(([value, label]) => <label key={value} style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="radio" name={`payment-plan-${c.id}`} checked={plan.payment_plan === value} onChange={() => updatePlan(c.id, 'payment_plan', value)} />{label}</label>)}
                              </div>
                            </div>
                            {plan.payment_plan === 'full' ? <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.2fr) minmax(0, 1fr)', gap: 12, alignItems: 'end' }}>
                              <label style={{ display: 'grid', gap: 6, minWidth: 0, fontWeight: 700 }}>Full payment amount<Inp type="number" min="0" step="0.01" value={plan.full_amount} onChange={e => updatePlan(c.id, 'full_amount', e.target.value)} placeholder={(remainingCents / 100).toFixed(2)} required /></label>
                              <label style={{ display: 'grid', gap: 6, minWidth: 0, fontWeight: 700 }}>Due date<Inp type="date" min={today} value={plan.installment_1_due_date} onChange={e => updatePlan(c.id, 'installment_1_due_date', e.target.value)} required={remainingCents > 0} /></label>
                            </div> : <div style={{ display: 'grid', gap: 8 }}>
                              {[1, 2, 3].map(number => ({ number, amount: amounts[number - 1], due: plan[`installment_${number}_due_date`], min: number === 1 ? today : plan[`installment_${number - 1}_due_date`] || today, key: `installment_${number}_due_date` })).map(row => <div key={row.number} style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(170px, .9fr)', gap: 14, alignItems: 'center', padding: '12px 14px', border: `1px solid ${T.border}`, borderLeft: `4px solid ${row.number === 1 ? T.sage : T.navy}`, borderRadius: 8, background: 'white' }}>
                                <div style={{ minWidth: 0 }}><div style={{ fontSize: 11, color: T.slate, fontWeight: 800, textTransform: 'uppercase', marginBottom: 6 }}>Installment {row.number}</div><InstallmentAmountInput amount={row.amount} number={row.number} onSave={value => saveAmount(row.number - 1, value)} /></div>
                                <label style={{ display: 'grid', gap: 5, minWidth: 0, fontSize: 12, fontWeight: 700, color: T.slate }}>Due date<Inp type="date" min={row.min} value={row.due} onChange={e => updatePlan(c.id, row.key, e.target.value)} required={remainingCents > 0} /></label>
                              </div>)}
                              <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '10px 14px', borderRadius: 8, background: 'rgba(244,169,64,.1)', color: T.slate }}><i className="fas fa-hourglass-half" style={{ color: T.amber }} /><span><strong style={{ color: T.navy }}>Installment 4</strong> · Available only if balance remains after installment 3.</span></div>
                            </div>}
                          </div>
                        })()}
                      </div>
                    )
                  })}
                </div>
              </section>}
            <FG label="Branch" required>
              <Sel value={form.branch} onChange={e => handleBranchChange(e.target.value)} required>
                <option value="" disabled>Select Branch</option>
                <option value="100ft">100 Feet</option>
                <option value="hopes">Hopes</option>
                <option value="kuniyamuthur">Kuniyamuthur</option>
              </Sel>
              {counselorBranch && (
                <span className="ls-hint">
                  <i className="fas fa-info-circle" style={{ marginRight: 4 }} />
                  Default branch is {counselorBranch}. You can change it if needed.
                </span>
              )}
            </FG>
            <FG label="Gender" required>
              <Sel value={form.gender} onChange={e => f('gender', e.target.value)} required>
                <option value="" disabled>Select Gender</option>
                <option value="Male">Male</option>
                <option value="Female">Female</option>
                <option value="Others">Others</option>
              </Sel>
            </FG>
            <FG label="Student Mode" required>
              <div style={{ display: 'flex', gap: 18, minHeight: 42, alignItems: 'center' }}>
                {[
                  { value: 'online', label: 'Online' },
                  { value: 'classroom', label: 'Classroom' },
                ].map(mode => (
                  <label key={mode.value} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, cursor: 'pointer', fontWeight: 700 }}>
                    <input
                      type="radio"
                      name="student_mode"
                      value={mode.value}
                      checked={form.student_mode === mode.value}
                      onChange={e => f('student_mode', e.target.value)}
                    />
                    {mode.label}
                  </label>
                ))}
              </div>
            </FG>
            <FG label="City" required><Inp value={form.city} onChange={e => f('city', e.target.value)} placeholder="City" required /></FG>
            <FG label="State" required><Inp value={form.state} onChange={e => f('state', e.target.value)} placeholder="State" required /></FG>
          </div>
        </div>
        <hr className="ls-divider" />
        <div style={{ display: 'flex', justifyContent: 'center', gap: 12 }}>
          <button type="submit" className="ls-btn ls-btn-primary" disabled={saving}>
            <i className={`fas ${saving ? 'fa-spinner fa-spin' : 'fa-user-plus'}`} />
            {saving ? 'Saving...' : isEdit ? 'Update Student' : 'Add Student'}
          </button>
          <button type="button" className="ls-btn ls-btn-ghost" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  )
}


function AssignModalV2({ student, counselorBranch, onClose, onSaved }) {
  const [emps, setEmps] = useState([])
  const [courses, setCourses] = useState([])
  const [courseTypes, setCourseTypes] = useState([])
  const [assignments, setAssignments] = useState({})
  const [saving, setSaving] = useState(false)
  const enrolledCourses = student.enrolled_courses || []

  const timings = [
    'Morning (10:00 AM - 11:00 AM)',
    'Morning (11:00 AM - 12:00 PM)',
    'Afternoon (12:00 PM - 1:00 PM)',
    'Afternoon (1:00 PM - 2:00 PM)',
    'Evening (3:00 PM - 4:00 PM)',
    'Evening (4:00 PM - 5:00 PM)',
    'Evening (5:00 PM - 6:00 PM)',
    'Evening (6:00 PM - 7:00 PM)',
    'Saturday (10:00 AM - 2:00 PM)',
    'Saturday (3:00 PM - 5:00 PM)',
    'Sunday (10:00 AM - 2:00 PM)',
  ]

  const initialSection = (course) => ({
    staffIds: [],
    staffBatches: {},
    batchByStaff: {},
    staffTimings: {},
    selectedParallelBatchId: '',
    parallelMode: 'existing',
    loadingBatches: false,
    loadingBatchNumber: false,
    error: '',
    createForm: {
      batch_number: '',
      course_type: course.course_type || '',
      course_name: String(course.course_id || ''),
      start_date: '',
      end_date: '',
    },
  })

  const sectionFromExistingBatches = (course) => {
    const section = initialSection(course)
    const existingBatches = Array.isArray(course?.batches) ? course.batches : []
    const selectedBatch = existingBatches[0]
    if (!selectedBatch) return section

    const trainerRows = Array.isArray(selectedBatch.trainers) ? selectedBatch.trainers : []
    const trainerIds = trainerRows.length
      ? trainerRows.map(trainer => String(trainer.id)).filter(Boolean)
      : (selectedBatch.trainer_ids || []).map(String).filter(Boolean)
    const fallbackTrainerId = selectedBatch.faculty || selectedBatch.faculty_id
    const staffIds = trainerIds.length
      ? [...new Set(trainerIds)]
      : (fallbackTrainerId ? [String(fallbackTrainerId)] : [])
    if (!staffIds.length) return section

    const trainerTimingById = Object.fromEntries(
      trainerRows
        .filter(trainer => trainer?.id != null)
        .map(trainer => [String(trainer.id), trainer.batch_timing || selectedBatch.batch_timing || ''])
    )
    const batchByStaff = Object.fromEntries(staffIds.map(id => [id, String(selectedBatch.id)]))
    const staffBatches = Object.fromEntries(staffIds.map(id => [id, [selectedBatch]]))

    return {
      ...section,
      staffIds,
      staffBatches,
      batchByStaff,
      staffTimings: trainerTimingById,
      selectedParallelBatchId: staffIds.length > 1 ? String(selectedBatch.id) : '',
      parallelMode: 'existing',
    }
  }

  const setCourseSection = (courseId, updater) => {
    setAssignments(prev => {
      const current = prev[courseId] || initialSection(enrolledCourses.find(c => String(c.course_id) === String(courseId)) || {})
      return {
        ...prev,
        [courseId]: typeof updater === 'function' ? updater(current) : { ...current, ...updater },
      }
    })
  }

  const courseDetails = (course) => {
    return courses.find(item => String(item.id) === String(course.course_id)) || course
  }

  const batchCourseId = (batch) => String(batch?.course_name || batch?.course_name_id || batch?.course || '')

  const sameIdSet = (a, b) => {
    const left = [...new Set((a || []).map(String))].sort()
    const right = [...new Set((b || []).map(String))].sort()
    return left.length === right.length && left.every((id, index) => id === right[index])
  }

  const matchingParallelBatches = (courseId, section) => {
    if (!section || section.staffIds.length < 2) return []
    const unique = new Map()
    Object.values(section.staffBatches || {}).flat().forEach(batch => {
      if (batch?.id) unique.set(String(batch.id), batch)
    })
    return Array.from(unique.values()).filter(batch => {
      const trainerIds = batch.trainer_ids || batch.trainers?.map(trainer => trainer.id) || []
      return (
        batchCourseId(batch) === String(courseId) &&
        trainerIds.length > 1 &&
        sameIdSet(trainerIds, section.staffIds)
      )
    })
  }

  const updateCreateForm = (course, patch) => {
    const courseId = String(course.course_id)
    const detail = courseDetails(course)
    setCourseSection(courseId, section => {
      const nextForm = {
        ...section.createForm,
        course_name: courseId,
        course_type: detail.course_type || section.createForm.course_type || '',
        ...patch,
      }
      let error = section.error
      if (Object.prototype.hasOwnProperty.call(patch, 'start_date')) {
        const calculated = calculateBatchEndDate(detail.duration, nextForm.start_date)
        nextForm.end_date = calculated.endDate
        error = calculated.error
      }
      return { ...section, createForm: nextForm, error }
    })
  }

  const loadStaffBatches = async (courseId, staffIds) => {
    if (!staffIds.length) {
      setCourseSection(courseId, { staffBatches: {}, batchByStaff: {}, loadingBatches: false })
      return
    }
    setCourseSection(courseId, { loadingBatches: true })
    const entries = await Promise.all(staffIds.map(id =>
      api.get(`/trainer-batches/${id}/`)
        .then(r => [String(id), r.data.results || r.data || []])
        .catch(() => api.get(`/batches/?faculty=${id}`).then(r => [String(id), r.data.results || r.data || []]).catch(() => [String(id), []]))
    ))
    const staffBatches = {}
    entries.forEach(([id, list]) => { staffBatches[id] = list })
    setCourseSection(courseId, section => {
      const batchByStaff = {}
      staffIds.forEach(id => {
        if (section.batchByStaff[id]) batchByStaff[id] = section.batchByStaff[id]
      })
      return { ...section, staffBatches, batchByStaff, loadingBatches: false }
    })
  }

  const ensureBatchNumber = async (courseId) => {
    const section = assignments[courseId]
    if (section?.createForm?.batch_number || !counselorBranch) return section?.createForm?.batch_number || ''
    setCourseSection(courseId, { loadingBatchNumber: true })
    try {
      const res = await api.get(`/generate/batch-number/?branch=${counselorBranch}`)
      const batchNumber = res.data.batch_number || ''
      setCourseSection(courseId, section => ({
        ...section,
        loadingBatchNumber: false,
        createForm: { ...section.createForm, batch_number: batchNumber },
      }))
      return batchNumber
    } catch {
      setCourseSection(courseId, { loadingBatchNumber: false })
      return ''
    }
  }

  const toggleStaff = async (course, staffId) => {
    const courseId = String(course.course_id)
    const id = String(staffId)
    const section = assignments[courseId] || initialSection(course)
    const staffIds = section.staffIds.includes(id)
      ? section.staffIds.filter(item => item !== id)
      : [...section.staffIds, id]
    const staffTimings = { ...section.staffTimings }
    const batchByStaff = { ...section.batchByStaff }
    if (section.staffIds.includes(id)) {
      delete staffTimings[id]
      delete batchByStaff[id]
    }
    setCourseSection(courseId, {
      staffIds,
      staffTimings,
      batchByStaff,
      selectedParallelBatchId: '',
      parallelMode: staffIds.length > 1 ? section.parallelMode || 'existing' : 'existing',
      error: '',
    })
    if (staffIds.length > 1) await ensureBatchNumber(courseId)
    await loadStaffBatches(courseId, staffIds)
  }

  useEffect(() => {
    const url = counselorBranch ? `/employees/?branch=${counselorBranch}` : '/employees/'
    api.get(url).then(r => {
      const all = r.data.results || r.data || []
      setEmps(all.filter(e => ['trainer', 'mentor'].includes(e.designation?.toLowerCase())))
    }).catch(() => setEmps([]))
    api.get('/courses/').then(r => setCourses(r.data.results || r.data || [])).catch(() => setCourses([]))
    api.get('/course-types/').then(r => setCourseTypes(r.data.results || r.data || [])).catch(() => setCourseTypes([]))
  }, [counselorBranch])

  useEffect(() => {
    setAssignments(prev => {
      const next = { ...prev }
      enrolledCourses.forEach(course => {
        const courseId = String(course.course_id)
        if (!next[courseId]) next[courseId] = sectionFromExistingBatches(course)
      })
      Object.keys(next).forEach(courseId => {
        if (!enrolledCourses.some(course => String(course.course_id) === courseId)) delete next[courseId]
      })
      return next
    })
  }, [student.id, student.student_id, enrolledCourses.length])

  useEffect(() => {
    enrolledCourses.forEach(course => {
      const courseId = String(course.course_id)
      const section = assignments[courseId]
      if (!section) return
      const detail = courseDetails(course)
      if (section.createForm.course_type !== (detail.course_type || section.createForm.course_type)) {
        setCourseSection(courseId, current => ({
          ...current,
          createForm: {
            ...current.createForm,
            course_name: courseId,
            course_type: detail.course_type || current.createForm.course_type || '',
          },
        }))
      }
    })
  }, [courses.length])

  const selectedAssignmentCourses = () => enrolledCourses.filter(course => {
    const section = assignments[String(course.course_id)]
    return section?.staffIds?.length > 0
  })

  const validateAll = (coursesToSubmit) => {
    const nextErrors = {}
    coursesToSubmit.forEach(course => {
      const courseId = String(course.course_id)
      const section = assignments[courseId] || initialSection(course)
      if (section.staffIds.length === 1) {
        const id = section.staffIds[0]
        if (!section.batchByStaff[id]) nextErrors[courseId] = 'Select an existing batch for the selected staff.'
      } else {
        const hasSelectedExisting = section.parallelMode !== 'new' && section.selectedParallelBatchId
        if (hasSelectedExisting) return
        if (section.parallelMode !== 'new') {
          nextErrors[courseId] = 'Select an existing parallel batch or choose Create New Parallel Batch.'
          return
        }
        const missingTiming = section.staffIds.find(id => !section.staffTimings[id])
        if (missingTiming) nextErrors[courseId] = 'Select timing for every selected staff.'
        else if (!section.createForm.start_date) nextErrors[courseId] = 'Select batch start date.'
        else if (!section.createForm.end_date || section.error) nextErrors[courseId] = section.error || 'Selected course duration is invalid.'
      }
    })
    if (Object.keys(nextErrors).length) {
      setAssignments(prev => {
        const next = { ...prev }
        Object.entries(nextErrors).forEach(([courseId, error]) => {
          next[courseId] = { ...(next[courseId] || {}), error }
        })
        return next
      })
      toast.error('Complete the selected course assignment details')
      return false
    }
    return true
  }

  const submitAssignments = async () => {
    if (!enrolledCourses.length) return toast.error('No active course enrollment found')
    const coursesToSubmit = selectedAssignmentCourses()
    if (!coursesToSubmit.length) return toast.error('Select staff for at least one course to assign')
    if (!validateAll(coursesToSubmit)) return
    setSaving(true)
    try {
      for (const course of coursesToSubmit) {
        const courseId = String(course.course_id)
        const section = assignments[courseId]
        if (section.staffIds.length === 1) {
          await api.post(`/students/${student.student_id}/assign-staff/`, {
            staff_id: section.staffIds[0],
            staff_ids: section.staffIds,
            staff_batch_map: section.batchByStaff,
            course_id: courseId,
            batch_ids: [section.batchByStaff[section.staffIds[0]]],
          })
          continue
        }

        if (section.parallelMode !== 'new' && section.selectedParallelBatchId) {
          await api.post(`/students/${student.student_id}/assign-staff/`, {
            staff_id: section.staffIds[0],
            staff_ids: section.staffIds,
            staff_batch_map: Object.fromEntries(section.staffIds.map(id => [id, section.selectedParallelBatchId])),
            course_id: courseId,
            batch_ids: [section.selectedParallelBatchId],
          })
          continue
        }

        const batchNumber = section.createForm.batch_number || await ensureBatchNumber(courseId)
        if (!batchNumber) throw new Error('Unable to generate batch number.')
        const staffAssignments = section.staffIds.map(id => ({
          staff_id: Number(id),
          timing: section.staffTimings[id],
        }))
        const fd = new FormData()
        fd.append('batch_number', batchNumber)
        fd.append('course_type', section.createForm.course_type)
        fd.append('course_name', courseId)
        fd.append('start_date', section.createForm.start_date)
        fd.append('end_date', section.createForm.end_date)
        fd.append('branch', counselorBranch)
        fd.append('staff_assignments', JSON.stringify(staffAssignments))
        const res = await api.post('/batches/create/', fd)
        const createdBatch = res.data.batch
        const createdBatchWithTrainers = {
          ...createdBatch,
          trainer_ids: section.staffIds.map(Number),
          trainers: section.staffIds.map(id => {
            const staff = emps.find(emp => String(emp.id) === String(id))
            return {
              id: Number(id),
              name: `${staff?.first_name || ''} ${staff?.last_name || ''}`.trim(),
              batch_timing: section.staffTimings[id],
            }
          }),
        }
        setCourseSection(courseId, current => {
          const staffBatches = { ...current.staffBatches }
          current.staffIds.forEach(id => {
            const existing = staffBatches[id] || []
            staffBatches[id] = existing.some(batch => String(batch.id) === String(createdBatch.id))
              ? existing
              : [createdBatchWithTrainers, ...existing]
          })
          return {
            ...current,
            staffBatches,
            selectedParallelBatchId: String(createdBatch.id),
            parallelMode: 'existing',
          }
        })
        await api.post(`/students/${student.student_id}/assign-staff/`, {
          staff_id: section.staffIds[0],
          staff_ids: section.staffIds,
          staff_batch_map: Object.fromEntries(section.staffIds.map(id => [id, createdBatch.id])),
          course_id: courseId,
          batch_ids: [createdBatch.id],
        })
      }
      toast.success('Batches assigned successfully!')
      onSaved()
    } catch (err) {
      const d = err.response?.data || {}
      toast.error(d.error || d.detail || Object.values(d)[0]?.[0] || err.message || 'Assignment failed')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal open onClose={onClose} title={`Assign Batches - ${student.first_name} ${student.last_name || ''}`} size="xl">
      <div style={{ display: 'grid', gap: 18 }}>
        <div className="ls-alert-info">
          <i className="fas fa-user-graduate" style={{ marginRight: 8 }} />
          <strong>{student.first_name} {student.last_name || ''}</strong>
          <span style={{ marginLeft: 8 }}>{student.student_id}</span>
          {counselorBranch && <span style={{ marginLeft: 8 }}>Branch: {counselorBranch}</span>}
        </div>

        {enrolledCourses.length === 0 ? (
          <div className="ls-alert-warning">
            <i className="fas fa-exclamation-triangle" style={{ marginRight: 8 }} />
            No active course enrollment found. Edit the student and select courses first.
          </div>
        ) : enrolledCourses.map((course, index) => {
          const courseId = String(course.course_id)
          const section = assignments[courseId] || initialSection(course)
          const detail = courseDetails(course)
          const isParallel = section.staffIds.length > 1
          const isSingle = section.staffIds.length === 1
          const parallelOptions = matchingParallelBatches(courseId, section)
          const creatingNewParallel = isParallel && section.parallelMode === 'new'
          return (
            <div key={courseId} className="ls-card" style={{ overflow: 'visible' }}>
              <div className="ls-card-header" style={{ alignItems: 'flex-start', gap: 12 }}>
                <div>
                  <h5 style={{ margin: 0 }}>Course Assignment {index + 1}</h5>
                  <div style={{ marginTop: 6, color: T.slate, fontWeight: 800 }}>
                    {course.course_name}
                    {detail.duration && <span style={{ marginLeft: 8, fontWeight: 600 }}>Duration: {detail.duration}</span>}
                  </div>
                </div>
                <Badge text={isParallel ? 'Parallel Batch' : isSingle ? 'Normal Batch' : 'Pending'} variant={isParallel ? 'warning' : isSingle ? 'success' : 'default'} />
              </div>

              <div style={{ padding: 18, display: 'grid', gap: 18 }}>
                <FG label="Select Staff">
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
                    {emps.map(emp => {
                      const checked = section.staffIds.includes(String(emp.id))
                      return (
                        <label key={emp.id} style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 48, padding: '10px 12px', borderRadius: 10, border: `1px solid ${checked ? T.amber : 'rgba(255,255,255,.12)'}`, background: checked ? 'rgba(244,169,64,.14)' : 'rgba(255,255,255,.04)', cursor: 'pointer' }}>
                          <input type="checkbox" checked={checked} onChange={() => toggleStaff(course, emp.id)} style={{ width: 16, height: 16, accentColor: T.amber }} />
                          <span style={{ display: 'grid', gap: 2 }}>
                            <strong>{emp.first_name} {emp.last_name || ''}</strong>
                            <small style={{ color: T.slate }}>{emp.designation} - {emp.branch}</small>
                          </span>
                        </label>
                      )
                    })}
                  </div>
                </FG>

                {isSingle && (
                  <FG label="Select Existing Batch">
                    {section.loadingBatches ? (
                      <div style={{ padding: 12, textAlign: 'center' }}><i className="fas fa-spinner fa-spin" style={{ color: T.amber }} /> Loading batches...</div>
                    ) : section.staffIds.map(id => {
                      const staff = emps.find(emp => String(emp.id) === String(id))
                      const options = section.staffBatches[id] || []
                      return (
                        <div key={id} style={{ display: 'grid', gap: 8 }}>
                          <label style={{ fontWeight: 800 }}>{staff?.first_name} {staff?.last_name || ''}</label>
                          <Sel value={section.batchByStaff[id] || ''} onChange={e => setCourseSection(courseId, current => ({ ...current, batchByStaff: { ...current.batchByStaff, [id]: e.target.value }, error: '' }))}>
                            <option value="">Select Batch</option>
                            {options.map(batch => <option key={batch.id} value={batch.id}>{getBatchDisplayName(batch)} - {batch.batch_timing}</option>)}
                          </Sel>
                          {options.length === 0 && <span className="ls-hint">No existing batches found for this staff.</span>}
                        </div>
                      )
                    })}
                    <span className="ls-hint">Single staff uses the existing normal batch assignment flow.</span>
                  </FG>
                )}

                {isParallel && (
                  <>
                    <div className="ls-alert-info">
                      <i className="fas fa-layer-group" style={{ marginRight: 8 }} />
                      Multiple staff selected. Select an existing common parallel batch, or create a new shared batch if needed.
                    </div>
                    <FG label="Available Parallel Batches">
                      {section.loadingBatches ? (
                        <div style={{ padding: 12, textAlign: 'center' }}><i className="fas fa-spinner fa-spin" style={{ color: T.amber }} /> Checking parallel batches...</div>
                      ) : parallelOptions.length > 0 ? (
                        <div style={{ display: 'grid', gap: 8 }}>
                          {parallelOptions.map(batch => (
                            <label key={batch.id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '10px 12px', borderRadius: 10, border: `1px solid ${String(section.selectedParallelBatchId) === String(batch.id) ? T.amber : 'rgba(255,255,255,.12)'}`, background: String(section.selectedParallelBatchId) === String(batch.id) ? 'rgba(244,169,64,.14)' : 'rgba(255,255,255,.04)', cursor: 'pointer' }}>
                              <input
                                type="radio"
                                checked={String(section.selectedParallelBatchId) === String(batch.id) && section.parallelMode !== 'new'}
                                onChange={() => setCourseSection(courseId, current => ({ ...current, selectedParallelBatchId: String(batch.id), parallelMode: 'existing', error: '' }))}
                                style={{ width: 16, height: 16, accentColor: T.amber }}
                              />
                              <span style={{ display: 'grid', gap: 2 }}>
                                <strong>{getBatchDisplayName(batch)}</strong>
                                <small style={{ color: T.slate }}>
                                  {(batch.trainers || []).map(trainer => `${trainer.name}${trainer.batch_timing ? ` - ${trainer.batch_timing}` : ''}`).join(' | ') || batch.batch_timing}
                                </small>
                              </span>
                            </label>
                          ))}
                        </div>
                      ) : (
                        <div className="ls-alert-warning" style={{ margin: 0 }}>
                          No existing parallel batch found for this course and selected staff combination.
                        </div>
                      )}
                      <button
                        className="ls-btn ls-btn-ghost"
                        type="button"
                        style={{ marginTop: 10 }}
                        onClick={() => setCourseSection(courseId, current => ({
                          ...current,
                          selectedParallelBatchId: '',
                          parallelMode: current.parallelMode === 'new' ? 'existing' : 'new',
                          error: '',
                        }))}
                      >
                        <i className={`fas ${section.parallelMode === 'new' ? 'fa-list' : 'fa-plus'}`} />
                        {section.parallelMode === 'new' ? 'Use Existing Batch' : 'Create New Parallel Batch'}
                      </button>
                    </FG>
                    {creatingNewParallel && <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 12 }}>
                      {section.staffIds.map(id => {
                        const staff = emps.find(emp => String(emp.id) === String(id))
                        const schedules = section.staffBatches[id] || []
                        return (
                          <div key={id} style={{ padding: 12, borderRadius: 10, border: '1px solid rgba(255,255,255,.12)', background: 'rgba(255,255,255,.04)', display: 'grid', gap: 8 }}>
                            <strong>{staff?.first_name} {staff?.last_name || ''}</strong>
                            <Sel value={section.staffTimings[id] || ''} onChange={e => setCourseSection(courseId, current => ({ ...current, staffTimings: { ...current.staffTimings, [id]: e.target.value }, error: '' }))}>
                              <option value="">Select timing</option>
                              {timings.map(timing => <option key={timing} value={timing}>{timing}</option>)}
                            </Sel>
                            <small style={{ color: T.slate }}>
                              {section.loadingBatches ? 'Loading schedules...' : schedules.length ? schedules.slice(0, 3).map(batch => `${getBatchDisplayName(batch)} - ${batch.batch_timing}`).join(' | ') : 'No existing batches found.'}
                            </small>
                          </div>
                        )
                      })}
                    </div>}
                    {creatingNewParallel && <div className="ls-row-grid-2">
                      <FG label="Batch ID" hint={section.loadingBatchNumber ? 'Generating...' : 'Auto-generated based on branch'}>
                        <Inp value={section.createForm.batch_number} readOnly placeholder="Auto-generated" />
                      </FG>
                      <FG label="Course Type">
                        <Sel value={section.createForm.course_type} onChange={e => updateCreateForm(course, { course_type: e.target.value })}>
                          <option value="">Select type</option>
                          {(courseTypes || []).map(type => <option key={type.id || type.value} value={type.value}>{type.name}</option>)}
                        </Sel>
                      </FG>
                      <FG label="Start Date">
                        <Inp type="date" value={section.createForm.start_date} onChange={e => updateCreateForm(course, { start_date: e.target.value })} />
                      </FG>
                      <FG label="End Date" hint="Calculated from selected course duration">
                        <Inp type="date" value={section.createForm.end_date} readOnly />
                      </FG>
                    </div>}
                  </>
                )}

                {section.error && (
                  <div className="ls-alert-warning" style={{ margin: 0 }}>
                    <i className="fas fa-exclamation-circle" style={{ marginRight: 8 }} />
                    {section.error}
                  </div>
                )}
              </div>
            </div>
          )
        })}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 12, paddingTop: 4 }}>
          <button className="ls-btn ls-btn-ghost" type="button" onClick={onClose}>Cancel</button>
          <button className="ls-btn ls-btn-primary" type="button" disabled={saving || enrolledCourses.length === 0} onClick={submitAssignments}>
            <i className={`fas ${saving ? 'fa-spinner fa-spin' : 'fa-user-check'}`} />
            {saving ? 'Assigning...' : 'Assign Batches'}
          </button>
        </div>
      </div>
    </Modal>
  )
}


function AssignModal({ student, counselorBranch, onClose, onSaved }) {
  const navigate = useNavigate()
  const [emps, setEmps] = useState([])
  const [batches, setBatches] = useState([])
  const [staffId, setStaffId] = useState('')
  const [batchId, setBatchId] = useState('')
  const [batchIds, setBatchIds] = useState([])
  const [staffIds, setStaffIds] = useState([])
  const [staffBatches, setStaffBatches] = useState({})
  const [batchByStaff, setBatchByStaff] = useState({})
  const enrolledCourses = student.enrolled_courses || []
  const initialCourseId = enrolledCourses[0]?.course_id ? String(enrolledCourses[0].course_id) : ''
  const [selectedCourseId, setSelectedCourseId] = useState(initialCourseId)
  const [batchMode, setBatchMode] = useState('new')
  const [showCreateBatch, setShowCreateBatch] = useState(true)
  const [createForm, setCreateForm] = useState({
    batch_number: '',
    course_type: '',
    course_name: '',
    start_date: '',
    end_date: '',
    batch_timing: '',
  })
  const [logsheetFile, setLogsheetFile] = useState(null)
  const [courseLogsheetUrl, setCourseLogsheetUrl] = useState(null)
  const [courses, setCourses] = useState([])
  const [courseTypes, setCourseTypes] = useState([])
  const [durationError, setDurationError] = useState('')
  const [loadingBatches, setLoadingBatches] = useState(false)
  const [saving, setSaving] = useState(false)
  const [creatingBatch, setCreatingBatch] = useState(false)
  const [staffTimings, setStaffTimings] = useState({})
  const isSingleStaffAssignment = staffIds.length === 1
  const isParallelBatch = staffIds.length > 1

  useEffect(() => {
    // ✅ Filter employees by counselor's branch AND only trainers/mentors
    const url = counselorBranch
      ? `/employees/?branch=${counselorBranch}`
      : '/employees/'
    api.get(url).then(r => {
      const all = r.data.results || r.data || []
      // ✅ Extra safety: filter only trainer/mentor, exclude counselors
      const filtered = all.filter(e =>
        ['trainer', 'mentor'].includes(e.designation?.toLowerCase())
      )
      setEmps(filtered)
    })
  }, [counselorBranch])

  useEffect(() => {
    setBatchByStaff({})
    setBatchIds([])
  }, [selectedCourseId])

  useEffect(() => {
    if (isParallelBatch) {
      setBatchMode('new')
      setShowCreateBatch(true)
    } else {
      setBatchMode('existing')
      setShowCreateBatch(false)
      setStaffTimings({})
    }
  }, [isParallelBatch])

  useEffect(() => {
    if (staffIds.length === 0) {
      setBatches([])
      setBatchId('')
      setBatchIds([])
      setStaffBatches({})
      setBatchByStaff({})
      return
    }
    setLoadingBatches(true)
    Promise.all(staffIds.map(id =>
      api.get(`/trainer-batches/${id}/`)
        .then(r => [id, r.data.results || r.data || []])
        .catch(() => api.get(`/batches/?faculty=${id}`).then(r => [id, r.data.results || r.data || []]).catch(() => [id, []]))
    ))
      .then(entries => {
        const next = {}
        const all = []
        entries.forEach(([id, list]) => {
          next[id] = list
          all.push(...list)
        })
        setStaffBatches(next)
        setBatches(all)
      })
      .finally(() => setLoadingBatches(false))
  }, [staffIds])

  useEffect(() => {
    api.get('/courses/').then(r => setCourses(r.data.results || r.data || [])).catch(() => setCourses([]))
    api.get('/course-types/').then(r => setCourseTypes(r.data.results || r.data || [])).catch(() => setCourseTypes([]))
  }, [])

  useEffect(() => {
    const selectedCourse = courses.find(course => String(course.id) === String(selectedCourseId))
    setCreateForm(p => ({
      ...p,
      course_name: selectedCourseId || '',
      course_type: selectedCourse?.course_type || p.course_type || '',
    }))
    setCourseLogsheetUrl(selectedCourse?.course_logsheet || null)
    setLogsheetFile(null)
  }, [selectedCourseId, courses])

  useEffect(() => {
    if (!createForm.course_name || !createForm.start_date) {
      setDurationError('')
      if (createForm.end_date) setCreateForm(p => ({ ...p, end_date: '' }))
      return
    }
    const selectedCourse = courses.find(course => String(course.id) === String(createForm.course_name))
    if (!selectedCourse) return
    const { endDate, error } = calculateBatchEndDate(selectedCourse.duration, createForm.start_date)
    setDurationError(error)
    setCreateForm(p => (p.end_date === endDate ? p : { ...p, end_date: endDate }))
  }, [createForm.course_name, createForm.start_date, courses])

  useEffect(() => {
    if (!isParallelBatch || createForm.batch_number || !counselorBranch) return
    api.get(`/generate/batch-number/?branch=${counselorBranch}`)
      .then(r => setCreateForm(p => ({ ...p, batch_number: r.data.batch_number || '' })))
      .catch(() => {})
  }, [isParallelBatch, counselorBranch, createForm.batch_number])

  const timings = [
    'Morning (10:00 AM - 11:00 AM)',
    'Morning (11:00 AM - 12:00 PM)',
    'Afternoon (12:00 PM - 1:00 PM)',
    'Afternoon (1:00 PM - 2:00 PM)',
    'Evening (3:00 PM - 4:00 PM)',
    'Evening (4:00 PM - 5:00 PM)',
    'Evening (5:00 PM - 6:00 PM)',
    'Evening (6:00 PM - 7:00 PM)',
    'Saturday (10:00 AM - 2:00 PM)',
    'Saturday (3:00 PM - 5:00 PM)',
    'Sunday (10:00 AM - 2:00 PM)',
  ]

  const assignStudent = async (targetBatchId) => {
    await api.post(`/students/${student.student_id}/assign-staff/`, {
      staff_id: staffIds[0],
      staff_ids: staffIds,
      staff_batch_map: batchByStaff,
      course_id: selectedCourseId,
      batch_ids: Array.isArray(targetBatchId) ? targetBatchId : [targetBatchId],
    })
  }

  const handleCreateCourseChange = (courseId) => {
    setCreateForm(p => ({ ...p, course_name: courseId }))
    const selectedCourse = courses.find(course => String(course.id) === String(courseId))
    setCourseLogsheetUrl(selectedCourse?.course_logsheet || null)
    setLogsheetFile(null)
  }

  const resetCreateBatchForm = () => {
    setCreateForm({
      batch_number: '',
      course_type: '',
      course_name: '',
      start_date: '',
      end_date: '',
      batch_timing: '',
    })
    setLogsheetFile(null)
    setCourseLogsheetUrl(null)
  }

  const createBatchAndAssign = async (e) => {
    e.preventDefault()
    if (staffIds.length === 0) return toast.error('Select staff first')
    if (!selectedCourseId) return toast.error('Select course first')
    if (!isParallelBatch) return toast.error('Select multiple staff to create a parallel batch')
    if (!createForm.start_date) return toast.error('Select start date')
    const missingTimingStaff = staffIds.find(id => !staffTimings[id])
    if (missingTimingStaff) return toast.error('Select timing for every staff')
    if (!createForm.end_date || durationError) return toast.error(durationError || 'Select a valid course duration')
    setCreatingBatch(true)
    try {
      const staffAssignments = staffIds.map(id => ({
        staff_id: Number(id),
        timing: staffTimings[id],
      }))
      const fd = new FormData()
      Object.entries({
        batch_number: createForm.batch_number,
        course_type: createForm.course_type,
        course_name: createForm.course_name,
        start_date: createForm.start_date,
        end_date: createForm.end_date,
        branch: counselorBranch,
      }).forEach(([k, v]) => { if (v) fd.append(k, v) })
      fd.append('staff_assignments', JSON.stringify(staffAssignments))
      if (logsheetFile) {
        fd.append('course_logsheet', logsheetFile)
        fd.append('logsheet_file', logsheetFile)
      }
      const res = await api.post('/batches/create/', fd)
      const createdBatch = res.data.batch
      await assignStudent(createdBatch.id)
      toast.success('Batch created and student assigned!')
      setShowCreateBatch(false)
      resetCreateBatchForm()
      onSaved()
    } catch (err) {
      const d = err.response?.data || {}
      if (d.next_batch_number) {
        setCreateForm(p => ({ ...p, batch_number: d.next_batch_number }))
      }
      toast.error(d.error || d.detail || Object.values(d)[0]?.[0] || 'Batch create / assign failed')
    } finally {
      setCreatingBatch(false)
    }
  }

  const batchesForStaff = (id) => {
    return staffBatches[id] || []
  }

  const selectedBatchIds = [...new Set(Object.values(batchByStaff).filter(Boolean).map(String))]

  const toggleStaff = (id) => {
    const value = String(id)
    setStaffIds(prev => prev.includes(value) ? prev.filter(x => x !== value) : [...prev, value])
    setBatchByStaff(prev => {
      const next = { ...prev }
      if (staffIds.includes(value)) delete next[value]
      return next
    })
    setStaffTimings(prev => {
      const next = { ...prev }
      if (staffIds.includes(value)) delete next[value]
      return next
    })
  }

  return (
     <>
    <Modal open onClose={onClose} title={`Assign — ${student.first_name} ${student.last_name}`} size="md">

      {/* Branch info */}
      {counselorBranch && (
        <div className="ls-alert-info" style={{ marginBottom: 14 }}>
          <i className="fas fa-info-circle" style={{ marginRight: 8 }} />
          Showing staff from <strong>{counselorBranch}</strong> branch only
        </div>
      )}

      <FG label="Student Courses">
        {enrolledCourses.length === 0 ? (
          <div className="ls-alert-warning">
            <i className="fas fa-exclamation-triangle" style={{ marginRight: 8 }} />
            No active course enrollment found. Edit the student and select courses first.
          </div>
        ) : (
          <div style={{ display: 'grid', gap: 8 }}>
            {enrolledCourses.map(course => {
              const checked = selectedCourseId === String(course.course_id)
              const assigned = course.batches || []
              return (
                <label key={course.course_id} style={{ display: 'block', padding: 10, borderRadius: 8, border: `1px solid ${checked ? T.amber : 'rgba(255,255,255,.12)'}`, background: checked ? 'rgba(244,169,64,.12)' : 'rgba(255,255,255,.04)' }}>
                  <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                    <input
                      type="radio"
                      name="student-course"
                      checked={checked}
                      onChange={() => { setSelectedCourseId(String(course.course_id)); setBatchIds([]); setBatchByStaff({}) }}
                      style={{ width: 16, height: 16, accentColor: T.amber }}
                    />
                    <strong>{course.course_name}</strong>
                  </div>
                  {assigned.length > 0 && (
                    <div style={{ marginTop: 6, paddingLeft: 26, color: T.slate, fontSize: 12 }}>
                      Assigned: {assigned.map(b => `${getBatchDisplayName(b)} (${b.batch_timing})`).join(', ')}
                    </div>
                  )}
                </label>
              )
            })}
          </div>
        )}
      </FG>

      <FG label="Select Trainer / Mentor">
        <div style={{ display: 'grid', gap: 8, maxHeight: 210, overflowY: 'auto' }}>
          {emps.map(e => {
            const checked = staffIds.includes(String(e.id))
            return (
              <label key={e.id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: 10, borderRadius: 8, border: `1px solid ${checked ? T.amber : 'rgba(255,255,255,.12)'}`, background: checked ? 'rgba(244,169,64,.12)' : 'rgba(255,255,255,.04)' }}>
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleStaff(e.id)}
                  style={{ width: 16, height: 16, accentColor: T.amber }}
                />
                <span style={{ fontWeight: 700 }}>{e.first_name} {e.last_name || ''}</span>
                <span style={{ color: T.slate, fontSize: 12 }}>{e.designation} - {e.branch}</span>
              </label>
            )
          })}
        </div>
      </FG>

      {isSingleStaffAssignment && (
        <FG label="Select Batch">
          {loadingBatches ? (
            <div style={{ textAlign: 'center', padding: 12 }}>
              <i className="fas fa-spinner fa-spin" style={{ color: T.amber }} /> Loading batches...
            </div>
          ) : (
            <div style={{ display: 'grid', gap: 12 }}>
              {staffIds.map(id => {
                const staff = emps.find(e => String(e.id) === String(id))
                const options = batchesForStaff(id)
                return (
                  <div key={id} style={{ padding: 12, borderRadius: 8, border: '1px solid rgba(255,255,255,.12)', background: 'rgba(255,255,255,.04)' }}>
                    <div style={{ fontWeight: 800, marginBottom: 8 }}>{staff?.first_name} {staff?.last_name || ''}</div>
                    {options.length === 0 ? (
                      <div className="ls-alert-warning" style={{ margin: 0 }}>
                        No batches found for this staff.
                      </div>
                    ) : (
                      <Sel
                        value={batchByStaff[id] || ''}
                        onChange={e => setBatchByStaff(prev => ({ ...prev, [id]: e.target.value }))}
                      >
                        <option value="">Select Batch</option>
                        {options.map(b => (
                          <option key={b.id} value={b.id}>
                            {getBatchDisplayName(b)} - {b.batch_timing}
                          </option>
                        ))}
                      </Sel>
                    )}
                  </div>
                )
              })}
            </div>
          )}
          <span className="ls-hint">Single staff assignment uses the normal existing batch flow.</span>
        </FG>
      )}

      {isParallelBatch && (
        <FG label="Create Parallel Batch">
          <div className="ls-alert-info" style={{ marginBottom: 12 }}>
            <i className="fas fa-layer-group" style={{ marginRight: 8 }} />
            One new shared batch will be created for all selected staff. Existing batches are not used for parallel assignment.
          </div>
          <div style={{ display: 'grid', gap: 10, marginBottom: 14 }}>
            {staffIds.map(id => {
              const staff = emps.find(e => String(e.id) === String(id))
              const schedules = batchesForStaff(id)
              return (
                <div key={id} style={{ padding: 12, borderRadius: 8, border: '1px solid rgba(255,255,255,.12)', background: 'rgba(255,255,255,.04)' }}>
                  <div style={{ fontWeight: 800, marginBottom: 8 }}>{staff?.first_name} {staff?.last_name || ''}</div>
                  <Sel value={staffTimings[id] || ''} onChange={e => setStaffTimings(prev => ({ ...prev, [id]: e.target.value }))} required>
                    <option value="" disabled>Select timing for this staff</option>
                    {timings.map(t => <option key={t} value={t}>{t}</option>)}
                  </Sel>
                  <div style={{ marginTop: 8, color: T.slate, fontSize: 12 }}>
                    {loadingBatches ? 'Loading existing timings...' : schedules.length === 0 ? 'No existing batches found.' : schedules.slice(0, 4).map(b => `${getBatchDisplayName(b)} - ${b.batch_timing}`).join(' | ')}
                  </div>
                </div>
              )
            })}
          </div>
          <div className="ls-row-grid-2">
            <FG label="Batch ID" required hint="Auto-generated based on branch">
              <Inp value={createForm.batch_number} readOnly placeholder="Auto-generated" required />
            </FG>
            <FG label="Course Type" required>
              <Sel value={createForm.course_type} onChange={e => setCreateForm(p => ({ ...p, course_type: e.target.value }))} required>
                <option value="" disabled>Select type</option>
                {(courseTypes || []).map(type => (
                  <option key={type.id || type.value} value={type.value}>{type.name}</option>
                ))}
              </Sel>
            </FG>
            <FG label="Start Date" required>
              <Inp type="date" value={createForm.start_date} onChange={e => setCreateForm(p => ({ ...p, start_date: e.target.value }))} required />
            </FG>
            <FG label="End Date" required hint="Calculated from selected course duration">
              <Inp type="date" value={createForm.end_date} readOnly required />
              {durationError && <span className="ls-hint" style={{ color: T.rose }}>{durationError}</span>}
            </FG>
          </div>
          {courseLogsheetUrl && !logsheetFile && (
            <div className="ls-alert-info" style={{ marginTop: 6 }}>
              <i className="fas fa-file-pdf" style={{ marginRight: 8 }} />
              Logsheet loaded from selected course.
            </div>
          )}
        </FG>
      )}
      <hr className="ls-divider" />
      <div style={{ display: 'flex', justifyContent: 'center', gap: 12 }}>
        {isParallelBatch ? (
          <button
            className="ls-btn ls-btn-primary"
            disabled={creatingBatch || !selectedCourseId || !createForm.start_date || !createForm.end_date || !!durationError || staffIds.some(id => !staffTimings[id])}
            onClick={createBatchAndAssign}
          >
            <i className={`fas ${creatingBatch ? 'fa-spinner fa-spin' : 'fa-plus'}`} />
            {creatingBatch ? 'Creating...' : 'Create Parallel Batch & Assign'}
          </button>
        ) : (
          <button
            className="ls-btn ls-btn-primary"
            disabled={saving || !isSingleStaffAssignment || !selectedCourseId || selectedBatchIds.length === 0}
            onClick={async () => {
              if (!isSingleStaffAssignment || !selectedCourseId || selectedBatchIds.length === 0) return toast.error('Select course, staff and batch')
              setSaving(true)
              try {
                await assignStudent(selectedBatchIds)
                toast.success('Assigned successfully!')
                onSaved()
              } catch (err) {
                toast.error(err.response?.data?.error || 'Assignment failed')
              } finally {
                setSaving(false)
              }
            }}
          >
            <i className={`fas ${saving ? 'fa-spinner fa-spin' : 'fa-user-check'}`} />
            {saving ? 'Assigning...' : 'Assign'}
          </button>
        )}
        <button className="ls-btn ls-btn-ghost" onClick={onClose}>Cancel</button>
      </div>
    </Modal>
    </>
  )
}


// ══════════════════════════════════════════════════════════════════════════════
// COURSES LIST
// ══════════════════════════════════════════════════════════════════════════════
function CourseTitleCell({ course, onSaved }) {
  const [draft, setDraft] = useState(course.title || '')
  const [saving, setSaving] = useState(false)
  const busy = useRef(false)
  useEffect(() => { setDraft(course.title || '') }, [course.title])

  const save = async () => {
    if (busy.current) return
    const title = draft.trim()
    if (title === (course.title || '')) return
    busy.current = true
    setSaving(true)
    try {
      const { data } = await api.patch(`/courses/${course.id}/`, { title })
      setDraft(data.title || '')
      onSaved(data)
      toast.success('Title saved')
    } catch (err) {
      toast.error(err.response?.data?.title?.[0] || err.response?.data?.detail || 'Could not save title. Press Enter to retry.')
    } finally {
      busy.current = false
      setSaving(false)
    }
  }

  return <div style={{ position: 'relative', width: 210, maxWidth: '100%' }}>
    <input className="ls-input" aria-label={`Title for ${course.course_name}`} title="Press Enter to save; Escape to cancel"
      maxLength={150} value={draft} placeholder="Enter title" disabled={saving}
      style={{ width: '100%', minWidth: 0, paddingRight: 30 }}
      onChange={event => setDraft(event.target.value)}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return
        if (event.key === 'Enter') { event.preventDefault(); save() }
        if (event.key === 'Escape') { event.preventDefault(); setDraft(course.title || '') }
      }} />
    {saving && <i className="fas fa-spinner fa-spin" role="status" aria-label="Saving title" style={{ position: 'absolute', right: 10, top: 13, color: T.slate }} />}
  </div>
}

export function CoursesList() {
  const [data, setData] = useState([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [showForm, setShowForm] = useState(false)
  const [editItem, setEditItem] = useState(null)
  const [deleteId, setDeleteId] = useState(null)
  const typeVar = { software: 'info', cloud: 'teal', hardware: 'warning' }

  const load = async () => {
    setLoading(true)
    try {
      let next = '/courses/'
      const rows = []
      while (next) {
        const { data: response } = await api.get(next)
        rows.push(...(Array.isArray(response) ? response : response.results || []))
        next = Array.isArray(response) ? null : response.next
      }
      setData(rows)
    } catch {
      toast.error('Could not load courses')
    } finally {
      setLoading(false)
    }
  }
  useEffect(() => { load() }, [])
  const terms = search.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const filteredCourses = data.filter(course => {
    const text = [course.title, course.course_name, course.course_type, course.duration, course.total_hours].filter(Boolean).join(' ').toLowerCase()
    return terms.every(term => text.includes(term))
  })

  return (
    <div className="ls-root">
      <Styles />
      <PH title="📚 Courses" sub="Manage available courses"
        btn={<button className="ls-btn ls-btn-primary" onClick={() => { setEditItem(null); setShowForm(true) }}><i className="fas fa-plus" />Add Course</button>} />

      <div className="ls-card">
        <SH title="All Courses" count={filteredCourses.length} />
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '12px 22px', borderBottom: `1px solid ${T.border}` }}>
          <i className="fas fa-search" aria-hidden="true" style={{ color: T.slate }} />
          <input className="ls-input" type="search" aria-label="Search courses" placeholder="Search title, course, type or duration" value={search} onChange={event => setSearch(event.target.value)} style={{ width: 320, maxWidth: '100%', minWidth: 0 }} />
          {search && <button type="button" className="ls-btn ls-btn-ghost ls-btn-icon" onClick={() => setSearch('')} title="Clear search" aria-label="Clear course search"><i className="fas fa-times" /></button>}
        </div>
        {loading ? <Spin /> : filteredCourses.length === 0 ? <Empty msg={search.trim() ? 'No courses match your search.' : 'No courses found.'} /> : (
          <div style={{ overflowX: 'auto' }}>
            <table className="ls-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Title</th>
                  <th>Course</th>
                  <th>Type</th>
                  <th>Duration</th>
                  <th>Total Hours</th>
                  <th>Fee</th>
                  <th>Logsheet</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredCourses.map((c, i) => (
                  <tr key={c.id}>
                    <td style={{ color: T.slate, fontSize: 12 }}>{i + 1}</td>
                    <td style={{ width: 230, maxWidth: 230 }}><CourseTitleCell course={c} onSaved={updated => setData(previous => previous.map(course => course.id === updated.id ? updated : course))} /></td>
                    <td style={{ fontWeight: 600, width: 220, maxWidth: 220 }}>
                      <span title={c.course_name} style={{ display: 'block', width: 220, maxWidth: '100%', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{c.course_name}</span>
                    </td>
                    <td><Badge text={c.course_type} variant={typeVar[c.course_type] || 'default'} /></td>
                    <td style={{ fontSize: 13, color: T.slate }}>{c.duration || 'Duration missing'}</td>
                    <td style={{ fontSize: 13, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>{c.total_hours != null ? `${c.total_hours} Hours` : <span title="Not set" style={{ color: T.slateLight }}>—</span>}</td>
                    <td style={{ fontSize: 13, fontWeight: 600, color: T.sage }}>
                      {c.fee ? `₹${Number(c.fee).toLocaleString('en-IN')}` : '—'}
                    </td>
                    <td>
                      {c.course_logsheet
                        ? <a href={c.course_logsheet} target="_blank" rel="noreferrer" className="ls-btn ls-btn-ghost ls-btn-sm"><i className="fas fa-file-pdf" /> View PDF</a>
                        : <span style={{ color: T.slateLight, fontSize: 12 }}>No file</span>}
                    </td>
                    <td style={{ fontSize: 12, color: T.slate }}>{c.created_at ? new Date(c.created_at).toLocaleDateString('en-IN') : '—'}</td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button className="ls-btn ls-btn-ghost ls-btn-sm" onClick={() => { setEditItem(c); setShowForm(true) }}><i className="fas fa-edit" /></button>
                        <button className="ls-btn ls-btn-danger ls-btn-sm" onClick={() => setDeleteId(c.id)}><i className="fas fa-trash-alt" /></button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {showForm && <CourseForm item={editItem} onClose={() => setShowForm(false)} onSaved={() => { setShowForm(false); load() }} />}
      <ConfirmModal open={!!deleteId} onClose={() => setDeleteId(null)} onConfirm={async () => {
        try { await api.delete(`/courses/${deleteId}/`); toast.success('Course deleted'); setDeleteId(null); load() }
        catch { toast.error('Cannot delete — may have linked batches') }
      }} title="Delete Course" message="Delete this course? This cannot be undone." danger />
    </div>
  )
}

// Replace your existing CourseForm with this updated version:

function CourseForm({ item, onClose, onSaved }) {
  const [form, setForm] = useState({
    title: item?.title || '',
    course_name: item?.course_name || '',
    course_type: item?.course_type || '',
    duration: item?.duration || '',
    total_hours: item?.total_hours ?? '',
    fee: item?.fee || ''
  })
  const [file, setFile] = useState(null)
  const [saving, setSaving] = useState(false) 
  const [courseTypes, setCourseTypes] = useState([]) // ← Add this
  const [loadingTypes, setLoadingTypes] = useState(false)  // ← Add this

  // ← Add this useEffect to fetch course types
  useEffect(() => {
    setLoadingTypes(true)
    api.get('/admin/course-types/')
      .then(r => {
        const types = r.data || []
        // Filter only active course types
        const activeTypes = types.filter(t => t.is_active)
        setCourseTypes(activeTypes)
      })
      .catch(err => {
        console.error('Failed to load course types:', err)
        toast.error('Could not load course types')
      })
      .finally(() => setLoadingTypes(false))
  }, [])

  const save = async e => {
    e.preventDefault(); setSaving(true)
    try {
      const fd = new FormData()
      fd.append('course_name', form.course_name)
      fd.append('title', form.title.trim())
      if (form.course_type) fd.append('course_type', form.course_type)
      fd.append('duration', form.duration)
      fd.append('total_hours', form.total_hours)
      if (form.fee) fd.append('fee', form.fee)
      if (file) fd.append('course_logsheet', file)
      if (item) { await api.patch(`/courses/${item.id}/`, fd); toast.success('Course updated!') }
      else { await api.post('/courses/', fd); toast.success('Course added!') }
      onSaved()
    } catch (err) {
      const d = err.response?.data || {}
      toast.error(d.title?.[0] || d.total_hours?.[0] || d.duration?.[0] || d.course_name?.[0] || d.detail || 'Save failed')
    } finally { setSaving(false) }
  }

  return (
    <Modal open onClose={onClose} title={item ? 'Edit Course' : 'Add Course'} size="sm">
      <form onSubmit={save}>
        <FG label="Title">
          <Inp value={form.title} maxLength={150} onChange={e => setForm(p => ({ ...p, title: e.target.value }))} placeholder="e.g. Hardware & Networking" />
        </FG>
        <FG label="Course Name" required>
          <Inp value={form.course_name} onChange={e => setForm(p => ({ ...p, course_name: e.target.value }))} placeholder="e.g. Python Programming" required />
        </FG>

        {/* ── DYNAMIC COURSE TYPE DROPDOWN ── */}
        <FG label="Course Type" required>
          {loadingTypes ? (
            <div style={{ padding: '10px', textAlign: 'center' }}>
              <i className="fas fa-spinner fa-spin" /> Loading types...
            </div>
          ) : courseTypes.length === 0 ? (
            <div className="ls-alert-warning">
              <i className="fas fa-exclamation-triangle" style={{ marginRight: 8 }} />
              No active course types found. Please add them in Admin → Course Types first.
            </div>
          ) : (
            <Sel
              value={form.course_type}
              onChange={e => setForm(p => ({ ...p, course_type: e.target.value }))}
              required
            >
              <option value="" disabled>Select type</option>
              {(courseTypes || []).map(type => (
  <option key={type.id || type.value} value={type.value}>
    {type.name}
  </option>
))}
            </Sel>
          )}
          {courseTypes.length > 0 && (
            <span className="ls-hint">
              <i className="fas fa-info-circle" style={{ marginRight: 4 }} />
              Showing {courseTypes.length} active course type(s)
            </span>
          )}
        </FG>

        <FG label="Course Fee (₹)">
          <Inp
            type="number"
            value={form.fee}
            onChange={e => setForm(p => ({ ...p, fee: e.target.value }))}
            placeholder="e.g. 15000"
          />
        </FG>

        <FG label="Course Duration" required hint="Examples: 2 months, 45 days">
          <Inp
            value={form.duration}
            onChange={e => setForm(p => ({ ...p, duration: e.target.value }))}
            placeholder="e.g. 2 months"
            required
          />
        </FG>

        <FG label="Total Hours">
          <Inp type="number" aria-label="Total Hours" min="1" max="99999999" step="1" value={form.total_hours}
            onChange={e => setForm(p => ({ ...p, total_hours: e.target.value }))} placeholder="e.g. 120" />
        </FG>

        <FG label={`Logsheet PDF${!item ? ' *' : ''}`} hint="Only PDF, max 10MB">
          <Inp type="file" accept=".pdf" onChange={e => setFile(e.target.files[0])} required={!item} />
        </FG>

        <hr className="ls-divider" />
        <div style={{ display: 'flex', justifyContent: 'center', gap: 12 }}>
          <button type="submit" className="ls-btn ls-btn-primary" disabled={saving || loadingTypes}>
            <i className={`fas ${saving ? 'fa-spinner fa-spin' : 'fa-plus'}`} />
            {saving ? 'Saving...' : item ? 'Update Course' : 'Add Course'}
          </button>
          <button type="button" className="ls-btn ls-btn-ghost" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  )
}

export function BatchesList({ staffView = false }) {
  const { user } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialBranch = searchParams.get('branch') || ''
  const [data, setData] = useState([])
  const [loading, setLoading] = useState(true)
  const [showForm, setShowForm] = useState(false)
  const [editItem, setEditItem] = useState(null)
  const [deleteId, setDeleteId] = useState(null)
  const [search, setSearch] = useState('')
  const [branchFilter, setBranchFilter] = useState(initialBranch)
  const [batchFilter, setBatchFilter] = useState('')
  const [courseFilter, setCourseFilter] = useState('')
  const [trainerFilter, setTrainerFilter] = useState('')

  // Determine user role
  const isAdmin = user?.user_type === 'admin'
  const isCounselor = user?.designation === 'counselor'

  // Permissions
  const showActions = !staffView && (isAdmin || isCounselor)
  const canAdd = !staffView && (isAdmin || isCounselor)

  const load = () => {
    setLoading(true);
    api.get('/batches/').then(r => {
      const batches = r.data.results || r.data || []
      // Transform the data to ensure we have the display fields
      const transformed = batches.map(batch => ({
        ...batch,
        // Map course_name to display string
        course_name_display: batch.course_name_display ||
          (batch.course_name?.title) ||
          batch.course_name?.name ||
          batch.course_name ||
          '—',
        // Map faculty to display name
        faculty_name: batch.faculty_name ||
          (batch.faculty?.first_name ? `${batch.faculty.first_name} ${batch.faculty.last_name || ''}`.trim() : null) ||
          batch.faculty?.username ||
          '—',
        // Ensure branch is available
        branch: batch.branch || '—'
      }))
      setData(transformed)
    }).finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [])

  useEffect(() => {
    setBranchFilter(searchParams.get('branch') || '')
  }, [searchParams])

  const updateBranchFilter = (branch) => {
    setBranchFilter(branch)
    const next = new URLSearchParams(searchParams)
    if (branch) next.set('branch', branch)
    else next.delete('branch')
    setSearchParams(next, { replace: true })
  }

  // Get unique branches for filter
  const branches = [...new Set(data.map(b => b.branch).filter(b => b && b !== '—'))]

  // Filter batches based on search and branch
  const batchOptions = [...new Set(data.map(b => getBatchDisplayName(b)).filter(Boolean))].sort()
  const courseOptions = [...new Set(data.map(b => b.course_name_display).filter(Boolean))].sort()
  const trainerOptions = [...new Set(data.map(b => b.faculty_name).filter(Boolean))].sort()

  const filteredData = data.filter(batch => {
    const searchLower = search.toLowerCase()
    const matchesSearch = search === '' || (
      getBatchDisplayName(batch).toLowerCase().includes(searchLower) ||
      batch.course_name_display?.toLowerCase().includes(searchLower) ||
      batch.faculty_name?.toLowerCase().includes(searchLower) ||
      batch.branch?.toLowerCase().includes(searchLower) ||
      batch.batch_timing?.toLowerCase().includes(searchLower) ||
      batch.course_type?.toLowerCase().includes(searchLower)
    )
    const matchesBranch = !branchFilter || batch.branch === branchFilter
    const matchesBatch = !batchFilter || getBatchDisplayName(batch) === batchFilter
    const matchesCourse = !courseFilter || batch.course_name_display === courseFilter
    const matchesTrainer = !trainerFilter || batch.faculty_name === trainerFilter
    return matchesSearch && matchesBranch && matchesBatch && matchesCourse && matchesTrainer
  })

  const clearAllFilters = () => {
    setSearch('')
    updateBranchFilter('')
    setBatchFilter('')
    setCourseFilter('')
    setTrainerFilter('')
  }

  return (
    <div className="ls-root">
      <Styles />
      <PH title="👥 Batches" sub="Manage course batches"
        btn={canAdd && <button className="ls-btn ls-btn-primary" onClick={() => { setEditItem(null); setShowForm(true) }}><i className="fas fa-plus" />Create Batch</button>} />

      {/* Branch Filter */}
      {branches.length > 0 && (
        <div style={{ marginBottom: 16, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>

          {branches.map(branch => (
            <button
              key={branch}
              className={`ls-btn ls-btn-sm ${branchFilter === branch ? 'ls-btn-primary' : 'ls-btn-ghost'}`}
              onClick={() => updateBranchFilter(branch)}
            >
              {branch}
            </button>
          ))}
        </div>
      )}

      <div className="ls-card">
        <SH title="All Batches" count={filteredData.length} actions={
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <input
              className="ls-input"
              style={{ width: 200 }}
              placeholder="Search batches..."
              value={search}
              onChange={e => setSearch(e.target.value)}
            />
            <select className="ls-select" style={{ width: 150 }} value={branchFilter} onChange={e => updateBranchFilter(e.target.value)}>
              <option value="">All Branches</option>
              {branches.map(branch => <option key={branch} value={branch}>{branch}</option>)}
            </select>
            <Sel searchLabel="Search batches" style={{ width: 150 }} value={batchFilter} onChange={e => setBatchFilter(e.target.value)}>
              <option value="">All Batches</option>
              {batchOptions.map(batch => <option key={batch} value={batch}>{batch}</option>)}
            </Sel>
            <Sel searchLabel="Search courses" style={{ width: 160 }} value={courseFilter} onChange={e => setCourseFilter(e.target.value)}>
              <option value="">All Courses</option>
              {courseOptions.map(course => <option key={course} value={course}>{course}</option>)}
            </Sel>
            <select className="ls-select" style={{ width: 170 }} value={trainerFilter} onChange={e => setTrainerFilter(e.target.value)}>
              <option value="">All Trainers</option>
              {trainerOptions.map(trainer => <option key={trainer} value={trainer}>{trainer}</option>)}
            </select>
            <button className="ls-btn ls-btn-ghost ls-btn-sm" onClick={clearAllFilters}><i className="fas fa-times" /> Clear</button>
            <button className="ls-btn ls-btn-ghost ls-btn-icon" onClick={load} title="Refresh">
              <i className="fas fa-sync-alt" />
            </button>
          </div>
        } />
        {loading ? <Spin /> : filteredData.length === 0 ? (
          <div className="ls-empty">
            <div className="ls-empty-icon"><i className="fas fa-users" /></div>
            <p style={{ fontFamily: "'Playfair Display'", fontSize: 16, margin: '0 0 16px' }}>
              {search || branchFilter ? `No batches found matching your filters.` : "No batches found."}
            </p>
            {canAdd && <button className="ls-btn ls-btn-primary" onClick={() => setShowForm(true)}><i className="fas fa-plus" />Create Batch</button>}
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="ls-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Batch</th>
                  <th>Type</th>
                  <th>Course</th>
                  <th>Fee</th>
                  <th>Faculty</th>
                  <th>Start</th>
                  <th>End</th>
                  <th>Timing</th>
                  <th>Branch</th>
                  <th>Logsheet</th>
                  {showActions && <th>Actions</th>}
                </tr>
              </thead>
              <tbody>
                {filteredData.map((b, i) => (
                  <tr key={b.id}>
                    <td style={{ color: T.slate, fontSize: 12 }}>{i + 1}</td>
                    <td><Badge text={getBatchDisplayName(b)} variant="primary" /></td>
                    <td>{b.course_type ? <Badge text={b.course_type} variant="info" /> : '—'}</td>
                    <td style={{ fontWeight: 500, fontSize: 13 }}>{b.course_name_display}</td>
                    <td style={{ fontSize: 13, fontWeight: 600, color: T.sage }}>
                      {b.course_fee ? `₹${Number(b.course_fee).toLocaleString('en-IN')}` : '—'}
                    </td>
                    <td style={{ fontSize: 13 }}>{b.faculty_name}</td>
                    <td style={{ fontSize: 12 }}>{b.start_date}</td>
                    <td style={{ fontSize: 12 }}>{b.end_date}</td>
                    <td style={{ fontSize: 11, color: T.slate, maxWidth: 140 }}>{b.batch_timing}</td>
                    <td><Badge text={b.branch} variant="info" /></td>
                    <td style={{ textAlign: 'center' }}>
                      {(b.course_logsheet_url || b.course_logsheet)
  ? <a
      href={b.course_logsheet_url || b.course_logsheet}
      target="_blank"
      rel="noreferrer"
      className="ls-btn ls-btn-danger ls-btn-sm"
    >
      <i className="fas fa-file-pdf" /> View
    </a>
  : <span style={{ color: T.slateLight, fontSize: 12 }}>—</span>}
                    </td>
                    {showActions && (
                      <td style={{ textAlign: 'center' }}>
                        <div style={{ display: 'flex', gap: 5, justifyContent: 'center' }}>
                          <button
                            className="ls-btn ls-btn-ghost ls-btn-sm"
                            onClick={() => { setEditItem(b); setShowForm(true) }}
                            title="Edit Batch"
                          >
                            <i className="fas fa-edit" /> Edit
                          </button>
                          <button
                            className="ls-btn ls-btn-danger ls-btn-sm"
                            onClick={() => setDeleteId(b.id)}
                            title="Delete Batch"
                          >
                            <i className="fas fa-trash-alt" /> Remove
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Batch Form */}
      {canAdd && showForm && (
        <BatchForm
          item={editItem}
          counselorBranch={isCounselor ? user?.branch : null}
          onClose={() => setShowForm(false)}
          onSaved={() => { setShowForm(false); load() }}
        />
      )}

      {/* Delete Confirmation */}
      {showActions && (
        <ConfirmModal
          open={!!deleteId}
          onClose={() => setDeleteId(null)}
          onConfirm={async () => {
            try {
              await api.delete(`/batches/${deleteId}/`);
              toast.success('Batch deleted');
              setDeleteId(null);
              load()
            } catch {
              toast.error('Delete failed')
            }
          }}
          title="Delete Batch"
          message="This will also delete all associated sessions and assignments. Cannot be undone!"
          danger
        />
      )}
    </div>
  )
}


function BatchForm({ item, counselorBranch, onClose, onSaved }) {
  const isEdit = !!item
  const [form, setForm] = useState({
    batch_number: item?.batch_number || '',
    course_type: item?.course_type || '',
    course_name: item?.course_name || '',
    faculty: item?.faculty || '',
    start_date: item?.start_date || '',
    end_date: item?.end_date || '',
    branch: counselorBranch || item?.branch || '',
    batch_timing: item?.batch_timing || '',
  })
  const [logsheetFile, setLogsheetFile] = useState(null)
  const [courses, setCourses] = useState([])
  const [emps, setEmps] = useState([])
  const [courseTypes, setCourseTypes] = useState([])
  const [saving, setSaving] = useState(false)
  const [courseLogsheetUrl, setCourseLogsheetUrl] = useState(
  item?.course_logsheet_url || item?.course_logsheet || null
)
  const [courseFee, setCourseFee] = useState(null)   // ← ADD THIS
  const [durationError, setDurationError] = useState('')
  const [trainerIds, setTrainerIds] = useState(() => {
    const ids = item?.trainer_ids || item?.trainers?.map(t => t.id) || (item?.faculty ? [item.faculty] : [])
    return ids.map(String)
  })
  const [trainerSchedules, setTrainerSchedules] = useState({})
  const f = (k, v) => setForm(p => ({ ...p, [k]: v }))

  useEffect(() => {
    api.get('/courses/').then(r => {
  const list = r.data.results || r.data
  setCourses(list)
  if (isEdit && item?.course_name) {
    const sel = list.find(c => String(c.id) === String(item.course_name))
    if (sel?.course_logsheet) setCourseLogsheetUrl(sel.course_logsheet)
    if (sel?.fee) setCourseFee(sel.fee)
  }
})

api.get('/course-types/')
  .then(r => setCourseTypes(r.data.results || r.data || []))
  .catch(() => setCourseTypes([]))

const url = counselorBranch ? `/employees/?branch=${counselorBranch}` : '/employees/'
api.get(url).then(r => setEmps(r.data.results || r.data))
  }, [counselorBranch])


  const handleBranchChange = async (branch) => {
    f('branch', branch)
    if (!isEdit && branch) {
      try { const r = await api.get(`/generate/batch-number/?branch=${branch}`); f('batch_number', r.data.batch_number) } catch { }
    }
  }

  useEffect(() => {
    if (!isEdit && counselorBranch && !form.batch_number) {
      api.get(`/generate/batch-number/?branch=${counselorBranch}`).then(r => f('batch_number', r.data.batch_number)).catch(() => { })
    }
  }, [])

  const handleCourseChange = (courseId) => {
    f('course_name', courseId)
    const sel = courses.find(c => String(c.id) === String(courseId))
    setCourseLogsheetUrl(sel?.course_logsheet || null)
    setCourseFee(sel?.fee || null)   // ← ADD THIS
    setLogsheetFile(null)
  }

  useEffect(() => {
    if (!form.course_name || !form.start_date) {
      setDurationError('')
      if (!form.start_date && form.end_date) {
        setForm(p => ({ ...p, end_date: '' }))
      }
      return
    }

    const sel = courses.find(c => String(c.id) === String(form.course_name))
    if (!sel) return

    const { endDate, error } = calculateBatchEndDate(sel.duration, form.start_date)
    setDurationError(error)
    setForm(p => (p.end_date === endDate ? p : { ...p, end_date: endDate }))
  }, [form.course_name, form.start_date, courses])

  useEffect(() => {
    trainerIds.forEach(id => {
      if (!id || trainerSchedules[id]) return
      api.get(`/trainer-batches/${id}/`)
        .then(r => setTrainerSchedules(p => ({ ...p, [id]: r.data.results || r.data || [] })))
        .catch(() => setTrainerSchedules(p => ({ ...p, [id]: [] })))
    })
  }, [trainerIds, trainerSchedules])

  const toggleTrainer = (id) => {
    const value = String(id)
    setTrainerIds(prev => prev.includes(value) ? prev.filter(x => x !== value) : [...prev, value])
    setForm(prev => ({ ...prev, faculty: prev.faculty || value }))
  }

  const save = async e => {
    e.preventDefault(); setSaving(true)
    try {
      if (!form.end_date || durationError) {
        toast.error(durationError || 'Select a course and start date to calculate the end date')
        return
      }
      if (trainerIds.length === 0) {
        toast.error('Select at least one trainer')
        return
      }
      const fd = new FormData()
      Object.entries({ ...form, faculty: trainerIds[0] }).forEach(([k, v]) => { if (v) fd.append(k, v) })
      trainerIds.forEach(id => fd.append('trainer_ids', id))
      if (logsheetFile) {
  fd.append('course_logsheet', logsheetFile)
  fd.append('logsheet_file', logsheetFile)
}
      if (isEdit) { await api.patch(`/batches/${item.id}/`, fd); toast.success('Batch updated!') }
      else { const r = await api.post('/batches/create/', fd); toast.success(r.data.message || 'Batch created!') }
      onSaved()
    } catch (err) {
      const d = err.response?.data || {}
      toast.error(d.error || d.detail || Object.values(d)[0]?.[0] || 'Save failed')
    } finally { setSaving(false) }
  }

  const timings = [
    'Morning (10:00 AM - 11:00 AM)',
    'Morning (11:00 AM - 12:00 PM)',
    'Afternoon (12:00 PM - 1:00 PM)',
    'Afternoon (1:00 PM - 2:00 PM)',
    'Evening (3:00 PM - 4:00 PM)',
    'Evening (4:00 PM - 5:00 PM)',
    'Evening (5:00 PM - 6:00 PM)',
    'Evening (6:00 PM - 7:00 PM)',
    'Saturday (10:00 AM - 2:00 PM)',
    'Saturday (3:00 PM - 5:00 PM)',
    'Sunday (10:00 AM - 2:00 PM)',
  ]

  return (
    <Modal open onClose={onClose} title={isEdit ? 'Edit Batch' : 'Create Batch'}>
      {counselorBranch && (
        <div className="ls-alert-info" style={{ marginBottom: 18 }}>
          <i className="fas fa-info-circle" style={{ marginRight: 8 }} />
          Creating batch for <strong>{counselorBranch}</strong> branch
        </div>
      )}
      <form onSubmit={save}>
        <div className="ls-row-grid-2">
          <div>
            <FG label="Batch ID" required hint="Auto-generated based on branch">
              <div style={{ display: 'flex', gap: 8 }}>
                <Inp value={form.batch_number} readOnly onChange={e => f('batch_number', e.target.value)} placeholder="Auto-generated" required style={{ flex: 1 }} />
              </div>
            </FG>
            <FG label="Course Type" required>
              <Sel value={form.course_type} onChange={e => f('course_type', e.target.value)} required>
  <option value="" disabled>Select type</option>
 {(courseTypes || []).map(type => (
  <option key={type.id || type.value} value={type.value}>
    {type.name}
  </option>
))}
</Sel>
            </FG>
            <FG label="Course" required>
              <Sel integrated value={form.course_name} onChange={e => handleCourseChange(e.target.value)} required>
                <option value="" disabled>Select course</option>
                {courses.map(c => <option key={c.id} value={c.id}>{c.course_name}</option>)}
              </Sel>
            </FG>

            {/* ── Course Fee Display ─────────────────────────────────── */}
            {!counselorBranch && courseFee && (
              <div style={{
                background: '#fef5e4',
                borderRadius: 10,
                padding: '10px 14px',
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                marginBottom: 16,
                border: '1px solid rgba(244,169,64,0.3)'
              }}>
                <i className="fas fa-indian-rupee-sign" style={{ color: T.amber, fontSize: 16 }} />
                <div>
                  <div style={{ fontSize: 11, color: T.slate, fontWeight: 500 }}>COURSE FEE</div>
                  <div style={{ fontSize: 15, fontWeight: 700, color: '#8a5a00' }}>
                    ₹{Number(courseFee).toLocaleString('en-IN')}
                  </div>
                </div>
              </div>
            )}
            {/* ─────────────────────────────────────────────────────────── */}

            {/* Logsheet */}
            <FG label="Course Logsheet">
              {courseLogsheetUrl && !logsheetFile ? (
                <div style={{ background: '#e8f8f0', borderRadius: 10, padding: '10px 14px', display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                  <i className="fas fa-file-pdf" style={{ color: T.sage, fontSize: 16 }} />
                  <span style={{ flex: 1, fontSize: 13, fontWeight: 600, color: '#1a6b3e' }}>Logsheet loaded from course ✅</span>
                  <a href={courseLogsheetUrl} target="_blank" rel="noreferrer" className="ls-btn ls-btn-teal ls-btn-sm">View</a>
                </div>
              ) : logsheetFile ? (
                <div style={{ background: '#e4f2fd', borderRadius: 10, padding: '10px 14px', display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                  <i className="fas fa-file-pdf" style={{ color: '#1260a0', fontSize: 16 }} />
                  <span style={{ flex: 1, fontSize: 13, fontWeight: 600, color: '#1260a0' }}>{logsheetFile.name}</span>
                  <button type="button" className="ls-btn ls-btn-ghost ls-btn-sm" onClick={() => setLogsheetFile(null)}><i className="fas fa-times" /></button>
                </div>
              ) : null}
              {courseLogsheetUrl && !logsheetFile ? (
                <button type="button" className="ls-btn ls-btn-ghost ls-btn-sm" onClick={() => document.getElementById('ls-override').click()}>
                  <i className="fas fa-upload" /> Upload different PDF
                </button>
              ) : null}
              <input id="ls-override" type="file" accept=".pdf"
                style={{ display: courseLogsheetUrl && !logsheetFile ? 'none' : 'block', marginTop: 8 }}
                className="ls-input"
                onChange={e => { if (e.target.files[0]) setLogsheetFile(e.target.files[0]); e.target.value = '' }} />
            </FG>

            <FG label="Trainers / Mentors" required>
              <div style={{ display: 'grid', gap: 10, maxHeight: 260, overflowY: 'auto' }}>
                {emps.filter(e => ['trainer', 'mentor'].includes(e.designation?.toLowerCase())).map(e => {
                  const checked = trainerIds.includes(String(e.id))
                  const schedules = trainerSchedules[String(e.id)] || []
                  return (
                    <label key={e.id} style={{ display: 'block', padding: 12, border: `1px solid ${checked ? T.amber : 'rgba(255,255,255,.12)'}`, borderRadius: 8, background: checked ? 'rgba(244,169,64,.12)' : 'rgba(255,255,255,.04)', cursor: 'pointer' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <input type="checkbox" checked={checked} onChange={() => toggleTrainer(e.id)} style={{ width: 16, height: 16, accentColor: T.amber }} />
                        <strong>{e.first_name} {e.last_name}</strong>
                        <span style={{ color: T.slate, fontSize: 12 }}>{e.designation}</span>
                      </div>
                      {checked && (
                        <div style={{ marginTop: 8, paddingLeft: 26, color: T.slate, fontSize: 12 }}>
                          {schedules.length === 0 ? 'No existing batches found.' : schedules.slice(0, 4).map(b => (
                            <div key={b.id}>{getBatchDisplayName(b)} - {b.batch_timing}</div>
                          ))}
                        </div>
                      )}
                    </label>
                  )
                })}
              </div>
              {counselorBranch && <span className="ls-hint">Showing trainers from {counselorBranch} branch only</span>}
            </FG>

            <FG label="Primary Faculty" required>
              <Sel value={form.faculty} onChange={e => f('faculty', e.target.value)} required>
                <option value="" disabled>Select faculty</option>
                {emps.filter(e => ['trainer', 'mentor'].includes(e.designation)).map(e => (
                  <option key={e.id} value={e.id}>{e.first_name} {e.last_name} — {e.designation}</option>
                ))}
              </Sel>
              {counselorBranch && <span className="ls-hint">Showing faculty from {counselorBranch} branch only</span>}
            </FG>
          </div>

          <div>
            <FG label="Start Date" required><Inp type="date" value={form.start_date} onChange={e => f('start_date', e.target.value)} required /></FG>
            <FG label="End Date" required hint="Calculated from selected course duration">
              <Inp type="date" value={form.end_date} readOnly required />
              {durationError && <span className="ls-hint" style={{ color: T.rose }}>{durationError}</span>}
            </FG>
            <FG label="Branch" required>
              {counselorBranch
                ? <><Inp value={counselorBranch} readOnly /><span className="ls-hint">Restricted to your branch</span></>
                : <Sel value={form.branch} onChange={e => handleBranchChange(e.target.value)} required>
                  <option value="" disabled>Select branch</option>
                  <option value="100ft">100 Feet</option>
                  <option value="hopes">Hopes</option>
                  <option value="kuniyamuthur">Kuniyamuthur</option>
                </Sel>}
            </FG>
            <FG label="Batch Timing" required>
              <Sel value={form.batch_timing} onChange={e => f('batch_timing', e.target.value)} required>
                <option value="" disabled>Select timing</option>
                {timings.map(t => <option key={t} value={t}>{t}</option>)}
              </Sel>
            </FG>
          </div>
        </div>

        <hr className="ls-divider" />
        <div style={{ display: 'flex', justifyContent: 'center', gap: 12 }}>
          <button type="submit" className="ls-btn ls-btn-primary" disabled={saving}>
            <i className={`fas ${saving ? 'fa-spinner fa-spin' : 'fa-plus'}`} />
            {saving ? 'Saving...' : isEdit ? 'Update Batch' : 'Create Batch'}
          </button>
          <button type="button" className="ls-btn ls-btn-ghost" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  )
}


// ══════════════════════════════════════════════════════════════════════════════
// ADMIN COURSE TYPES — manage dynamic course types
// Route: /admin/course-types
// ══════════════════════════════════════════════════════════════════════════════
export function AdminCourseTypes() {
  const [types, setTypes] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [newName, setNewName] = useState('')
  const [deleteId, setDeleteId] = useState(null)

  const load = () => {
    setLoading(true)
    api.get('/admin/course-types/')
      .then(r => setTypes(r.data || []))
      .catch(() => toast.error('Failed to load course types'))
      .finally(() => setLoading(false))
  }

  useEffect(() => { load() }, [])

  const handleAdd = async (e) => {
    e.preventDefault()
    if (!newName.trim()) return toast.error('Enter a course type name')
    setSaving(true)
    try {
      await api.post('/admin/course-types/', { name: newName.trim() })
      toast.success(`"${newName}" added!`)
      setNewName('')
      load()
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to add')
    } finally { setSaving(false) }
  }

  const handleToggle = async (ct) => {
    try {
      await api.patch(`/admin/course-types/${ct.id}/`, { is_active: !ct.is_active })
      toast.success(ct.is_active ? 'Deactivated' : 'Activated')
      load()
    } catch { toast.error('Failed to update') }
  }

  const handleDelete = async (id) => {
    try {
      await api.delete(`/admin/course-types/${id}/`)
      toast.success('Deleted')
      setDeleteId(null)
      load()
    } catch { toast.error('Failed to delete') }
  }

  const active = types.filter(t => t.is_active)
  const inactive = types.filter(t => !t.is_active)

  return (
    <div className="ls-root">
      <Styles />
      <PH title="🏷️ Course Types" sub="Manage course types that appear in dropdowns" />

      {/* Stats */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(180px,1fr))', gap: 16, marginBottom: 24 }}>
        {[
          { label: 'Total Types', value: types.length, icon: 'fa-tags', bg: 'rgba(46,196,182,.1)', color: '#2ec4b6' },
          { label: 'Active', value: active.length, icon: 'fa-check-circle', bg: 'rgba(76,175,129,.1)', color: '#4caf81' },
          { label: 'Inactive', value: inactive.length, icon: 'fa-eye-slash', bg: 'rgba(244,169,64,.1)', color: '#f4a940' },
        ].map(s => (
          <div key={s.label} style={{
            background: '#fff', borderRadius: 16, padding: 20,
            display: 'flex', alignItems: 'center', gap: 14,
            border: '1px solid rgba(15,27,45,0.08)', boxShadow: '0 4px 24px rgba(15,27,45,0.08)'
          }}>
            <div style={{
              width: 48, height: 48, borderRadius: 14, background: s.bg, color: s.color,
              display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 20
            }}>
              <i className={`fas ${s.icon}`} />
            </div>
            <div>
              <div style={{ fontSize: 26, fontWeight: 700, color: '#0f1b2d' }}>{s.value}</div>
              <div style={{ fontSize: 13, color: '#8099b3' }}>{s.label}</div>
            </div>
          </div>
        ))}
      </div>

      {/* Add New Type */}
      <div style={{
        background: '#fff', borderRadius: 16, border: '1px solid rgba(15,27,45,0.08)',
        boxShadow: '0 4px 24px rgba(15,27,45,0.08)', marginBottom: 24, overflow: 'hidden'
      }}>
        <div style={{
          padding: '16px 22px', borderBottom: '1px solid rgba(15,27,45,0.08)',
          fontFamily: "'Playfair Display'", fontSize: 17, fontWeight: 600
        }}>
          ➕ Add New Course Type
        </div>
        <form onSubmit={handleAdd} style={{ padding: '20px 22px', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          <input
            className="ls-input"
            style={{ flex: 1, minWidth: 220 }}
            value={newName}
            onChange={e => setNewName(e.target.value)}
            placeholder="e.g. Artificial Intelligence, Networking..."
          />
          <button type="submit" className="ls-btn ls-btn-primary" disabled={saving}>
            <i className={`fas ${saving ? 'fa-spinner fa-spin' : 'fa-plus'}`} />
            {saving ? 'Adding…' : 'Add Type'}
          </button>
        </form>
        <div style={{ padding: '0 22px 16px', fontSize: 12, color: '#8099b3' }}>
          <i className="fas fa-info-circle" style={{ marginRight: 6 }} />
          The slug (value) is auto-generated from the name. It will appear in all "Course Type" dropdowns instantly.
        </div>
      </div>

      {/* Types Table */}
      <div style={{
        background: '#fff', borderRadius: 16, border: '1px solid rgba(15,27,45,0.08)',
        boxShadow: '0 4px 24px rgba(15,27,45,0.08)', overflow: 'hidden'
      }}>
        <div style={{
          padding: '16px 22px', borderBottom: '1px solid rgba(15,27,45,0.08)',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center'
        }}>
          <span style={{ fontFamily: "'Playfair Display'", fontSize: 17, fontWeight: 600 }}>
            All Course Types <span style={{ color: '#8099b3', fontWeight: 400, fontSize: 14 }}>({types.length})</span>
          </span>
        </div>

        {loading ? (
          <div style={{ padding: 60, textAlign: 'center' }}>
            <div className="ls-spin" />
          </div>
        ) : types.length === 0 ? (
          <div style={{ padding: 60, textAlign: 'center', color: '#8099b3' }}>
            <i className="fas fa-tags" style={{ fontSize: 48, opacity: 0.2, display: 'block', marginBottom: 16 }} />
            No course types yet. Add one above.
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="ls-table">
              <thead>
                <tr>
                  <th style={{ width: 40 }}>#</th>
                  <th>Name</th>
                  <th>Slug / Value</th>
                  <th>Created</th>
                  <th style={{ width: 100 }}>Status</th>
                  <th style={{ width: 160 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {types.map((ct, idx) => (
                  <tr key={ct.id}>
                    <td style={{ color: '#8099b3', fontSize: 12 }}>{idx + 1}</td>
                    <td style={{ fontWeight: 600, fontSize: 14 }}>{ct.name}</td>
                    <td>
                      <code style={{
                        background: '#f0f3f7', padding: '3px 8px', borderRadius: 6,
                        fontSize: 12, color: '#1a2e4a'
                      }}>{ct.value}</code>
                    </td>
                    <td style={{ fontSize: 12, color: '#8099b3' }}>
                      {ct.created_at ? new Date(ct.created_at).toLocaleDateString('en-IN') : '—'}
                    </td>
                    <td>
                      <span style={{
                        background: ct.is_active ? '#e8f8f0' : '#f0f3f7',
                        color: ct.is_active ? '#4caf81' : '#8099b3',
                        padding: '3px 10px', borderRadius: 20, fontSize: 11, fontWeight: 600
                      }}>
                        {ct.is_active ? '✓ Active' : '⏸ Inactive'}
                      </span>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button
                          className="ls-btn ls-btn-sm"
                          onClick={() => handleToggle(ct)}
                          style={{
                            background: ct.is_active ? '#fef5e4' : '#e8f8f0',
                            color: ct.is_active ? '#f4a940' : '#4caf81',
                            border: 'none', padding: '5px 10px'
                          }}
                          title={ct.is_active ? 'Deactivate' : 'Activate'}
                        >
                          <i className={`fas ${ct.is_active ? 'fa-toggle-on' : 'fa-toggle-off'}`} />
                          {ct.is_active ? ' On' : ' Off'}
                        </button>
                        <button
                          className="ls-btn ls-btn-sm ls-btn-danger"
                          onClick={() => setDeleteId(ct.id)}
                          title="Delete"
                        >
                          <i className="fas fa-trash-alt" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Delete Confirm Modal */}
      {deleteId && (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.45)', zIndex: 1000,
          display: 'flex', alignItems: 'center', justifyContent: 'center'
        }}
          onClick={e => e.target === e.currentTarget && setDeleteId(null)}>
          <div style={{
            background: '#fff', borderRadius: 16, padding: 32, maxWidth: 420, width: '90%',
            textAlign: 'center', boxShadow: '0 20px 60px rgba(0,0,0,0.2)'
          }}>
            <div style={{
              width: 64, height: 64, borderRadius: '50%', background: '#fdeaec',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              margin: '0 auto 16px', fontSize: 28, color: '#e84855'
            }}>
              <i className="fas fa-exclamation-triangle" />
            </div>
            <h5 style={{ margin: '0 0 8px', fontFamily: "'Playfair Display'" }}>Delete Course Type?</h5>
            <p style={{ color: '#8099b3', fontSize: 13, margin: '0 0 24px' }}>
              This cannot be undone. Existing courses with this type won't be affected.
            </p>
            <div style={{ display: 'flex', gap: 12, justifyContent: 'center' }}>
              <button className="ls-btn ls-btn-ghost" onClick={() => setDeleteId(null)}>Cancel</button>
              <button className="ls-btn ls-btn-danger" onClick={() => handleDelete(deleteId)}>
                <i className="fas fa-trash-alt" /> Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
