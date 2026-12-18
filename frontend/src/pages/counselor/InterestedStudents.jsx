import { useEffect, useMemo, useState } from 'react'
import { Phone, RefreshCw, Search } from 'lucide-react'
import api from '../../api/client'
import './interested-students.css'

export default function InterestedStudents() {
  const [students, setStudents] = useState([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      const response = await api.get('/counselor/interested-students/')
      setStudents(response.data.results || [])
    } catch {
      setError('Could not load interested students. Please try again.')
    } finally { setLoading(false) }
  }

  useEffect(() => { load() }, [])
  const visible = useMemo(() => students.filter(item =>
    `${item.name} ${item.mobile || ''} ${item.email || ''} ${item.area_of_interest || ''} ${item.source || ''}`
      .toLowerCase().includes(search.trim().toLowerCase())
  ), [students, search])

  return <main className="interested-students">
    <header className="interested-students-head">
      <div><h1>Interested Students</h1><p>Call requests and course offer interest</p></div>
      <button type="button" className="interested-refresh" title="Refresh requests" aria-label="Refresh requests" onClick={load}><RefreshCw size={18} /></button>
    </header>
    <div className="interested-tools">
      <label className="interested-search"><Search size={17} /><input value={search} onChange={event => setSearch(event.target.value)} placeholder="Search name, phone, email or interest" aria-label="Search interested students" /></label>
      <span>{visible.length} request{visible.length === 1 ? '' : 's'}</span>
    </div>
    {error ? <p role="alert" className="interested-state">{error}</p> : loading ? <p className="interested-state">Loading requests...</p> : visible.length === 0 ? <p className="interested-state">No interest requests found.</p> :
      <div className="interested-table-scroll"><table className="interested-table">
        <thead><tr><th>Candidate</th><th>Mobile</th><th>Branch</th><th>Interest</th><th>Source</th><th>Requested</th><th>Action</th></tr></thead>
        <tbody>{visible.map(item => <tr key={item.id}>
          <td><strong>{item.name}</strong><small>{item.email || 'No email provided'}</small></td>
          <td>{item.mobile || '-'}</td><td>{item.branch || '-'}</td><td>{item.area_of_interest || '-'}</td>
          <td>{item.source === 'course_offer' ? 'Course offer' : 'Call request'}</td><td>{item.requested_at ? new Date(item.requested_at).toLocaleString('en-IN') : '-'}</td>
          <td>{item.mobile ? <a className="interested-call" href={`tel:${item.mobile}`}><Phone size={15} /> Call</a> : '-'}</td>
        </tr>)}</tbody>
      </table></div>}
  </main>
}
