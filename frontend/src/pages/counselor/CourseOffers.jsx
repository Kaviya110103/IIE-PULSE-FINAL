import { useEffect, useState } from 'react'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { getApiErrorMessage } from '../../api/client'
import logo from '../../assets/iie-offer-logo.png'
import './course-offers.css'

const emptyForm = { course_name: '', description: '' }

export default function CourseOffers() {
  const [offers, setOffers] = useState([])
  const [form, setForm] = useState(emptyForm)
  const [editingId, setEditingId] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)

  const load = async () => {
    try {
      const response = await api.get('/course-offers/?mine=1')
      setOffers(response.data.results || response.data || [])
    } catch (error) { toast.error(getApiErrorMessage(error) || 'Could not load course offers') }
    finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])

  const reset = () => { setForm(emptyForm); setEditingId(null) }
  const save = async event => {
    event.preventDefault()
    setSaving(true)
    try {
      if (editingId) await api.patch(`/course-offers/${editingId}/`, form)
      else await api.post('/course-offers/', form)
      toast.success(editingId ? 'Course offer updated' : 'Course offer published')
      reset()
      await load()
    } catch (error) { toast.error(getApiErrorMessage(error) || 'Could not save course offer') }
    finally { setSaving(false) }
  }
  const remove = async offer => {
    if (!window.confirm(`Delete ${offer.course_name}?`)) return
    try {
      await api.delete(`/course-offers/${offer.id}/`)
      if (editingId === offer.id) reset()
      setOffers(current => current.filter(item => item.id !== offer.id))
      toast.success('Course offer deleted')
    } catch (error) { toast.error(getApiErrorMessage(error) || 'Could not delete course offer') }
  }

  return <main className="course-offers-page">
    <header className="course-offers-head"><h1>Course Offers</h1><span>{offers.length} published</span></header>
    <div className="course-offers-layout">
      <form className="course-offers-form" onSubmit={save}>
        <h2>{editingId ? 'Edit offer' : 'New offer'}</h2>
        <label>Course name<input required maxLength={60} value={form.course_name} onChange={event => setForm({ ...form, course_name: event.target.value })} /></label>
        <label>Description<textarea required minLength={10} maxLength={140} rows={5} value={form.description} onChange={event => setForm({ ...form, description: event.target.value })} /></label>
        <div className="course-offers-actions"><button type="submit" disabled={saving}><Plus size={17} />{saving ? 'Saving...' : editingId ? 'Save changes' : 'Publish offer'}</button>{editingId && <button type="button" className="is-secondary" onClick={reset}>Cancel</button>}</div>
      </form>
      <div className="course-offers-preview" aria-label="Poster preview"><img src={logo} alt="IIE" /><small>IIE PULSE · COURSE OFFER</small><h2>{form.course_name || 'Course name'}</h2><p>{form.description || 'Your course description will appear here.'}</p><span>Learn. Grow. Succeed.</span></div>
    </div>
    <section className="course-offers-list"><h2>Published offers</h2>{loading ? <p>Loading offers...</p> : offers.length ? <div className="course-offers-rows">{offers.map(offer => <article key={offer.id}><div><h3>{offer.course_name}</h3><p>{offer.description}</p></div><div className="course-offers-row-actions"><button title="Edit offer" aria-label={`Edit ${offer.course_name}`} onClick={() => { setEditingId(offer.id); setForm({ course_name: offer.course_name, description: offer.description }); window.scrollTo({ top: 0, behavior: 'smooth' }) }}><Pencil size={17} /></button><button title="Delete offer" aria-label={`Delete ${offer.course_name}`} onClick={() => remove(offer)}><Trash2 size={17} /></button></div></article>)}</div> : <p>No offers published yet.</p>}</section>
  </main>
}
