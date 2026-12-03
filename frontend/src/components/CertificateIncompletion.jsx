import { useEffect, useState } from 'react'
import api from '../api/client'
import toast from 'react-hot-toast'
import './CertificateIncompletion.css'

export async function loadCertificateIncompletion() {
  const reports = []
  let next = '/certificate-incompletion/'
  while (next) {
    const { data } = await api.get(next)
    reports.push(...(Array.isArray(data) ? data : data.results || []))
    next = Array.isArray(data) ? null : data.next
  }
  return reports
}

export const hasCertificateReply = report => Boolean(String(report?.reply || '').trim())
export const isCertificateReportResolved = report => Boolean(report?.certificate_generated_at) || report?.status === 'resolved'
export function latestCertificateReport(reports, studentId) {
  return reports.filter(report => !isCertificateReportResolved(report) && String(report.completed_student_id) === String(studentId))
    .sort((a, b) => (Date.parse(b.reported_at) || 0) - (Date.parse(a.reported_at) || 0) || Number(b.id) - Number(a.id))[0]
}

const dateLabel = value => value ? new Date(value).toLocaleString('en-IN') : '-'
export function CertificateIncompletionTable({ reports, onGenerate, onReply, generationBlocked = false }) {
  return <div className="certificate-incompletion">
    {!reports.length ? <p className="incompletion-empty">No incompletion reports found.</p> :
      <div className="incompletion-scroll"><table className="incompletion-table">
        <thead><tr><th>Student</th><th>Course</th><th>Admin notes</th><th>Counsellor reply</th><th>Status</th><th>Action</th></tr></thead>
        <tbody>{reports.map(report => <tr key={report.id}>
          <td><strong>{report.student_name || '-'}</strong><small>{report.student_id || '-'}</small></td>
          <td>{report.course_name || '-'}</td>
          <td className="incompletion-note">{report.comment}<small>Reported {dateLabel(report.reported_at)}</small></td>
          <td className="incompletion-note">{report.reply || 'Awaiting reply'}<small>{report.counselor_name || 'Counsellor unassigned'}{report.replied_at ? ` | ${dateLabel(report.replied_at)}` : ''}</small></td>
          <td>{report.certificate_generated_at || report.status === 'resolved' ? 'Certificate issued' : hasCertificateReply(report) ? 'Replied' : 'Awaiting reply'}</td>
          <td>{onGenerate ? <button className="incompletion-button" disabled={generationBlocked || reports.some(item => String(item.completed_student_id) === String(report.completed_student_id) && !hasCertificateReply(item))} title={generationBlocked ? 'Refresh reports before generating certificates' : 'Counsellor replies and all three verification checks required'} onClick={() => onGenerate(report)}><i className="fas fa-certificate" /> Generate Certificate</button> :
            <button className="incompletion-button" disabled={hasCertificateReply(report) || isCertificateReportResolved(report)} onClick={() => onReply(report)}><i className="fas fa-reply" /> {hasCertificateReply(report) ? 'Reply sent' : 'Reply'}</button>}</td>
        </tr>)}</tbody>
      </table></div>}
  </div>
}

export default function CounselorIncompletion() {
  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [selected, setSelected] = useState(null)
  const [reply, setReply] = useState('')
  const [saving, setSaving] = useState(false)
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('all')
  const refresh = async () => {
    setLoading(true)
    setError(false)
    try { setReports(await loadCertificateIncompletion()) }
    catch { setError(true) }
    finally { setLoading(false) }
  }
  useEffect(() => { refresh() }, [])
  const submit = async event => {
    event.preventDefault()
    if (!reply.trim() || saving || hasCertificateReply(selected) || isCertificateReportResolved(selected)) return
    setSaving(true)
    try {
      await api.post(`/certificate-incompletion/${selected.id}/reply/`, { reply: reply.trim() })
      setSelected(null)
      toast.success('Reply sent to admin')
      await refresh()
    } catch (err) { toast.error(err.response?.data?.error || err.response?.data?.detail || 'Could not send reply. Please try again.') }
    finally { setSaving(false) }
  }
  const filtered = reports.filter(report => !isCertificateReportResolved(report) &&
    [report.student_name, report.student_id, report.course_name, report.comment, report.reply].some(value => String(value || '').toLowerCase().includes(search.toLowerCase())) &&
    (status === 'all' || hasCertificateReply(report) === (status === 'replied')))
  return <section className="certificate-incompletion incompletion-page">
    <header className="incompletion-header"><h2>Incompletion</h2><button className="incompletion-button" onClick={refresh} disabled={loading || saving}><i className="fas fa-sync-alt" /> Refresh</button></header>
    <div className="incompletion-filters"><input aria-label="Search reports" placeholder="Search students, courses or notes" value={search} onChange={event => setSearch(event.target.value)} /><select aria-label="Reply status" value={status} onChange={event => setStatus(event.target.value)}><option value="all">All reports</option><option value="pending">Awaiting reply</option><option value="replied">Replied</option></select></div>
    {loading ? <p role="status">Loading reports...</p> : error ? <p role="alert">Reports could not be loaded. Please retry using Refresh.</p> : <CertificateIncompletionTable reports={filtered} onReply={report => { setSelected(report); setReply(report.reply || '') }} />}
    {selected && <form className="incompletion-reply" onSubmit={submit}>
      <h3>Reply: {selected.student_name}</h3>
      <p className="incompletion-note">{selected.comment}</p>
      <label htmlFor="certificate-reply">Reply</label>
      <textarea id="certificate-reply" autoFocus required rows={5} value={reply} disabled={saving} onChange={event => setReply(event.target.value)} />
      <div className="incompletion-header"><button type="button" className="incompletion-button" disabled={saving} onClick={() => setSelected(null)}>Cancel</button><button className="incompletion-button" disabled={saving || !reply.trim()}><i className="fas fa-paper-plane" /> {saving ? 'Sending...' : 'Send reply'}</button></div>
    </form>}
  </section>
}
