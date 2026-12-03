import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { ActionDialog, AdminPage, StatusBadge, Toast } from '../admin/common'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState, Loading, Notice } from '../components/States'
import { formatDate, formatDateTime, humanize } from '../lib/format'
import { useApi } from '../lib/useApi'
import { useSeller } from './SellerLayout'
import type { SellerProduct } from './types'

interface Review {
  id: string
  product_id: string
  rating: number
  body?: string | null
  seller_reply?: string | null
  seller_replied_at?: string | null
  created_at: string
}

interface DisputeMessage {
  id: string
  sender_id: string
  message_body: string
  created_at?: string | null
}

interface Dispute {
  id: string
  order_id: string
  buyer_id: string
  seller_id: string
  reason: string
  description: string
  status: string
  resolution_notes?: string | null
  created_at?: string | null
  messages: DisputeMessage[]
}

const CLOSED = ['resolved_buyer_refund', 'resolved_partial_refund', 'resolved_seller_payout', 'closed']

function Stars({ rating }: { rating: number }) {
  return (
    <span className="stars" aria-label={`${rating} out of 5`}>
      {'★'.repeat(rating)}
      <span className="stars__off">{'★'.repeat(5 - rating)}</span>
    </span>
  )
}

/** Published reviews of this store's products; the seller can reply once to each. */
export function ReviewsPage() {
  const { profile } = useSeller()
  const verified = profile.verification_status === 'verified'
  const reviews = useApi(
    (signal) => (verified ? api<Review[]>(`/reviews/seller/${profile.id}`, { signal, query: { limit: 100 } }) : Promise.resolve([] as Review[])),
    [profile.id, verified],
  )
  const products = useApi((signal) => api<SellerProduct[]>('/products/me', { signal, query: { limit: 200 } }), [])
  const [replying, setReplying] = useState<Review | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const titles = new Map((products.data ?? []).map((p) => [p.id, p.title]))

  return (
    <AdminPage title="Reviews" intro="Reviews come only from customers who received their order. You can reply once to each review; your reply is shown under it.">
      {!verified ? (
        <Notice tone="info">Reviews appear here once PakFind has verified your store and customers have received orders.</Notice>
      ) : reviews.loading ? (
        <Loading />
      ) : reviews.error ? (
        <ErrorState message={reviews.error} onRetry={reviews.reload} />
      ) : !reviews.data?.length ? (
        <EmptyState title="No reviews yet">When a customer reviews a delivered order, it appears here.</EmptyState>
      ) : (
        <ul className="record-list">
          {reviews.data.map((r) => (
            <li key={r.id} className="record" data-testid="seller-review">
              <div className="record__main">
                <h3>{titles.get(r.product_id) ?? 'Product'}</h3>
                <Stars rating={r.rating} />
              </div>
              <p className="small muted">{formatDate(r.created_at)} · delivered order</p>
              {r.body && <p>{r.body}</p>}
              {r.seller_reply ? (
                <p className="small reply-box">
                  <strong>Your reply:</strong> {r.seller_reply}
                </p>
              ) : (
                <div className="row-actions">
                  <button type="button" className="btn btn--soft btn--small" onClick={() => setReplying(r)}>
                    Reply
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      <ActionDialog
        open={replying !== null}
        title="Reply to this review"
        description="Your reply is public and cannot be changed afterwards."
        fields={[{ name: 'reply', label: 'Your reply', type: 'textarea', minLength: 2 }]}
        submitLabel="Publish reply"
        onClose={() => setReplying(null)}
        onSubmit={async (v) => {
          if (!replying) return
          await api(`/reviews/${replying.id}/reply`, { method: 'POST', body: { reply: String(v.reply).trim() } })
          setToast('Reply published.')
          reviews.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

function DisputeThread({ dispute, me, onSent }: { dispute: Dispute; me: string | undefined; onSent: () => void }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const open = !CLOSED.includes(dispute.status)

  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (!text.trim()) return
    setBusy(true)
    setError(null)
    try {
      await api(`/disputes/${dispute.id}/messages`, { method: 'POST', body: { message_body: text.trim() } })
      setText('')
      onSent()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="thread">
      {dispute.messages.length > 0 && (
        <ul className="thread__list">
          {dispute.messages.map((m) => (
            <li key={m.id} className={m.sender_id === me ? 'is-mine' : ''}>
              <span className="small muted">
                {m.sender_id === me ? 'You' : m.sender_id === dispute.buyer_id ? 'Customer' : 'PakFind'}
                {m.created_at ? ` · ${formatDateTime(m.created_at)}` : ''}
              </span>
              <p>{m.message_body}</p>
            </li>
          ))}
        </ul>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {open && (
        <form className="thread__form" onSubmit={send}>
          <label className="visually-hidden" htmlFor={`msg-${dispute.id}`}>Write a message</label>
          <textarea id={`msg-${dispute.id}`} className="input" rows={2} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} placeholder="Explain what happened, or what you can offer the customer." />
          <button type="submit" className="btn btn--small" disabled={busy || !text.trim()}>
            {busy ? 'Sending…' : 'Send message'}
          </button>
        </form>
      )}
    </div>
  )
}

/** Problems customers reported about this store's orders, with the message thread. */
export function DisputesPage() {
  const { user } = useAuth()
  const disputes = useApi((signal) => api<Dispute[]>('/disputes/me', { signal, query: { limit: 100 } }), [])
  const mine = (disputes.data ?? []).filter((d) => d.buyer_id !== user?.id)

  return (
    <AdminPage
      title="Order problems"
      intro="When a customer reports a problem, PakFind reviews it with both of you. Reply here; the commission on that order stays on hold until PakFind decides."
    >
      {disputes.loading ? (
        <Loading />
      ) : disputes.error ? (
        <ErrorState message={disputes.error} onRetry={disputes.reload} />
      ) : !mine.length ? (
        <EmptyState title="No problems reported">If a customer reports a problem with an order, it appears here.</EmptyState>
      ) : (
        <ul className="record-list">
          {mine.map((d) => (
            <li key={d.id} className="record" data-testid="seller-dispute">
              <div className="record__main">
                <h3>{humanize(d.reason)}</h3>
                <StatusBadge value={d.status} />
              </div>
              <p className="small muted">
                Reported {d.created_at ? formatDate(d.created_at) : ''} · <Link to={`/seller/orders/${d.order_id}`}>View the order</Link>
              </p>
              <p>{d.description}</p>
              {d.resolution_notes && <p className="small reply-box"><strong>PakFind decision:</strong> {d.resolution_notes}</p>}
              <DisputeThread dispute={d} me={user?.id} onSent={disputes.reload} />
            </li>
          ))}
        </ul>
      )}
    </AdminPage>
  )
}
