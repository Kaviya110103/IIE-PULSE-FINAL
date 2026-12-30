import { useEffect, useState } from 'react'
import { CalendarClock, PauseCircle, Search, MapPin, CalendarDays, Clock3, PlayCircle, ArrowRight } from 'lucide-react'
import api from '../../api/client'
import './hold-batches.css'

const dateLabel = value => value ? new Date(value.length === 10 ? `${value}T00:00:00` : value).toLocaleDateString('en-GB', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '—'

export default function HoldBatches() {
  const [kind, setKind] = useState('hold')
  const [search, setSearch] = useState('')
  const [includeHistory, setIncludeHistory] = useState(false)
  const [records, setRecords] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    const timer = setTimeout(async () => {
      try {
        const response = await api.get('/admin/student-pauses/', { signal: controller.signal, params: { kind, search: search.trim(), include_reactivated: includeHistory ? '1' : '0' } })
        setRecords(response.data.results)
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure.response?.data?.error || 'Could not load student records.')
      } finally { if (!controller.signal.aborted) setLoading(false) }
    }, 200)
    return () => { clearTimeout(timer); controller.abort() }
  }, [kind, search, includeHistory])

  return <div className="hold-batches-page">
    <header className="hold-page-heading">
      <div className="hold-heading-identity"><div className="hold-heading-mark"><PauseCircle size={22} /></div><div><span className="hold-page-eyebrow">STUDENT STATUS</span><h2>Hold Batches</h2></div></div>
      <dl className="hold-board-summary"><div><dt>Records</dt><dd>{loading ? '—' : records.length}</dd></div><div><dt>Scheduled</dt><dd>{loading ? '—' : records.filter(record => record.is_scheduled).length}</dd></div><div><dt>Reactivated</dt><dd>{loading ? '—' : records.filter(record => !record.is_active).length}</dd></div></dl>
    </header>
    <div className="hold-page-toolbar">
      <div className="hold-page-tabs" role="tablist" aria-label="Student status">
        {[['hold', 'Hold', PauseCircle], ['long_leave', 'Long Leave', CalendarClock]].map(([value, label, Icon]) => <button key={value}
          type="button" role="tab" aria-selected={kind === value} aria-controls="hold-records" id={`hold-tab-${value}`}
          className={kind === value ? 'selected' : ''} onClick={() => setKind(value)}><Icon size={16} />{label}</button>)}
      </div>
      <label className="hold-search"><Search size={16} /><input type="search" aria-label="Search held or leave students" placeholder="Search student, batch, trainer..." value={search} onChange={event => setSearch(event.target.value)} /></label>
      <label className="hold-history"><input type="checkbox" checked={includeHistory} onChange={event => setIncludeHistory(event.target.checked)} />Include reactivated</label>
    </div>
    <div id="hold-records" role="tabpanel" aria-labelledby={`hold-tab-${kind}`}>
      {loading ? <div className="hold-empty" role="status">Loading records...</div> : error ? <div className="hold-empty hold-error" role="alert">{error}</div> : !records.length ? <div className="hold-empty">{search ? 'No matching students.' : kind === 'hold' ? 'No students on Hold.' : 'No students on Long Leave.'}</div> : <div className="hold-record-grid">
        {records.map(record => <article key={record.id} className={`hold-student-record ${record.kind === 'long_leave' ? 'leave-record' : ''} ${!record.is_active ? 'reactivated-record' : ''}`}>
          <header className="hold-student-header">
            <div className="hold-student-avatar" aria-hidden="true">{record.student_name?.split(/\s+/).filter(Boolean).slice(0, 2).map(part => part[0]).join('').toUpperCase() || 'S'}</div>
            <div className="hold-student-identity"><h3>{record.student_name}</h3><span>{record.student_code}</span></div>
            <div className="hold-record-tags"><span className="hold-branch"><MapPin size={12} />{record.branch}</span><span className="hold-record-state">{!record.is_active ? <PlayCircle size={13} /> : record.kind === 'hold' ? <PauseCircle size={13} /> : <CalendarClock size={13} />}{!record.is_active ? 'Reactivated' : record.is_scheduled ? 'Scheduled' : record.kind === 'hold' ? 'Hold' : 'Long Leave'}</span></div>
          </header>
          <div className="hold-record-details">
            <dl className="hold-course"><div><dt>Batch</dt><dd>{record.batch_name || '—'}</dd></div><div><dt>Course</dt><dd>{record.course_name || '—'}</dd></div></dl>
            <dl className="hold-trainer"><div><dt>Trainer</dt><dd>{record.trainer_name || 'Not recorded'}</dd></div><div><dt>Recorded on</dt><dd>{dateLabel(record.created_at)}</dd></div></dl>
            <div className="hold-schedule">
              <span className="hold-schedule-label"><CalendarDays size={14} />{record.kind === 'hold' ? 'Hold period' : 'Leave period'}{record.kind === 'long_leave' && <span className="hold-duration">{record.duration_days} days</span>}</span>
              <div className="hold-period">
                <div><span>From</span><strong>{dateLabel(record.start_date)}</strong></div>
                {(record.reactivated_at || record.kind === 'long_leave') && <>
                  <ArrowRight size={16} aria-hidden="true" />
                  <div><span>{record.reactivated_at ? 'Reactivated' : 'Through'}</span><strong>{dateLabel(record.reactivated_at || record.end_date)}</strong></div>
                </>}
              </div>
              {record.kind === 'long_leave' && record.reactivated_at && <span className="hold-original-end">Planned through {dateLabel(record.end_date)}</span>}
            </div>
          </div>
          <footer className="hold-reason"><span>{record.kind === 'hold' ? 'Hold reason' : 'Leave reason'}</span><p>{record.reason?.trim() || 'Not provided'}</p>{record.is_scheduled && record.is_active && <span className="hold-scheduled-note"><Clock3 size={13} />Upcoming</span>}</footer>
        </article>)}
      </div>}
    </div>
  </div>
}
