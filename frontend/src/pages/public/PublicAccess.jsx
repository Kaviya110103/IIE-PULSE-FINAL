import { useEffect, useState } from 'react'
import RegistrationConsent from '../../components/RegistrationConsent'
import { useLocation, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { CheckCircle2, ChevronLeft, ChevronRight, FileCheck2, LogIn, MapPin, Sparkles, UserPlus, Zap, LockKeyhole, Trophy, RotateCcw } from 'lucide-react'
import api, { getApiErrorMessage } from '../../api/client'
import { useAuth } from '../../context/AuthContext'
import { StudentPageHeader, StudentSectionHeader, StudentStyles } from '../student/StudentPages'
import logo from '../../assets/IIE.png'
import heroStudents from '../../assets/hero-students.png'
import './practice-skillset.css'
import './public-overview.css'

const branchOptions = [
  { value: '100ft', label: '100FT' },
  { value: 'hopes', label: 'Hopes' },
  { value: 'kuniyamuthur', label: 'Kuniyamuthur' },
]

const sourceOptions = ['Google', 'Facebook', 'Instagram', 'LinkedIn', 'Friends', 'Others']
const practiceLockMessage = 'You can continue practicing after 12 hours, or join IIE for unlimited access.'
const practiceTimeLeft = (unlockAt, now) => {
  const seconds = Math.max(0, Math.ceil((new Date(unlockAt).getTime() - now) / 1000))
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${hours}h ${String(minutes).padStart(2, '0')}m ${String(seconds % 60).padStart(2, '0')}s`
}
const practiceEnergyPercent = (unlockAt, now) => {
  const remaining = new Date(unlockAt).getTime() - now
  return Number.isFinite(remaining) ? Math.max(0, Math.min(100, (1 - remaining / (12 * 60 * 60 * 1000)) * 100)) : 0
}

const accessStyles = `
  .public-access { min-height: 100vh; background: #f4f7fb; color: #10213a; font-family: 'Public Sans', Arial, sans-serif; }
  .public-nav { height: 68px; display: flex; align-items: center; justify-content: space-between; padding: 0 clamp(20px, 5vw, 76px); background: #fff; border-bottom: 1px solid #dfe7f1; }
  .public-nav-actions { display: flex; align-items: center; gap: 9px; }
  .public-brand { display: inline-flex; align-items: center; gap: 10px; min-width: 0; }
  .public-brand img { width: 42px; height: 42px; object-fit: contain; border-radius: 8px; background: #fff; }
  .public-brand strong { display: block; font-family: Georgia, serif; font-size: 19px; color: #10213a; }
  .public-brand span { display: block; margin-top: 1px; color: #617089; font-size: 11px; }
  .public-nav-action, .public-button { border: 0; border-radius: 7px; font: inherit; font-weight: 700; cursor: pointer; transition: .18s ease; }
  .public-nav-action { min-height: 36px; padding: 0 14px; color: #fff; background: #5523d2; font-size: 13px; }
  .public-nav-action:hover { background: #4218ae; }
  .public-hero { min-height: calc(100vh - 68px); display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(350px, .95fr); gap: clamp(28px, 6vw, 94px); align-items: center; max-width: 1280px; margin: 0 auto; padding: clamp(48px, 7vw, 94px) clamp(20px, 5vw, 76px); }
  .public-kicker { display: inline-flex; align-items: center; gap: 7px; color: #9a6419; background: #fff0d7; border-radius: 999px; padding: 7px 11px; font-size: 12px; font-weight: 800; }
  .public-hero h1 { max-width: 690px; margin: 18px 0 14px; font-family: Georgia, serif; font-size: clamp(39px, 5vw, 64px); line-height: 1.04; color: #10213a; }
  .public-hero p { max-width: 600px; margin: 0; color: #5f6f87; font-size: 17px; line-height: 1.65; }
  .public-hero-actions { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 28px; }
  .public-button { min-height: 44px; display: inline-flex; align-items: center; justify-content: center; gap: 8px; padding: 0 18px; background: #5523d2; color: #fff; font-size: 14px; }
  .public-button:hover { background: #4218ae; transform: translateY(-1px); box-shadow: 0 8px 18px rgba(85,35,210,.24); }
  .public-button.secondary { color: #253b5b; background: #fff; border: 1px solid #cdd9e8; }
  .public-button.secondary:hover { background: #f7faff; box-shadow: none; }
  .public-hero-visual { position: relative; min-height: 500px; display: grid; align-content: end; padding: 26px; background: #10213a; border-radius: 8px; overflow: hidden; box-shadow: 0 24px 58px rgba(16,33,58,.22); }
  .public-hero-visual::before { content: ''; position: absolute; top: 0; right: 0; width: 58%; height: 100%; background: #183153; }
  .public-hero-photo { position: absolute; inset: 0 0 auto auto; width: 78%; height: 61%; object-fit: cover; object-position: center; opacity: .9; }
  .public-hero-photo-mask { position: absolute; inset: 0 0 auto auto; width: 78%; height: 61%; border-left: 5px solid #f4a940; border-bottom: 5px solid #f4a940; }
  .public-location { position: relative; z-index: 1; display: inline-flex; align-items: center; gap: 7px; width: max-content; max-width: 100%; padding: 7px 10px; background: #f4a940; color: #10213a; border-radius: 5px; font-size: 12px; font-weight: 800; }
  .public-highlight { position: relative; z-index: 1; width: min(100%, 390px); margin-top: 18px; padding: 24px; background: #fff; color: #10213a; border-radius: 7px; box-shadow: 0 12px 28px rgba(0,0,0,.16); }
  .public-highlight h2 { margin: 0 0 8px; font-family: Georgia, serif; font-size: 25px; }
  .public-highlight p { color: #60708a; font-size: 13px; line-height: 1.6; }
  .public-checks { display: grid; gap: 11px; margin-top: 18px; }
  .public-check { display: flex; align-items: center; gap: 9px; font-size: 12.5px; color: #344863; }
  .public-check svg { flex: 0 0 auto; color: #5523d2; }
  .public-steps { display: flex; flex-wrap: wrap; gap: 18px; margin-top: 34px; color: #53657e; font-size: 12px; font-weight: 700; }
  .public-step { display: inline-flex; align-items: center; gap: 8px; }
  .public-step b { display: grid; place-items: center; width: 23px; height: 23px; border: 1px solid #b8c7d9; border-radius: 50%; color: #5523d2; font-size: 11px; }
  .public-register { min-height: 100vh; padding: 34px 20px 54px; background: #f4f7fb; }
  .public-register-shell { width: min(100%, 900px); margin: 0 auto; }
  .public-register-top { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 20px; }
  .public-register-card { background: #fff; border: 1px solid #dfe7f1; border-radius: 8px; overflow: hidden; box-shadow: 0 16px 42px rgba(32,54,84,.08); }
  .public-register-heading { padding: 26px 30px; background: #10213a; color: #fff; }
  .public-register-heading h1 { margin: 0 0 7px; font-family: Georgia, serif; font-size: 29px; }
  .public-register-heading p { margin: 0; color: rgba(255,255,255,.7); font-size: 13px; }
  .public-form { padding: 28px 30px 32px; }
  .public-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
  .public-field { min-width: 0; }
  .public-field.full { grid-column: 1 / -1; }
  .public-field label { display: block; margin: 0 0 6px; color: #263d5e; font-size: 13px; font-weight: 800; }
  .public-field input, .public-field select { width: 100%; height: 43px; padding: 0 12px; border: 1px solid #cfdbe9; border-radius: 6px; outline: none; color: #152a47; background: #fff; font: inherit; font-size: 14px; }
  .public-field input:focus, .public-field select:focus { border-color: #5523d2; box-shadow: 0 0 0 3px rgba(85,35,210,.12); }
  .public-location-hint { margin: 6px 0 0; color: #617089; font-size: 12px; line-height: 1.4; }
  .public-portal { min-height: 100vh; background: #f4f7fb; color: #10213a; font-family: 'Public Sans', Arial, sans-serif; }
  .public-portal-main { width: min(100% - 40px, 1160px); margin: 0 auto; padding: 30px 0 54px; }
  .public-portal-nav { display: flex; gap: 8px; overflow-x: auto; padding: 14px 0 20px; }
  .public-portal-nav button { flex: 0 0 auto; display: inline-flex; align-items: center; gap: 7px; min-height: 38px; padding: 0 13px; border: 1px solid #d7e1ec; border-radius: 7px; background: #fff; color: #405573; font: inherit; font-size: 13px; font-weight: 700; cursor: pointer; }
  .public-portal-nav button.is-active { background: #5523d2; border-color: #5523d2; color: #fff; }
  .public-portal-hero { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(260px, .8fr); gap: 22px; padding: 30px; background: #10213a; color: #fff; border-radius: 8px; }
  .public-portal-kicker { margin: 0; color: #fcd17a; font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: .08em; }
  .public-portal-hero h1 { margin: 9px 0; font: 700 34px/1.15 Georgia, serif; }
  .public-portal-hero p { margin: 0; max-width: 580px; color: rgba(255,255,255,.72); font-size: 14px; line-height: 1.7; }
  .public-portal-status { align-self: center; padding: 18px; border: 1px solid rgba(255,255,255,.17); border-radius: 7px; background: rgba(255,255,255,.06); }
  .public-portal-status b { display: block; margin-bottom: 7px; font-size: 15px; }.public-portal-status span { color: rgba(255,255,255,.7); font-size: 13px; line-height: 1.55; }
  .public-portal-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; margin-top: 20px; }
  .public-portal-card { min-width: 0; padding: 20px; background: #fff; border: 1px solid #dfe7f1; border-radius: 8px; }.public-portal-card h2 { margin: 0 0 8px; font: 700 20px/1.25 Georgia, serif; }.public-portal-card p { margin: 0; color: #617089; font-size: 13px; line-height: 1.6; }
  .public-portal-count { margin-top: 14px; color: #5523d2; font-size: 28px; font-weight: 800; }
  .public-portal-list { display: grid; gap: 10px; margin-top: 16px; }.public-portal-list-item { padding: 13px 14px; border: 1px solid #e1e8f1; border-radius: 7px; background: #fff; }.public-portal-list-item b { display: block; color: #1e3555; font-size: 14px; }.public-portal-list-item span { display: block; margin-top: 4px; color: #687991; font-size: 12px; }
  .public-gallery-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 14px; margin-top: 16px; }.public-gallery-grid img { width: 100%; aspect-ratio: 1.35; object-fit: cover; border-radius: 7px; background: #e9eff6; }
  .public-feature-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(320px, .9fr); gap: 16px; margin-top: 20px; }.public-proud-slide { position: relative; min-height: 254px; overflow: hidden; padding: 28px; border: 1px solid #dfe7f1; border-radius: 8px; background: #fff; }.public-proud-kicker { display: inline-flex; padding: 6px 10px; border-radius: 999px; background: #eee7ff; color: #5523d2; font-size: 12px; font-weight: 800; }.public-proud-slide h2 { margin: 18px 0 8px; max-width: 360px; font: 700 32px/1.1 Georgia, serif; color: #10213a; }.public-proud-slide h2 span { color: #5523d2; }.public-proud-slide p { max-width: 350px; margin: 0; color: #617089; font-size: 14px; line-height: 1.55; }.public-proud-note { margin-top: 14px !important; font-weight: 800; color: #5523d2 !important; }.public-proud-icon { position: absolute; right: 28px; bottom: 26px; display: grid; place-items: center; width: 76px; height: 76px; border-radius: 50%; background: #5523d2; color: #fff; font-size: 29px; }.public-live-news { overflow: hidden; padding: 0; }.public-live-news-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 17px 18px; border-bottom: 1px solid #e1e8f1; }.public-live-news-head h2 { margin: 0; font: 700 20px/1.2 Georgia, serif; }.public-news-story { min-height: 195px; padding: 18px; }.public-news-story-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; color: #657792; font-size: 12px; }.public-news-source { color: #5523d2; font-weight: 800; }.public-news-story h3 { display: -webkit-box; margin: 13px 0 8px; overflow: hidden; color: #1e3555; font-size: 16px; line-height: 1.35; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }.public-news-story p { display: -webkit-box; margin: 0; overflow: hidden; color: #617089; font-size: 13px; line-height: 1.55; -webkit-line-clamp: 3; -webkit-box-orient: vertical; }.public-news-controls { display: flex; gap: 7px; }.public-news-controls button { display: grid; place-items: center; width: 30px; height: 30px; padding: 0; border: 1px solid #d7e1ec; border-radius: 6px; background: #fff; color: #405573; cursor: pointer; }.public-news-read { display: inline-block; margin-top: 13px; color: #5523d2; font-size: 13px; font-weight: 800; text-decoration: none; }
  @media (max-width: 760px) { .public-portal-main { width: min(100% - 28px, 1160px); padding-top: 18px; }.public-portal-hero { grid-template-columns: 1fr; padding: 22px; }.public-portal-hero h1 { font-size: 29px; }.public-portal-grid, .public-feature-grid { grid-template-columns: 1fr; } }
  .public-form-foot { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-top: 26px; padding-top: 20px; border-top: 1px solid #e4ebf3; }
  .public-form-foot p { margin: 0; color: #5f6f87; font-size: 13px; }
  .public-form-foot button { min-width: 164px; }
  @media (max-width: 760px) { .public-hero { grid-template-columns: 1fr; padding-top: 52px; } .public-hero-visual { min-height: 430px; } .public-form, .public-register-heading { padding-left: 20px; padding-right: 20px; } .public-form-grid { grid-template-columns: 1fr; } .public-field.full { grid-column: auto; } .public-form-foot { align-items: stretch; flex-direction: column; } .public-form-foot button { width: 100%; } }
  @media (max-width: 500px) { .public-brand span { display: none; } .public-nav { padding: 0 16px; } .public-nav-action { padding: 0 10px; font-size: 12px; } .public-hero h1 { font-size: 38px; } }
`

function Brand() {
  return <div className="public-brand"><img src={logo} alt="IIE Pulse" /><div><strong>IIE Pulse</strong><span>Indra Institute of Education</span></div></div>
}

export function PublicLanding() {
  const navigate = useNavigate()
  return <div className="public-access">
    <style>{accessStyles}</style>
    <header className="public-nav">
      <Brand />
      <div className="public-nav-actions">
        <button type="button" className="public-button secondary" style={{ minHeight: 36, padding: '0 13px' }} onClick={() => navigate('/certificate')}><FileCheck2 size={15} /> Certificate</button>
        <button type="button" className="public-nav-action" onClick={() => navigate('/login')}>Existing user? Sign In</button>
      </div>
    </header>
    <main className="public-hero">
      <section>
        <div className="public-kicker"><Sparkles size={15} /> Indra Institute of Education</div>
        <h1>Start your learning journey with IIE Pulse.</h1>
        <p>Register your interest, choose your nearest branch, and our counselor will connect with you about the right program.</p>
        <div className="public-hero-actions">
          <button type="button" className="public-button" onClick={() => navigate('/register')}><UserPlus size={17} /> Register Now</button>
          <button type="button" className="public-button secondary" onClick={() => navigate('/login')}><LogIn size={17} /> Sign In</button>
          <button type="button" className="public-button secondary" onClick={() => navigate('/certificate')}><FileCheck2 size={17} /> Certificates</button>
        </div>
        <div className="public-steps"><span className="public-step"><b>1</b> Register</span><span className="public-step"><b>2</b> Select branch</span><span className="public-step"><b>3</b> Get connected</span></div>
      </section>
      <aside className="public-hero-visual">
        <img className="public-hero-photo" src={heroStudents} alt="IIE Pulse students learning together" />
        <div className="public-hero-photo-mask" />
        <div className="public-location"><MapPin size={15} /> Choose your nearest IIE branch</div>
        <div className="public-highlight">
          <h2>One registration. Clear next steps.</h2>
          <p>Your submitted details reach the counselor for your selected branch, so follow-up stays relevant and simple.</p>
          <div className="public-checks">
            <div className="public-check"><CheckCircle2 size={16} /> Select 100FT, Hopes, or Kuniyamuthur</div>
            <div className="public-check"><CheckCircle2 size={16} /> Tell us your area of interest</div>
            <div className="public-check"><CheckCircle2 size={16} /> Create your IIE Pulse login</div>
          </div>
        </div>
      </aside>
    </main>
  </div>
}

export function PublicCertificateLookup() {
  const navigate = useNavigate()
  const [studentId, setStudentId] = useState('')
  const [loading, setLoading] = useState(false)

  const showCertificate = async event => {
    event.preventDefault()
    const value = studentId.trim()
    if (!value) return toast.error('Enter your Student ID')
    setLoading(true)
    try {
      const response = await api.get(`/public/certificates/${encodeURIComponent(value)}/`, { responseType: 'blob' })
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }))
      window.open(url, '_blank', 'noopener,noreferrer')
      window.setTimeout(() => window.URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      let message = 'No generated certificate was found for this Student ID.'
      if (error.response?.data instanceof Blob) {
        try {
          const payload = JSON.parse(await error.response.data.text())
          message = payload.error || message
        } catch { /* Use the friendly fallback. */ }
      }
      toast.error(message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="public-access">
      <style>{accessStyles}</style>
      <header className="public-nav"><Brand /><div className="public-nav-actions"><button type="button" className="public-button secondary" style={{ minHeight: 36, padding: '0 13px' }} onClick={() => navigate('/')}>Home</button><button type="button" className="public-nav-action" onClick={() => navigate('/login')}>Sign In</button></div></header>
      <main className="public-register" style={{ display: 'grid', placeItems: 'center' }}>
        <section className="public-register-card" style={{ width: 'min(100%, 520px)' }}>
          <div className="public-register-heading"><h1>Certificate Verification</h1><p>Enter your Student ID to view a certificate published by IIE.</p></div>
          <form className="public-form" onSubmit={showCertificate}>
            <div className="public-field"><label htmlFor="certificate-student-id">Student ID</label><input id="certificate-student-id" value={studentId} onChange={event => setStudentId(event.target.value.toUpperCase())} placeholder="Example: IIE-100FT-STU183" autoComplete="off" /></div>
            <div className="public-form-foot"><p>Certificates are available after administrator approval.</p><button className="public-button" type="submit" disabled={loading}>{loading ? 'Opening...' : <><FileCheck2 size={17} /> View Certificate</>}</button></div>
          </form>
        </section>
      </main>
    </div>
  )
}

const readableDate = value => {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

const readableDateTime = value => {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' })
}

export function PublicUserPortal() {
  const { user } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [loading, setLoading] = useState(true)
  const [quizzes, setQuizzes] = useState([])
  const [news, setNews] = useState([])
  const [gallery, setGallery] = useState([])
  const [practiceProgress, setPracticeProgress] = useState(null)
  const [practiceLoading, setPracticeLoading] = useState(true)
  const [practiceError, setPracticeError] = useState(false)
  const [practiceNow, setPracticeNow] = useState(Date.now())
  const [newsIndex, setNewsIndex] = useState(0)

  useEffect(() => {
    let active = true
    const loadPublicContent = async () => {
      const [quizResult, newsResult, galleryResult] = await Promise.allSettled([
        api.get('/quiz/practice/', { params: user?.public_session ? { public_session: user.public_session } : {} }),
        api.get('/news/'),
        api.get('/gallery/'),
      ])
      if (!active) return
      if (quizResult.status === 'fulfilled') setQuizzes(quizResult.value.data?.results || quizResult.value.data || [])
      if (newsResult.status === 'fulfilled') setNews(newsResult.value.data?.results || newsResult.value.data || [])
      if (galleryResult.status === 'fulfilled') setGallery(galleryResult.value.data?.results || galleryResult.value.data || [])
      setLoading(false)
    }
    loadPublicContent()
    return () => { active = false }
  }, [user?.public_session])

  useEffect(() => {
    if (!['/public', '/public/', '/public/overview'].includes(location.pathname)) return undefined
    let active = true
    setPracticeLoading(true)
    setPracticeError(false)
    api.get('/quiz/practice/progress/', { params: user?.public_session ? { public_session: user.public_session } : {} })
      .then(response => { if (active) setPracticeProgress(response.data) })
      .catch(() => { if (active) { setPracticeProgress(null); setPracticeError(true) } })
      .finally(() => { if (active) setPracticeLoading(false) })
    return () => { active = false }
  }, [location.pathname, user?.public_session])

  useEffect(() => {
    if (!practiceProgress?.locked) return undefined
    const timer = window.setInterval(() => setPracticeNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [practiceProgress?.locked])

  useEffect(() => {
    if (news.length <= 1) return undefined
    const timer = window.setInterval(() => setNewsIndex(index => (index + 1) % news.length), 5500)
    return () => window.clearInterval(timer)
  }, [news.length])

  const name = user?.name || user?.username || 'Learner'
  const activeView = location.pathname.split('/').filter(Boolean).pop() || 'overview'
  const renderContent = () => {
    if (activeView === 'skillset') {
      return <PracticeSkillset quizzes={quizzes} loading={loading} />
    }
    if (activeView === 'news') {
      return <section className="public-portal-card public-portal-wide"><h2>Latest news</h2><p>Current learning and technology updates from IIE Pulse.</p>
        <div className="public-portal-list">{news.length ? news.slice(0, 12).map(item => <div className="public-portal-list-item" key={item.id || item.title}><b title={item.title}>{item.title || 'IIE Pulse update'}</b><span>{item.category || 'Technology'}{readableDate(item.published_at || item.created_at) ? ` · ${readableDate(item.published_at || item.created_at)}` : ''}</span></div>) : <div className="public-portal-list-item"><b>No news updates yet</b><span>New updates will appear here when available.</span></div>}</div>
      </section>
    }
    if (activeView === 'gallery') {
      return <section className="public-portal-card public-portal-wide"><h2>IIE Pulse gallery</h2><p>A look at the learning environment and institute activities.</p>
        <div className="public-gallery-grid">{gallery.length ? gallery.slice(0, 18).map(item => <img key={item.id || item.image} src={item.image} alt={item.title || 'IIE Pulse gallery'} />) : <div className="public-portal-list-item"><b>No gallery items yet</b><span>New gallery images will appear here.</span></div>}</div>
      </section>
    }
    if (activeView === 'contact') {
      return <section className="public-portal-card public-portal-wide"><h2>Contact IIE Pulse</h2><p>Our team will help you with course details, admission guidance, and your public registration.</p>
        <div className="public-portal-grid"><div className="public-portal-card"><h2>Call us</h2><p>+91 91597 79111</p></div><div className="public-portal-card"><h2>Visit a branch</h2><p>100FT, Hopes, or Kuniyamuthur</p></div><div className="public-portal-card"><h2>Your registration</h2><p>Your selected branch counselor will follow up with you.</p></div></div>
      </section>
    }
    const activeNews = news[newsIndex] || news[0]
    const answered = practiceProgress?.answered_count ?? ((practiceProgress?.correct_count || 0) + (practiceProgress?.wrong_count || 0))
    const accuracy = answered ? Math.round(100 * (practiceProgress?.correct_count || 0) / answered) : 0
    const overallProgress = Math.min(100, Math.max(0, practiceProgress?.overall_progress_percentage || 0))
    const locked = practiceProgress?.locked && new Date(practiceProgress.unlock_at).getTime() > practiceNow
    return <><StudentPageHeader title={`Welcome, ${name}`} sub="Your learning overview" />
      <section className="public-learning-overview" aria-label="Skillset practice overview">
        <div className="public-learning-head"><div><span className="public-learning-kicker">Practice Your Skillset</span><h2>{practiceLoading ? 'Loading your progress...' : practiceError ? 'Progress unavailable' : answered ? 'Keep building your skills' : 'Your practice starts here'}</h2><p>{practiceError ? 'Could not load your activity. Refresh to try again.' : answered ? 'Review what you have learned and continue from where you left off.' : 'Answer skillset questions and track what you learn along the way.'}</p></div><button type="button" className="public-learning-action" onClick={() => navigate('/public/skillset')} disabled={locked || loading || !quizzes.length}>{locked ? 'Practice paused' : practiceProgress?.started ? 'Continue practice' : 'Start practice'} <i className="fas fa-arrow-right" /></button></div>
        <div className="public-learning-metrics"><div><strong>{practiceProgress ? answered : '—'}</strong><span>Answered</span></div><div><strong>{practiceProgress?.correct_count ?? '—'}</strong><span>Correct</span></div><div><strong>{practiceProgress?.wrong_count ?? '—'}</strong><span>Wrong</span></div><div><strong>{practiceProgress ? `${accuracy}%` : '—'}</strong><span>Pass %</span></div></div>
        <div className="public-learning-accuracy"><div><strong>Questions attended</strong><span>{practiceProgress ? `${overallProgress}%` : '—'}</span></div><div className="public-learning-track" role="progressbar" aria-label="Questions attended" aria-valuenow={overallProgress} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${overallProgress}%` }} /></div></div>
        {practiceProgress?.recent_attempt && <div className="public-learning-recent"><div><strong>Recent attempt</strong><span>{readableDate(practiceProgress.recent_attempt.date)} · {practiceProgress.recent_attempt.answered_count} answered</span></div>{locked ? <div className="public-learning-recent-status" role="status"><strong>Practice locked</strong><span>Unlocks {readableDateTime(practiceProgress.unlock_at)} · {practiceTimeLeft(practiceProgress.unlock_at, practiceNow)} remaining</span></div> : <span className="public-learning-ready">Practice available now</span>}</div>}
      </section>
      <section className="public-learning-review"><div className="public-learning-section-head"><div><span className="public-learning-kicker">Your review</span><h2>Recent answers</h2></div>{answered > 5 && <button type="button" onClick={() => navigate('/public/skillset')}>View practice <i className="fas fa-arrow-right" /></button>}</div>
        {practiceLoading ? <p className="public-learning-empty">Loading your answers...</p> : practiceError ? <p className="public-learning-empty">Your review is temporarily unavailable. Refresh to try again.</p> : practiceProgress?.recent_answers?.length ? <div className="public-learning-answers">{practiceProgress.recent_answers.map((answer, index) => <article className={`public-learning-answer ${answer.is_correct ? 'is-correct' : 'is-wrong'}`} key={`${answer.question_text}-${index}`}><div className="public-learning-answer-top"><span>{answer.is_correct ? 'Correct' : answer.retry_correct ? 'Corrected on second chance' : 'Review this'}</span><i className={`fas ${answer.is_correct || answer.retry_correct ? 'fa-circle-check' : 'fa-circle-xmark'}`} /></div><h3>{answer.question_text}</h3><p>Your answer: <strong>{answer.selected_answer}. {answer.selected_text}</strong></p>{!answer.is_correct && <p>Correct answer: <strong>{answer.correct_answer}. {answer.correct_text}</strong></p>}{answer.explanation && <p className="public-learning-explanation">{answer.explanation}</p>}</article>)}</div> : <div className="public-learning-empty"><strong>No answers yet</strong><p>Your answered questions and explanations will appear here after you start practicing.</p></div>}
      </section>
      <div className="student-card student-live-news-card"><StudentSectionHeader title="📰 Live Technology News" count={news.length} actions={<button className="student-news-refresh" type="button" onClick={() => window.location.reload()}><i className="fas fa-sync-alt" /> Refresh</button>} /><div className="student-live-news-body">{activeNews ? <div><div className="student-news-carousel"><button type="button" className="student-news-control" aria-label="Previous news" onClick={() => setNewsIndex(index => (index - 1 + news.length) % news.length)} disabled={news.length <= 1}><ChevronLeft size={16} /></button><div className="student-news-slide-window"><article className="student-news-slide"><div className="student-news-icon"><i className="fas fa-bolt" /></div><div className="student-news-content"><div className="student-news-meta"><div className="student-news-source"><span>{activeNews.source || 'Google News'}</span><span className="student-news-badge">Latest</span></div><span>{readableDate(activeNews.published_at || activeNews.publishedDate || activeNews.created_at) || 'Live'}</span></div><h6 title={activeNews.title}>{activeNews.title || 'Latest technology update'}</h6><p>{activeNews.message || 'Latest technology update from IIE Pulse.'}</p>{(activeNews.original_url || activeNews.originalUrl) && <a href={activeNews.original_url || activeNews.originalUrl} target="_blank" rel="noreferrer" className="student-news-link">Read more <i className="fas fa-arrow-up-right-from-square" /></a>}</div></article></div><button type="button" className="student-news-control" aria-label="Next news" onClick={() => setNewsIndex(index => (index + 1) % news.length)} disabled={news.length <= 1}><ChevronRight size={16} /></button></div><div className="student-news-dots">{news.slice(0, 4).map((item, index) => <button key={item.id || index} type="button" className={`student-news-dot ${newsIndex === index ? 'active' : ''}`} onClick={() => setNewsIndex(index)} />)}</div></div> : <div className="student-empty"><i className="fas fa-newspaper" /><p>{loading ? 'Loading live news...' : 'No live news available right now.'}</p></div>}</div></div>
    </>
  }

  return <div className="public-portal student-root"><StudentStyles /><style>{accessStyles}</style><main className="public-portal-main">{renderContent()}</main></div>
}

function SkillsetEnergyGauge({ unlockAt, now }) {
  const percent = practiceEnergyPercent(unlockAt, now)
  return <div className="skillset-energy-gauge"><div className="skillset-energy-gauge-label"><span><Zap size={15} aria-hidden="true" /> Energy</span><b>{Math.round(percent)}%</b></div><div className="skillset-energy-track" role="progressbar" aria-label="Energy recharge" aria-valuenow={Math.round(percent)} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${percent}%` }} /><i aria-hidden="true" /><i aria-hidden="true" /><i aria-hidden="true" /></div></div>
}

export function PracticeSkillset({ quizzes: providedQuizzes, loading: providedLoading }) {
  const { user } = useAuth()
  const [quizzes, setQuizzes] = useState([])
  const [loading, setLoading] = useState(true)
  const [selectedLevel, setSelectedLevel] = useState(null)
  const [levelGroup, setLevelGroup] = useState(null)
  const [maxLevelGroup, setMaxLevelGroup] = useState(1)
  const [stream, setStream] = useState(null)
  const [starCelebration, setStarCelebration] = useState(null)
  useEffect(() => {
    if (!starCelebration) return undefined
    const timer = setTimeout(() => setStarCelebration(null), 5000)
    return () => clearTimeout(timer)
  }, [starCelebration])
  const [progress, setProgress] = useState(null)
  const [result, setResult] = useState(null)
  const [resultLoading, setResultLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [showJoinDialog, setShowJoinDialog] = useState(false)
  const [callRequested, setCallRequested] = useState(false)
  const [requestingCall, setRequestingCall] = useState(false)
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer) }, [])
  const loadResult = async (page = 1, level = selectedLevel) => {
    setResultLoading(true)
    try {
      const response = await api.get('/quiz/practice/result/', { params: { page, day: level, ...(user?.public_session ? { public_session: user.public_session } : {}) } })
      setResult(current => page > 1 && current ? { ...response.data, results: [...current.results, ...response.data.results] } : response.data)
    } catch (error) { toast.error(getApiErrorMessage(error) || 'Could not load results') }
    finally { setResultLoading(false) }
  }
  const loadLevels = (group = levelGroup) => api.get('/quiz/practice/', { params: { days: 1, ...(group ? { group } : {}), ...(user?.public_session ? { public_session: user.public_session } : {}) } })
      .then(response => { setQuizzes(response.data?.results || []); setLevelGroup(response.data?.group || 1); setMaxLevelGroup(response.data?.max_group || 1) })
      .catch(() => toast.error('Could not load skillset questions'))
      .finally(() => setLoading(false))
  useEffect(() => { loadLevels(null) }, [user?.public_session])
  useEffect(() => {
    let mounted = true
    api.get('/quiz/practice/progress/', { params: user?.public_session ? { public_session: user.public_session } : {} })
      .then(response => { if (mounted) setProgress(response.data) })
      .catch(() => {})
    return () => { mounted = false }
  }, [user?.public_session])
  const start = async (level = selectedLevel) => {
    if (busy) return
    setBusy(true)
    setResult(null)
    try {
      const response = await api.get('/quiz/practice/stream/', { params: { day: level, ...(user?.public_session ? { public_session: user.public_session } : {}) } })
      setSelectedLevel(level)
      setStream(response.data)
      setProgress({ started: true, completed: response.data.phase === 'completed', correct_count: response.data.correct_count, wrong_count: response.data.wrong_count, locked: response.data.locked, unlock_at: response.data.unlock_at })
      if (response.data.phase === 'completed') loadResult(1, level)
    } catch (error) { toast.error(getApiErrorMessage(error) || 'Could not load skillset questions') }
    finally { setBusy(false) }
  }
  const advance = async (action, answer) => {
    if (busy) return
    setBusy(true)
    try {
      const response = await api.post('/quiz/practice/stream/', { day: selectedLevel, action, ...(answer ? { answer } : {}), ...(user?.public_session ? { public_session: user.public_session } : {}) })
      if (action === 'answer') {
        const earnedStars = count => count >= 30 ? 3 : count >= 22 ? 2 : count >= 15 ? 1 : 0
        const newStars = earnedStars(response.data.correct_count || 0)
        if (newStars > earnedStars(stream?.correct_count || 0)) setStarCelebration({ stars: newStars, id: Date.now() })
      }
      setStream(response.data)
      setProgress({ started: true, completed: response.data.phase === 'completed', correct_count: response.data.correct_count, wrong_count: response.data.wrong_count, locked: response.data.locked, unlock_at: response.data.unlock_at })
      if (response.data.phase === 'completed') loadResult()
      if (action === 'retake') setResult(null)
    } catch (error) { toast.error(getApiErrorMessage(error) || 'Could not save your answer') }
    finally { setBusy(false) }
  }
  const question = stream?.question
  const selected = question?.selected_answer
  const lockSource = stream || progress
  const locked = !!(lockSource?.locked && new Date(lockSource.unlock_at).getTime() > now && stream?.phase !== 'completed')
  const requestCall = async () => {
    setRequestingCall(true)
    try {
      await api.post('/public-users/request-callback/', { public_session: user?.public_session })
      setShowJoinDialog(false)
      setCallRequested(true)
    } catch (error) {
      toast.error(getApiErrorMessage(error) || 'Could not request a call')
    } finally { setRequestingCall(false) }
  }
  const lockNotice = locked && <div className="skillset-lock" role="status"><strong>Practice paused · {practiceTimeLeft(lockSource.unlock_at, now)} remaining</strong><p>{practiceLockMessage}</p><button type="button" className="skillset-action is-secondary" onClick={() => setShowJoinDialog(true)}>Join IIE</button></div>
  const questionNumber = stream?.phase === 'retry'
    ? (stream.retry_correct_count || 0) + (stream.retry_wrong_count || 0) + (selected ? 0 : 1)
    : (stream?.correct_count || 0) + (stream?.wrong_count || 0) + (selected ? 0 : 1)
  return <section className="skillset-shell">
    {!!starCelebration && <div className="skillset-star-celebration" role="status" aria-live="polite" key={starCelebration.id}>
      <div className="skillset-star-burst" aria-hidden="true">{Array.from({ length: 9 }, (_, index) => <span key={index} style={{ '--star-index': index }}>★</span>)}</div>
      <div className="skillset-star-message"><span aria-hidden="true">★</span><strong>Congrats, you earned your {['', 'first', 'second', 'third'][starCelebration.stars]} star!</strong></div>
    </div>}
    {callRequested && <div role="presentation" onClick={() => setCallRequested(false)} style={{ position: 'fixed', inset: 0, zIndex: 1000, background: 'rgba(0,0,0,.65)', display: 'grid', placeItems: 'center', padding: 20 }}>
      <div role="dialog" aria-modal="true" aria-label="Call request received" onClick={event => event.stopPropagation()} style={{ width: 'min(100%, 380px)', padding: 24, borderRadius: 8, background: '#fff', color: '#172a21', display: 'grid', gap: 14 }}>
        <h3 style={{ margin: 0 }}>Request received</h3><p style={{ margin: 0 }}>Our counselor will call you soon.</p>
        <button type="button" className="skillset-action" onClick={() => setCallRequested(false)}>Done</button>
      </div>
    </div>}
    {showJoinDialog && <div role="presentation" onClick={() => setShowJoinDialog(false)} style={{ position: 'fixed', inset: 0, zIndex: 1000, background: 'rgba(0,0,0,.65)', display: 'grid', placeItems: 'center', padding: 20 }}>
      <div role="dialog" aria-modal="true" aria-label="Join IIE" onClick={event => event.stopPropagation()} style={{ width: 'min(100%, 420px)', padding: 24, borderRadius: 8, background: '#fff', color: '#172a21', display: 'grid', gap: 14 }}>
        <h3 style={{ margin: 0 }}>Join IIE</h3>
        <p style={{ margin: 0 }}>Would you like our counselor to call you about joining IIE?</p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <button type="button" className="skillset-action is-secondary" onClick={() => setShowJoinDialog(false)}>Cancel</button>
          <button type="button" className="skillset-action" disabled={requestingCall} onClick={requestCall}>{requestingCall ? 'Sending...' : 'Call Me'}</button>
        </div>
      </div>
    </div>}
    <div className="skillset-head"><div className="skillset-title"><Zap size={23} aria-hidden="true" /><h2>Practice Your Skillset</h2></div><span className="skillset-head-tag"><Sparkles size={15} aria-hidden="true" /> Level up</span></div>
    {stream ? <>
      <div className="skillset-attempt-head"><h3>{stream.phase === 'completed' ? `Level ${selectedLevel} Result` : `Level ${selectedLevel}`}</h3><button className="skillset-action is-secondary" type="button" onClick={() => { setStream(null); loadLevels() }}>Back</button></div>
      <div className="skillset-result" role="status"><strong className="skillset-score-good">{stream.correct_count} Correct</strong><strong className="skillset-score-bad">{stream.wrong_count} Wrong</strong></div>
      <div className="skillset-meter" role="progressbar" aria-label="Level progress" aria-valuenow={Math.min(30, stream.correct_count + stream.wrong_count)} aria-valuemin={0} aria-valuemax={30}><span style={{ width: `${Math.min(100, (stream.correct_count + stream.wrong_count) / 30 * 100)}%` }} /></div>
      {lockNotice}
      {stream.phase === 'completed' && <>
        <div className="skillset-summary"><strong>{'★'.repeat(stream.stars || 0)}{'☆'.repeat(3 - (stream.stars || 0))} · {stream.stars || 0}/3 Stars</strong><span>{stream.correct_count} of 30 correct · {stream.final_percentage}%</span></div>
        {stream.locked && stream.unlock_at && new Date(stream.unlock_at).getTime() > now && <div className="skillset-energy" role="status"><div className="skillset-energy-icon"><Zap size={27} aria-hidden="true" /></div><div className="skillset-energy-content"><strong>Your energy is low</strong><p>Recharging in <b>{practiceTimeLeft(stream.unlock_at, now)}</b></p><SkillsetEnergyGauge unlockAt={stream.unlock_at} now={now} /><small>Come back then to play Level {selectedLevel + 1}!</small></div></div>}
        {stream.can_retake && <button className="skillset-action" type="button" disabled={busy} onClick={() => advance('retake')}>Retake Level</button>}
        {resultLoading && !result && <p>Loading results...</p>}
        {(result?.results || []).map((item, index) => <article key={`${item.question_text}-${index}`} className={`skillset-review ${item.is_correct ? '' : 'is-wrong'}`}>
          <strong>Question {index + 1}: {item.question_text}</strong>
          <p>First answer: {item.selected_answer ? `${item.selected_answer}. ${item[`option_${item.selected_answer.toLowerCase()}`]}` : 'Earlier answer not recorded'}</p>
          <p>Correct answer: {item.correct_answer}. {item[`option_${item.correct_answer.toLowerCase()}`]}</p>
          {item.explanation && <p>Explanation: {item.explanation}</p>}
        </article>)}
        {result?.next_page && <button className="skillset-action is-secondary" type="button" disabled={resultLoading} onClick={() => loadResult(result.next_page)}>{resultLoading ? 'Loading...' : 'Load more results'}</button>}
      </>}
      {question && <fieldset className="skillset-question"><legend>Level {selectedLevel} · Question {questionNumber}</legend>
        <p className="skillset-question-text">{question.question_text}</p>
        {['a', 'b', 'c', 'd'].filter(key => question[`option_${key}`]).map(key => <button key={key} type="button" disabled={busy || !!selected} className={`skillset-option ${selected && question.correct_answer === key.toUpperCase() ? 'is-correct' : ''} ${selected === key.toUpperCase() && question.correct_answer !== key.toUpperCase() ? 'is-wrong' : ''}`} onClick={() => advance('answer', key.toUpperCase())}><span className="skillset-option-letter">{key.toUpperCase()}</span><span>{question[`option_${key}`]}</span>{selected && question.correct_answer === key.toUpperCase() && <strong className="skillset-option-state">✓ Correct</strong>}{selected === key.toUpperCase() && question.correct_answer !== key.toUpperCase() && <strong className="skillset-option-state">✕ Your answer</strong>}</button>)}
        {selected && <div className={`skillset-feedback ${selected === question.correct_answer ? 'is-correct' : 'is-wrong'}`} role="status"><strong>{selected === question.correct_answer ? 'Correct answer!' : `Not quite. The answer is ${question.correct_answer}.`}</strong>{question.explanation && <span>{question.explanation}</span>}</div>}
      </fieldset>}
      {stream.can_end && <button className="skillset-action" type="button" disabled={busy} onClick={() => advance('end')}>End Challenge</button>}
      {selected && !stream.can_end && !stream.can_finish_retry && <button className="skillset-action" type="button" disabled={busy || locked} onClick={() => advance('next')}>{locked ? 'Practice locked' : 'Next question'}</button>}
      {!question && stream.phase === 'primary' && !locked && <button className="skillset-action" type="button" disabled={busy} onClick={() => start(selectedLevel)}>Continue Practice</button>}
    </> : <div className="skillset-grid">{loading ? <p>Loading practice...</p> : quizzes.length ? quizzes.map(level => {
      const levelLocked = level.status === 'locked' && (!level.unlock_at || new Date(level.unlock_at).getTime() > now)
      return <article className={`skillset-item ${levelLocked ? 'is-locked' : ''}`} key={level.id} style={{ '--level-index': (level.id - 1) % 10 }}>
        <div className="skillset-item-top"><span className="skillset-level-icon">{levelLocked ? <LockKeyhole size={22} /> : level.completed ? <Trophy size={22} /> : <Zap size={22} />}</span><span className="skillset-level-state">{levelLocked ? 'Locked' : level.completed ? 'Completed' : 'Ready'}</span></div>
        <h3>{level.title}</h3><p>30 questions · {level.attempts || 0} attempts</p>
        <div className="skillset-level-stars" aria-label={`${level.best_stars || 0} out of 3 stars`}>{'★'.repeat(level.best_stars || 0)}{'☆'.repeat(3 - (level.best_stars || 0))}</div>
        <div className="skillset-meter" role="progressbar" aria-label={`${level.title} progress`} aria-valuenow={Math.min(30, (level.correct_count || 0) + (level.wrong_count || 0))} aria-valuemin={0} aria-valuemax={30}><span style={{ width: `${Math.min(100, ((level.correct_count || 0) + (level.wrong_count || 0)) / 30 * 100)}%` }} /></div>
        <span className="skillset-level-count">{Math.min(30, (level.correct_count || 0) + (level.wrong_count || 0))}/30 answered</span>
        {levelLocked && <div className="skillset-energy is-compact" role="status"><div className="skillset-energy-icon">{level.unlock_at ? <Zap size={19} aria-hidden="true" /> : <LockKeyhole size={19} aria-hidden="true" />}</div><div className="skillset-energy-content"><strong>{level.unlock_at ? 'Energy recharging' : 'Level locked'}</strong><small>{level.unlock_at ? `${practiceTimeLeft(level.unlock_at, now)} until Level ${level.id}` : 'Earn 1 star in the previous level'}</small>{level.unlock_at && <SkillsetEnergyGauge unlockAt={level.unlock_at} now={now} />}</div></div>}
        <button className="skillset-action" type="button" disabled={busy || levelLocked} onClick={() => start(level.id)}>{levelLocked ? <LockKeyhole size={16} /> : level.completed ? <Trophy size={16} /> : level.started ? <RotateCcw size={16} /> : <Zap size={16} />}{levelLocked ? 'Locked' : level.completed ? 'View Result' : level.started ? 'Continue Level' : 'Start Level'}</button>
      </article>
    }) : <p>No complete 30-question skillset level is available yet.</p>}{maxLevelGroup > 1 && <div style={{ display: 'flex', gap: 10 }}><button className="skillset-action is-secondary" type="button" disabled={levelGroup <= 1} onClick={() => loadLevels(levelGroup - 1)}>Previous 10</button><button className="skillset-action is-secondary" type="button" disabled={levelGroup >= maxLevelGroup} onClick={() => loadLevels(levelGroup + 1)}>Next 10</button></div>}</div>}
  </section>
}

export function PublicRestrictedPage() {
  const navigate = useNavigate()
  const moduleName = new URLSearchParams(useLocation().search).get('module') || 'This page'

  useEffect(() => {
    toast.error(`${moduleName} is available after enrollment is completed.`)
  }, [moduleName])

  return <div className="public-portal"><style>{accessStyles}</style><main className="public-portal-main"><section className="public-portal-hero"><div><p className="public-portal-kicker">Access restricted</p><h1>{moduleName} is available after enrollment.</h1><p>Your registration has reached the counselor for your selected branch. Student-only pages unlock when your admission is completed.</p></div><div className="public-portal-status"><b>Your account</b><span>You can continue using Skillset, News, Gallery, and Contact Us while your enrollment is in progress.</span><button type="button" className="public-button" style={{ marginTop: 16 }} onClick={() => navigate('/public')}>Back to Overview</button></div></section></main></div>
}

const initialForm = { name: '', email: '', mobile: '', qualification: '', area_of_interest: '', branch: '', source: '', pincode: '', location: '', city: '', state: '' }

export function PublicRegistration() {
  const [consent, setConsent] = useState(false)
  const [consentKey, setConsentKey] = useState(0)
  const navigate = useNavigate()
  const [form, setForm] = useState(initialForm)
  const [submitting, setSubmitting] = useState(false)
  const [locationHint, setLocationHint] = useState('')
  const [findingLocation, setFindingLocation] = useState(false)
  const update = (field, value) => setForm(current => ({ ...current, [field]: value }))

  useEffect(() => {
    const pincode = form.pincode.replace(/\D/g, '').slice(0, 6)
    if (!/^\d{6}$/.test(pincode)) {
      setFindingLocation(false)
      setLocationHint(pincode ? 'Enter a 6 digit pincode to find your area.' : '')
      return
    }

    let active = true
    const findLocation = async () => {
      setFindingLocation(true)
      setLocationHint('Finding area, city and state...')
      try {
        const response = await fetch(`https://api.postalpincode.in/pincode/${pincode}`)
        const data = await response.json()
        const office = data?.[0]?.PostOffice?.[0]
        if (!active) return
        if (office) {
          setForm(current => ({
            ...current,
            location: office.Name || current.location,
            city: office.District || '',
            state: office.State || '',
          }))
          setLocationHint(`${office.Name || 'Area'}, ${office.District || 'City'}, ${office.State || 'State'}`)
        } else {
          setLocationHint('Pincode was not found. Please enter your area manually.')
        }
      } catch {
        if (active) setLocationHint('Could not find this pincode. Please enter your area manually.')
      } finally {
        if (active) setFindingLocation(false)
      }
    }

    findLocation()
    return () => { active = false }
  }, [form.pincode])

  const submit = async event => {
    event.preventDefault()
    if (!consent) return toast.error('Please read and accept both the Privacy Policy and Terms & Conditions.')
    const required = ['name', 'email', 'mobile', 'qualification', 'area_of_interest', 'branch', 'source', 'pincode', 'location']
    if (required.some(field => !String(form[field]).trim())) return toast.error('Please complete all registration fields')

    setSubmitting(true)
    try {
      await api.post('/public-users/register/', {
        ...form,
        legal_accepted: true,
        legal_version: '2026-11-27',
        email: form.email.trim().toLowerCase(),
        mobile: form.mobile.replace(/\D/g, ''),
        username: form.email.trim().toLowerCase(),
        password: form.mobile.replace(/\D/g, ''),
        source: form.source.toLowerCase(),
      })
      toast.success('Registration completed successfully.')
      setForm(initialForm)
      setConsent(false)
      setConsentKey(key => key + 1)
    } catch (error) {
      toast.error(getApiErrorMessage(error, 'Registration failed. Please try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  return <div className="public-register">
    <style>{accessStyles}</style>
    <div className="public-register-shell">
      <div className="public-register-top"><Brand /><button type="button" className="public-nav-action" onClick={() => navigate('/login')}>Existing user? Sign In</button></div>
      <main className="public-register-card">
        <div className="public-register-heading"><h1>Register to Join</h1><p>Create your public IIE Pulse account and send your details to the right branch counselor.</p></div>
        <form className="public-form" onSubmit={submit}>
          <div className="public-form-grid">
            <Field label="Full Name" value={form.name} onChange={value => update('name', value)} autoComplete="name" />
            <Field label="Email Address" type="email" value={form.email} onChange={value => update('email', value)} autoComplete="email" />
            <Field label="Mobile Number" type="tel" value={form.mobile} onChange={value => update('mobile', value)} autoComplete="tel" />
            <Field label="Qualification" value={form.qualification} onChange={value => update('qualification', value)} />
            <Field label="Area of Interest" placeholder="Example: Python, Java" value={form.area_of_interest} onChange={value => update('area_of_interest', value)} />
            <SelectField label="Branch" value={form.branch} onChange={value => update('branch', value)} options={branchOptions} placeholder="Choose Branch" />
            <SelectField label="How did you hear about us?" value={form.source} onChange={value => update('source', value)} options={sourceOptions.map(option => ({ value: option.toLowerCase(), label: option }))} placeholder="Choose Source" />
            <Field label="Pincode" value={form.pincode} onChange={value => update('pincode', value.replace(/\D/g, '').slice(0, 6))} inputMode="numeric" />
            <div className="public-field">
              <label>Area</label>
              <input value={form.location} onChange={event => update('location', event.target.value)} required />
              {locationHint && <p className="public-location-hint">{findingLocation ? 'Finding area...' : locationHint}</p>}
            </div>
          </div>
          <RegistrationConsent key={consentKey} onChange={setConsent} />
          <div className="public-form-foot"><p><strong>Login details:</strong> Email ID is your username and mobile number is your password.</p><button className="public-button" type="submit" disabled={submitting || !consent}>{submitting ? 'Submitting...' : <><UserPlus size={17} /> Register Now</>}</button></div>
        </form>
      </main>
    </div>
  </div>
}

function Field({ label, value, onChange, type = 'text', ...props }) {
  return <div className="public-field"><label>{label}</label><input type={type} value={value} onChange={event => onChange(event.target.value)} required {...props} /></div>
}

function SelectField({ label, value, onChange, options, placeholder }) {
  return <div className="public-field"><label>{label}</label><select value={value} onChange={event => onChange(event.target.value)} required><option value="">{placeholder}</option>{options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></div>
}
