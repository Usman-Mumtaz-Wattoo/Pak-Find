import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { Notice } from '../components/States'
import { humanize } from '../lib/format'

export const PAGE_SIZE = 25

export function AdminPage({ title, intro, actions, children }: { title: string; intro?: string; actions?: ReactNode; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · PakFind admin`
  }, [title])
  return (
    <div className="admin-page">
      <header className="admin-page__head">
        <div>
          <h1>{title}</h1>
          {intro && <p>{intro}</p>}
        </div>
        {actions && <div className="admin-page__actions">{actions}</div>}
      </header>
      {children}
    </div>
  )
}

const TONES: Record<string, string> = {
  verified: 'green', active: 'green', published: 'green', delivered: 'green', collected: 'green', paid: 'green', paid_to_platform: 'green', resolved_buyer_refund: 'green', resolved_partial_refund: 'green', resolved_seller_payout: 'green', dismissed: 'grey', actioned: 'green',
  pending: 'amber', submitted: 'amber', open: 'amber', under_review: 'amber', due: 'amber', receivable: 'amber', pending_payment: 'amber', refund_due: 'amber', partial_refund_due: 'amber', processing: 'amber', confirmed: 'amber', shipped: 'glaze', out_for_delivery: 'glaze', ready_for_pickup: 'glaze', draft: 'grey',
  rejected: 'red', suspended: 'red', hidden: 'red', cancelled: 'red', voided: 'grey', failed: 'red', disputed: 'red', inactive: 'grey', unverified: 'red',
}

export function StatusBadge({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="badge badge--grey">—</span>
  const tone = TONES[value] ?? 'grey'
  return <span className={`badge badge--${tone}`}>{humanize(value)}</span>
}

export function Pager({ offset, count, onChange }: { offset: number; count: number; onChange: (offset: number) => void }) {
  if (offset === 0 && count < PAGE_SIZE) return null
  return (
    <nav className="pager" aria-label="Pages">
      <button type="button" className="btn btn--ghost btn--small" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - PAGE_SIZE))}>
        Previous
      </button>
      <span>
        Rows {offset + 1}–{offset + count}
      </span>
      <button type="button" className="btn btn--ghost btn--small" disabled={count < PAGE_SIZE} onClick={() => onChange(offset + PAGE_SIZE)}>
        Next
      </button>
    </nav>
  )
}

/** Accessible modal built on <dialog>. */
export function Dialog({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (open && !el.open) el.showModal?.()
    if (!open && el.open) el.close()
  }, [open])
  return (
    <dialog ref={ref} className="dialog" aria-labelledby={titleId} onClose={onClose} onCancel={onClose}>
      <div className="dialog__head">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="dialog__close" onClick={onClose} aria-label="Close">
          ×
        </button>
      </div>
      {open && children}
    </dialog>
  )
}

export interface FormField {
  name: string
  label: string
  type?: 'text' | 'textarea' | 'select' | 'date' | 'number' | 'checkbox'
  options?: { value: string; label: string }[]
  minLength?: number
  required?: boolean
  hint?: string
  initial?: string | boolean
}

/**
 * Dialog with a small form. `onSubmit` receives the values; a thrown error is shown
 * inside the dialog and the dialog stays open. Nothing reports success unless the API did.
 */
export function ActionDialog({
  open,
  title,
  description,
  fields,
  submitLabel,
  danger,
  onClose,
  onSubmit,
}: {
  open: boolean
  title: string
  description?: ReactNode
  fields: FormField[]
  submitLabel: string
  danger?: boolean
  onClose: () => void
  onSubmit: (values: Record<string, string | boolean>) => Promise<void>
}) {
  const initial = () => Object.fromEntries(fields.map((f) => [f.name, f.initial ?? (f.type === 'checkbox' ? false : f.options?.[0]?.value ?? '')]))
  const [values, setValues] = useState<Record<string, string | boolean>>(initial)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (open) {
      setValues(initial())
      setErrors({})
      setError(null)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const found: Record<string, string> = {}
    for (const f of fields) {
      const v = values[f.name]
      if (f.type === 'checkbox') continue
      const text = String(v ?? '').trim()
      if (f.required !== false && !text) found[f.name] = `${f.label} is required.`
      else if (f.minLength && text.length < f.minLength) found[f.name] = `Write at least ${f.minLength} characters.`
    }
    setErrors(found)
    if (Object.keys(found).length) return
    setBusy(true)
    setError(null)
    try {
      await onSubmit(values)
      onClose()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} title={title} onClose={onClose}>
      <form onSubmit={submit} noValidate className="dialog__body">
        {description && <div className="dialog__description">{description}</div>}
        {error && <Notice tone="error">{error}</Notice>}
        {fields.map((f) => {
          const id = `f-${f.name}`
          const err = errors[f.name]
          if (f.type === 'checkbox') {
            return (
              <label key={f.name} className="check field">
                <input type="checkbox" checked={Boolean(values[f.name])} onChange={(e) => setValues({ ...values, [f.name]: e.target.checked })} />
                <span>{f.label}</span>
              </label>
            )
          }
          return (
            <div className="field" key={f.name}>
              <label htmlFor={id}>{f.label}</label>
              {f.type === 'textarea' ? (
                <textarea id={id} className="input" value={String(values[f.name] ?? '')} aria-invalid={err ? true : undefined} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />
              ) : f.type === 'select' ? (
                <select id={id} className="input" value={String(values[f.name] ?? '')} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })}>
                  {f.options?.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              ) : (
                <input id={id} className="input" type={f.type ?? 'text'} value={String(values[f.name] ?? '')} aria-invalid={err ? true : undefined} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />
              )}
              {f.hint && !err && <span className="hint">{f.hint}</span>}
              {err && <span className="error">{err}</span>}
            </div>
          )
        })}
        <div className="dialog__actions">
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className={`btn${danger ? ' btn--danger' : ''}`} disabled={busy}>
            {busy ? 'Saving…' : submitLabel}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

export function Toast({ message, onDone }: { message: string | null; onDone: () => void }) {
  useEffect(() => {
    if (!message) return
    const id = window.setTimeout(onDone, 4000)
    return () => window.clearTimeout(id)
  }, [message, onDone])
  if (!message) return null
  return (
    <div className="toast" role="status">
      {message}
    </div>
  )
}

export function shortId(id: string | null | undefined): string {
  return id ? id.slice(0, 8) : '—'
}
