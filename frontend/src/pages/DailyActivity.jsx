import { useEffect, useRef, useState } from 'react'
import api from '../api/client'
import './daily-activity.css'

const categories = ['Aptitude', 'Grammar', 'Behaviour']
const csvHeader = 'Questions,Option A,Option B,Option C,Option D,Correct Answer,Explaination'
const date = value => new Date(value).toLocaleDateString('en-IN')
const durations = [10, 15, 20, 25, 30]
const errorText = err => {
  const body = err.response?.data
  return (Array.isArray(body) ? body.join(' ') : body?.detail) || 'Unable to complete this request. Please try again.'
}

export default function DailyActivity({ staff = false }) {
  const [data, setData] = useState(null)
  const [tab, setTab] = useState(categories[0])
  const [unread, setUnread] = useState([])
  const [active, setActive] = useState(null)
  const [answers, setAnswers] = useState([])
  const [durationById, setDurationById] = useState({})
  const [retakeSelection, setRetakeSelection] = useState(null)
  const [secondsLeft, setSecondsLeft] = useState(0)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const locked = useRef(false)
  const refresh = async () => {
    const list = await api.get('/daily-activity/')
    setData(list.data)
    if (!staff) setUnread((await api.get('/daily-activity/inbox/')).data.unread)
  }
  useEffect(() => { refresh().catch(err => setMessage(errorText(err))) }, [staff])
  const run = async fn => {
    if (locked.current) return
    locked.current = true
    setBusy(true)
    setMessage('')
    try { await fn() } catch (err) { setMessage(errorText(err)) }
    finally { locked.current = false; setBusy(false) }
  }
  const open = async (row, attemptId) => {
    const detail = (await api.get('/daily-activity/' + row.id + '/', { params: attemptId ? { attempt_id: attemptId } : {} })).data
    setActive({ ...detail, id: row.id, category: row.category })
    setAnswers(detail.answers || Array(detail.questions.length).fill(-1))
  }
  const begin = row => run(async () => {
    if (!row.deadline) await api.post('/daily-activity/' + row.id + '/start/', { duration_minutes: Number(durationById[row.id]), retake: Boolean(row.attempt_id) })
    if (row.attempt_id) {
      setRetakeSelection(null)
      setDurationById(prev => ({ ...prev, [row.id]: '' }))
    }
    await open(row)
    await refresh()
  })
  useEffect(() => {
    if (!active?.deadline || active.completed) return
    const tick = () => {
      const remaining = Math.max(0, Math.ceil((new Date(active.deadline).getTime() - Date.now()) / 1000))
      setSecondsLeft(remaining)
      if (remaining === 0) {
        setActive(null)
        setTab('Results')
        refresh().catch(err => setMessage(errorText(err)))
        setMessage('Time is up. Your challenge was completed automatically.')
      }
    }
    tick()
    const timer = setInterval(tick, 1000)
    return () => clearInterval(timer)
  }, [active?.deadline, active?.completed])
  const upload = event => {
    event.preventDefault()
    const form = event.currentTarget
    run(async () => {
      await api.post('/daily-activity/', new FormData(form))
      form.reset()
      await refresh()
      setMessage('Challenge published.')
    })
  }
  const submit = () => run(async () => {
    await api.post('/daily-activity/' + active.id + '/', { answers })
    setActive(null)
    setTab('Results')
    await refresh()
    setMessage('Challenge submitted.')
  })
  const visibleChallenges = (data?.challenges || []).filter(c => staff || (c.category === tab && !c.completed))
  const seenIds = !staff && !active ? visibleChallenges.filter(c => unread.includes(c.id)).map(c => c.id).join(',') : ''
  useEffect(() => {
    if (!seenIds || document.hidden) return
    const ids = seenIds.split(',').map(Number)
    api.post('/daily-activity/inbox/', { ids }).then(() => {
      setUnread(prev => prev.filter(id => !ids.includes(id)))
      window.dispatchEvent(new Event('daily-activity-viewed'))
    }).catch(() => {})
  }, [seenIds])
  useEffect(() => {
    if (staff) return
    const reload = () => { if (!document.hidden) refresh().catch(() => {}) }
    const timer = setInterval(reload, 30000)
    window.addEventListener('focus', reload)
    return () => { clearInterval(timer); window.removeEventListener('focus', reload) }
  }, [staff])
  return <main className={staff ? 'daily-activity' : 'daily-activity student-activity'}><h1>Daily Activity</h1>
    {message && <p role="status">{message}</p>}
    {staff && <form className="activity-publisher" onSubmit={upload}>
      <h2>New challenge</h2>
      <label>Challenge title<input name="title" placeholder="e.g. Number patterns" required maxLength={200} /></label>
      <label>Challenge type<select name="category" required defaultValue=""><option value="" disabled>Select challenge type</option>{categories.map(c => <option key={c}>{c}</option>)}</select></label>
      <label className="activity-upload">Question CSV<input name="file" type="file" accept=".csv,text/csv" aria-describedby="activity-csv-format" required /></label>
      <div className="activity-format" id="activity-csv-format">
        <strong>CSV format</strong>
        <code>{csvHeader}</code>
      </div>
      <button type="submit" className="employee-btn employee-btn-primary" disabled={busy}><i className="fas fa-upload" /> Publish challenge</button>
    </form>}
    {!data ? <p>{message ? <button onClick={() => run(refresh)}>Retry</button> : 'Loading challenges...'}</p> : <>
      {!staff && <section className="activity-streak">
        <strong><i className="fas fa-fire" /> Daily streak <b>{data.streak}/30</b></strong>
        <progress max="30" value={data.streak} aria-label="Completed challenges toward the 30-challenge goal" />
        <span>{data.completed} challenges completed</span>
        {!!data.history.length && <details><summary>Previous cycles</summary>{data.history.map(h => <p key={h.start}>{h.start}: {h.days}/30 {h.days === 30 && '(Achieved)'}</p>)}</details>}
      </section>}
      {!staff && <nav aria-label="Daily activity categories">{[...categories, 'Results'].map(c => <button key={c} disabled={busy} aria-pressed={tab === c} onClick={() => { setTab(c); setActive(null); setMessage('') }}>{c}{data.challenges.some(item => item.category === c && unread.includes(item.id)) && <span className="activity-unread" aria-label="New challenges" />}</button>)}</nav>}
      {staff ? <section><h2>Published challenges</h2>
        <div className="activity-table-wrap"><table className="activity-published"><thead><tr>
          {['Challenge type', 'Title', 'Trainer', 'File', 'Uploaded date', 'No. of questions', 'Action'].map(h => <th scope="col" key={h}>{h}</th>)}
        </tr></thead><tbody>
          {visibleChallenges.map(c => <tr key={c.id}><td>{c.category}</td><td>{c.title}</td><td>{c.uploader}</td>
            <td><button type="button" disabled={busy} aria-label={'View CSV: ' + c.title} onClick={() => run(() => open(c))}><i className="fas fa-eye" /> View</button></td>
            <td>{date(c.uploaded_at)}</td><td>{c.total}</td><td>{c.can_delete && <button type="button" title="Delete challenge" aria-label={'Delete ' + c.title} disabled={busy} onClick={() => {
              if (window.confirm('Delete "' + c.title + '"? Existing student results will be kept.')) run(async () => {
                await api.delete('/daily-activity/' + c.id + '/')
                setData(prev => ({ ...prev, challenges: prev.challenges.filter(item => item.id !== c.id) }))
                setMessage('Challenge deleted.')
              })
            }}><i className="fas fa-trash" /></button>}</td></tr>)}
          {!visibleChallenges.length && <tr><td colSpan={7}>No challenges published yet.</td></tr>}
        </tbody></table></div>
        {active && <dialog ref={el => { if (el && !el.open) el.showModal() }} onClose={() => setActive(null)} aria-labelledby="challenge-preview-title" className="activity-preview">
          <header><h2 id="challenge-preview-title">{active.title}</h2><button autoFocus type="button" onClick={e => e.currentTarget.closest('dialog').close()} aria-label="Close preview">&times;</button></header>
          <div className="activity-table-wrap"><table className="activity-published"><thead><tr>{csvHeader.split(',').map(h => <th scope="col" key={h}>{h}</th>)}</tr></thead>
            <tbody>{active.questions.map((q,i) => <tr key={i}><td>{q.question}</td>{q.options.map((o,j) => <td key={j}>{o}</td>)}<td>{'ABCD'[q.correct]}</td><td>{q.explanation}</td></tr>)}</tbody>
          </table></div>
        </dialog>}
      </section> : active ? <section>
        <button disabled={busy} onClick={() => setActive(null)}><i className="fas fa-arrow-left" /> Back</button>
        <div className="activity-challenge-heading"><div><h2>{active.title}</h2><p>{active.category}</p></div>
          {!active.completed && <p className="activity-timer" role="timer"><i className="fas fa-clock" /> Time left: {Math.floor(secondsLeft / 60)}:{String(secondsLeft % 60).padStart(2, '0')}</p>}
        </div>
        {active.questions.map((q, i) => <fieldset key={i}><legend>{i + 1}. {q.question}</legend>
          {active.completed ? <>
            <strong className={q.selected === q.correct ? 'activity-correct' : 'activity-incorrect'}>{q.selected === q.correct ? 'Correct' : 'Incorrect'}</strong>
            <p>Your answer: {q.selected < 0 ? 'Not answered' : q.options[q.selected]}</p><p>Correct answer: {q.options[q.correct]}</p><p>{q.explanation}</p>
          </> : q.options.map((option, j) => <label key={j}><input type="radio" name={'q' + i} checked={answers[i] === j} disabled={busy} onChange={() => {
            const next = answers.map((v, k) => k === i ? j : v)
            setAnswers(next)
            api.patch('/daily-activity/' + active.id + '/', { answers: next }).catch(() => {})
          }} /> {option}</label>)}
        </fieldset>)}
        {!active.completed && <button disabled={busy || answers.includes(-1)} onClick={submit}>Submit challenge</button>}
      </section> : !staff && tab === 'Results' ? <section><h2>Results</h2>
        {!data.results.length && <p>No challenges attempted yet.</p>}
        <div className="activity-card-grid">{data.results.map(r => <article key={r.attempt_id}>
          <strong>{r.title}</strong>
          <span>{r.category} · {date(r.date)} · Attempt {r.attempt_number}</span>
          <span>Marks: <b>{r.score}/{r.total}</b> · {r.total} questions</span>
          <span><b className="activity-correct">{r.score} correct</b> · <b className="activity-incorrect">{r.total - r.score} incorrect</b></span>
          {r.auto_submitted && <span>Time expired</span>}
          <div className="activity-result-actions"><button disabled={busy} onClick={() => run(() => open(r, r.attempt_id))}>View result</button>
            {r.can_retake && <button disabled={busy} onClick={() => { setDurationById(prev => ({ ...prev, [r.id]: '' })); setRetakeSelection(r.attempt_id) }}>Retake</button>}
            {r.in_progress && <button disabled={busy} onClick={() => begin(r)}>Continue Challenge</button>}
          </div>
          {r.can_retake && retakeSelection === r.attempt_id && <div className="activity-retake-setup"><label className="activity-duration">Choose retake duration
              <select aria-label={'Retake duration for ' + r.title} value={durationById[r.id] || ''} onChange={e => setDurationById(prev => ({ ...prev, [r.id]: e.target.value }))}>
                <option value="">Select duration</option>{durations.map(value => <option key={value} value={value}>{value} minutes</option>)}
              </select></label>
            <div className="activity-result-actions"><button disabled={busy || !durationById[r.id]} onClick={() => begin(r)}>Start Retake</button>
              <button disabled={busy} onClick={() => setRetakeSelection(null)}>Cancel</button></div>
          </div>}
        </article>)}</div>
      </section> : <section><h2>{staff ? 'Published challenges' : tab}</h2>
        {!visibleChallenges.length && <p>{staff ? 'No challenges published yet.' : 'No pending challenges.'}</p>}
        <div className="activity-card-grid">{visibleChallenges.map(c => <article key={c.id}><strong>{c.title}</strong>
          <span><i className="fas fa-user" /> {c.uploader}</span><span>{date(c.uploaded_at)} · {c.total} questions</span>
          {!staff && <><span className="activity-status">{c.deadline ? 'In progress' : 'Pending'}</span>
            {!c.deadline && <label className="activity-duration">Duration
              <select aria-label={'Duration for ' + c.title} value={durationById[c.id] || ''} onChange={e => setDurationById(prev => ({ ...prev, [c.id]: e.target.value }))}>
                <option value="">Select duration</option>{durations.map(value => <option key={value} value={value}>{value} minutes</option>)}
              </select></label>}
            <button disabled={busy || (!c.deadline && !durationById[c.id])} onClick={() => begin(c)}>{c.deadline ? 'Continue Challenge' : 'Start Challenge'}</button></>}
        </article>)}</div></section>}
    </>}
  </main>
}
