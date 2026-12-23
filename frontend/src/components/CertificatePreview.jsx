import { useEffect, useState } from 'react'
import * as pdfjs from 'pdfjs-dist/legacy/build/pdf'
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.js?url'
import api, { getApiErrorMessage } from '../api/client'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

export default function CertificatePreview({ certificate, onClose }) {
  const [image, setImage] = useState('')
  const [pdf, setPdf] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!certificate) return
    let active = true
    let task
    const controller = new AbortController()
    setImage('')
    setPdf(null)
    setError('')
    const load = async () => {
      try {
        const response = await api.get(`/completed-students/${certificate.id}/certificate/`, { responseType: 'blob', signal: controller.signal })
        if (!String(response.headers?.['content-type'] || '').includes('application/pdf')) throw new Error('The server did not return a PDF certificate.')
        if (!active) return
        task = pdfjs.getDocument({ data: await response.data.arrayBuffer() })
        const document = await task.promise
        const page = await document.getPage(1)
        const viewport = page.getViewport({ scale: 2 })
        const canvas = window.document.createElement('canvas')
        canvas.width = Math.ceil(viewport.width)
        canvas.height = Math.ceil(viewport.height)
        await page.render({ canvasContext: canvas.getContext('2d', { alpha: false }), viewport }).promise
        if (active) {
          setImage(canvas.toDataURL('image/png'))
          setPdf(response.data)
        }
      } catch (err) {
        if (!active) return
        if (err.response?.data instanceof Blob) {
          try { err.response.data = JSON.parse(await err.response.data.text()) } catch { /* Keep the original error. */ }
        }
        if (active) setError(getApiErrorMessage(err, 'Could not display this certificate.'))
      } finally {
        if (task) await task.destroy()
      }
    }
    load()
    const escape = event => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', escape)
    return () => {
      active = false
      controller.abort()
      window.removeEventListener('keydown', escape)
    }
  }, [certificate])

  if (!certificate) return null
  const download = () => {
    const url = URL.createObjectURL(pdf)
    const link = document.createElement('a')
    link.href = url
    link.download = `Certificate-${certificate.id}.pdf`
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 60000)
  }
  return <div role="presentation" onClick={event => { if (event.target === event.currentTarget) onClose() }} style={{ position: 'fixed', inset: 0, zIndex: 10000, background: 'rgba(0,0,0,.65)', display: 'grid', placeItems: 'center', padding: 16 }}>
    <section role="dialog" aria-modal="true" aria-label="Certificate preview" style={{ width: 'min(1100px,100%)', maxHeight: '94vh', overflow: 'auto', background: '#fff', color: '#17232c', borderRadius: 8 }}>
      <header style={{ display: 'flex', alignItems: 'center', gap: 12, padding: 16, borderBottom: '1px solid #dde3e7' }}>
        <strong style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>{certificate.name || 'Certificate'}</strong>
        <button type="button" onClick={download} disabled={!pdf} aria-label="Download certificate" title="Download PDF" style={{ width: 36, height: 36 }}><i className="fas fa-download" /></button>
        <button type="button" onClick={onClose} aria-label="Close certificate preview" title="Close" style={{ width: 36, height: 36 }}><i className="fas fa-times" /></button>
      </header>
      {error ? <p role="alert" style={{ padding: 24, color: '#b42318' }}>{error}</p> : image ? <img src={image} alt="Course completion certificate" style={{ display: 'block', width: '100%', height: 'auto' }} /> : <p role="status" style={{ padding: 32, textAlign: 'center' }}>Loading certificate...</p>}
    </section>
  </div>
}
