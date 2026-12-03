import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import api from '../../api/client'
import './EmployeeProfile.css'

const editableFields = [
  ['first_name', 'First name', 'text'], ['last_name', 'Last name', 'text'],
  ['mobile_no', 'Mobile number', 'tel'], ['date_of_birth', 'Date of birth', 'date'],
  ['gender', 'Gender', 'select'], ['address', 'Address', 'text'],
]
const professionalFields = [['email', 'Email'], ['staff_id', 'Staff ID'], ['designation', 'Role'], ['branch', 'Branch']]

export default function EmployeeProfile() {
  const [profile, setProfile] = useState(null)
  const [draft, setDraft] = useState({})
  const [signature, setSignature] = useState(null)
  const [photo, setPhoto] = useState(null)
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.get('/employees/me/').then(({ data }) => { setProfile(data); setDraft(data) }).catch(() => toast.error('Unable to load profile'))
  }, [])

  const cancel = () => { setDraft(profile); setSignature(null); setPhoto(null); setEditing(false) }
  const save = async event => {
    event.preventDefault()
    setSaving(true)
    try {
      const body = new FormData()
      editableFields.forEach(([key]) => body.append(key, draft[key] ?? ''))
      if (photo) body.append('photo', photo)
      if (signature) body.append('signature', signature)
      const { data } = await api.patch('/employees/me/', body)
      setProfile(data); setDraft(data); setEditing(false); setSignature(null); setPhoto(null)
      toast.success('Profile updated')
    } catch (error) { toast.error(error.response?.data?.error || 'Could not update profile') }
    finally { setSaving(false) }
  }

  if (!profile) return <div className="ep-loading" role="status">Loading profile...</div>
  const fullName = [profile.first_name, profile.last_name].filter(Boolean).join(' ')
  const initials = [profile.first_name?.[0], profile.last_name?.[0]].filter(Boolean).join('').toUpperCase()

  return <main className="ep-page">
    <header className="ep-heading">
      <div><h1>My Profile</h1><p>Personal and professional information</p></div>
      {!editing && <button type="button" className="ep-button ep-primary" onClick={() => setEditing(true)}><i className="fas fa-edit" /> Edit Profile</button>}
    </header>
    <div className="ep-identity">
      <div className="ep-avatar">{profile.photo ? <img src={profile.photo} alt="" /> : initials || 'E'}</div>
      <div><h2>{fullName}</h2><div className="ep-meta"><span><i className="fas fa-id-badge" /> {profile.staff_id}</span><span><i className="fas fa-briefcase" /> {profile.designation}</span><span><i className="fas fa-building" /> {profile.branch}</span></div></div>
    </div>
    <form onSubmit={save}>
      <section className="ep-section">
        <div className="ep-section-heading"><i className="fas fa-user" /><div><h2>Personal Details</h2><p>Contact and identity information</p></div></div>
        <div className="ep-grid">{editableFields.map(([key, label, type]) => <label className="ep-field" key={key}><span>{label}</span>
          {editing ? type === 'select' ? <select value={draft[key] || ''} onChange={e => setDraft(prev => ({ ...prev, [key]: e.target.value }))}><option value="">Select gender</option>{['Male', 'Female', 'Other'].map(value => <option key={value} value={value}>{value}</option>)}</select> : <input type={type} value={draft[key] ?? ''} onChange={e => setDraft(prev => ({ ...prev, [key]: e.target.value }))} /> : <strong>{profile[key] || 'Not provided'}</strong>}
        </label>)}</div>
        {editing && <label className="ep-upload"><i className="fas fa-camera" /><span><strong>Profile photo</strong><small>{photo?.name || 'Choose an image'}</small></span><input type="file" accept="image/*" onChange={e => setPhoto(e.target.files[0])} /></label>}
      </section>
      <section className="ep-section">
        <div className="ep-section-heading"><i className="fas fa-briefcase" /><div><h2>Professional Details</h2><p>Institute records</p></div></div>
        <div className="ep-grid">{professionalFields.map(([key, label]) => <div className="ep-field" key={key}><span>{label}</span><strong>{profile[key] || 'Not provided'}</strong></div>)}</div>
      </section>
      <section className="ep-section">
        <div className="ep-section-heading"><i className="fas fa-signature" /><div><h2>Digital Signature</h2><p>Used on student course completion certificates</p></div></div>
        <div className="ep-signature"><div className="ep-signature-preview">{profile.signature ? <img src={profile.signature} alt="Current digital signature" /> : <span>No signature uploaded</span>}</div>
          {editing && <label className="ep-upload"><i className="fas fa-upload" /><span><strong>{profile.signature ? 'Replace signature' : 'Upload signature'}</strong><small>{signature?.name || 'PNG or JPG, up to 2 MB'}</small></span><input type="file" accept="image/png,image/jpeg,image/webp" onChange={e => setSignature(e.target.files[0])} /></label>}
        </div>
        <p className="ep-note">Please provide your digital signature. It will appear on your students' course completion certificates.</p>
      </section>
      {editing && <div className="ep-actions"><button type="button" className="ep-button ep-secondary" disabled={saving} onClick={cancel}>Cancel</button><button type="submit" className="ep-button ep-primary" disabled={saving}><i className={`fas ${saving ? 'fa-spinner fa-spin' : 'fa-save'}`} /> {saving ? 'Saving...' : 'Save Changes'}</button></div>}
    </form>
  </main>
}
