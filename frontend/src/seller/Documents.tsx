import { useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import { Notice } from '../components/States'
import { formatDate, humanize } from '../lib/format'
import { StatusBadge } from '../admin/common'
import { DOCUMENT_TYPES, type SellerDocument } from './types'

const MAX_BYTES = 5 * 1024 * 1024
const ACCEPT = 'image/jpeg,image/png,application/pdf'

/**
 * Upload and list private verification documents (POST/GET /sellers/me/documents).
 * Files are stored privately by the backend; only PakFind administrators can open them.
 */
export function Documents({ documents, onUploaded }: { documents: SellerDocument[]; onUploaded: (doc: SellerDocument) => void }) {
  const [type, setType] = useState(DOCUMENT_TYPES[0].value)
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [inputKey, setInputKey] = useState(0)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setDone(null)
    if (!file) return setError('Choose a file to upload.')
    if (file.size > MAX_BYTES) return setError('The file is larger than 5 MB.')
    if (!ACCEPT.split(',').includes(file.type)) return setError('Upload a JPEG, PNG or PDF file.')
    setBusy(true)
    setError(null)
    try {
      const form = new FormData()
      form.append('document_type', type)
      form.append('file', file)
      const doc = await api<SellerDocument>('/sellers/me/documents', { method: 'POST', form })
      onUploaded(doc)
      setDone(`${humanize(doc.document_type)} uploaded. PakFind will review it.`)
      setFile(null)
      setInputKey((k) => k + 1)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="docs">
      {documents.length > 0 ? (
        <ul className="docs__list">
          {documents.map((d) => (
            <li key={d.id}>
              <div>
                <strong>{DOCUMENT_TYPES.find((t) => t.value === d.document_type)?.label ?? humanize(d.document_type)}</strong>
                <span className="muted small">
                  {d.original_filename} · {formatDate(d.created_at)}
                </span>
                {d.rejection_reason && <span className="small docs__reason">Reason: {d.rejection_reason}</span>}
              </div>
              <StatusBadge value={d.review_status} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">No documents uploaded yet. PakFind needs at least your CNIC to verify the business.</p>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {done && <Notice tone="success">{done}</Notice>}
      <form className="docs__form" onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="doc-type">Document</label>
          <select id="doc-type" className="input" value={type} onChange={(e) => setType(e.target.value)}>
            {DOCUMENT_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="doc-file">File</label>
          <input key={inputKey} id="doc-file" className="input input--file" type="file" accept={ACCEPT} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <span className="hint">JPEG, PNG or PDF, up to 5 MB. Stored privately.</span>
        </div>
        <button type="submit" className="btn btn--small" disabled={busy}>
          {busy ? 'Uploading…' : 'Upload document'}
        </button>
      </form>
    </div>
  )
}
