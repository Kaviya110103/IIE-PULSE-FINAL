import { useState } from 'react'
import legal from '../data/legal.json'

export default function RegistrationConsent({ onChange }) {
  const [page, setPage] = useState(null)
  const [accepted, setAccepted] = useState({})
  const [read, setRead] = useState(false)
  const titles = { privacy: 'Privacy Policy', terms: 'Terms & Conditions' }
  return <section>
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14, margin: '16px 0' }}>
      {Object.entries(titles).map(([key, title]) => <label key={key} style={{ display: 'flex', alignItems: 'center', gap: 12, color: accepted[key] ? '#226844' : 'inherit', fontWeight: accepted[key] ? 600 : 400 }}>
        <input type="checkbox" aria-label={`Accept ${title}`} checked={!!accepted[key]} style={{ width: 18, height: 18, accentColor: '#226844' }} onChange={() => {
          if (accepted[key]) { setAccepted(prev => ({ ...prev, [key]: false })); onChange(false) }
          else { setRead(false); setPage(key) }
        }} />
        <a href={`#${key}`} style={{ color: 'inherit' }} onClick={event => { event.preventDefault(); setRead(false); setPage(key) }}>{title}</a>
      </label>)}
    </div>
    {page && <div role="dialog" aria-modal="true" aria-label={titles[page]} style={{ position: 'fixed', inset: 0, zIndex: 10000, background: '#fff', color: '#182525', display: 'flex', flexDirection: 'column' }}>
      <header style={{ padding: 20, borderBottom: '1px solid #ddd', display: 'flex', justifyContent: 'space-between' }}><h2 style={{ margin: 0 }}>{titles[page]}</h2><button type="button" onClick={() => setPage(null)}>Back</button></header>
      <article tabIndex={0} onScroll={e => { const el = e.currentTarget; if (el.scrollTop + el.clientHeight >= el.scrollHeight - 100) setRead(true) }} style={{ overflowY: 'auto', flex: 1, padding: '32px 24px', lineHeight: 1.8, fontFamily: 'Arial, sans-serif', textAlign: 'left' }}>
        <div style={{ maxWidth: 780, margin: '0 auto', fontSize: 16 }}>
        {legal[page].map((text, i) => {
          if (i === 0) return <h1 key={i} style={{ fontSize: 26, lineHeight: 1.35, margin: '0 0 24px', color: '#182525' }}>{text}</h1>
          if (/^\d+\./.test(text)) return <h2 key={i} style={{ fontSize: /^\d+\.\d+/.test(text) ? 18 : 21, lineHeight: 1.45, margin: '32px 0 14px', paddingTop: 12, borderTop: /^\d+\.\d+/.test(text) ? 'none' : '1px solid #e2e7e5', color: '#182525' }}>{text}</h2>
          return <p key={i} style={{ whiteSpace: 'pre-line', margin: '0 0 14px', color: '#35433e', ...(i === 1 ? { background: '#f3f6f5', padding: '18px 20px', borderLeft: '3px solid #226844', fontSize: 14 } : {}) }}>{text}</p>
        })}
        <div style={{ marginTop: 36, padding: '24px 0 16px', borderTop: '1px solid #e2e7e5', textAlign: 'center' }}><button type="button" disabled={!read} style={{ width: 'auto', padding: '13px 28px', border: 0, borderRadius: 6, background: read ? '#226844' : '#777', color: '#fff', fontSize: 16, fontWeight: 600, cursor: read ? 'pointer' : 'default' }} onClick={() => { const next = { ...accepted, [page]: true }; setAccepted(next); onChange(!!next.privacy && !!next.terms); setPage(null) }}>Read and Accept</button></div>
        </div>
      </article>
    </div>}
  </section>
}
