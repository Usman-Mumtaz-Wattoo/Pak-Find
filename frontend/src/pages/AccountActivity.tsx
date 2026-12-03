import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import type { PaymentProtectionRecord, RecentlyViewedItem, SavedAddress, WishlistResponse } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { Link } from 'react-router-dom'
import { ActionDialog, StatusBadge, Toast } from '../admin/common'
import { CategoryArt } from '../components/CategoryArt'
import { ProductPhoto } from '../components/ProductPhoto'
import { EmptyState, ErrorState, Loading, Notice } from '../components/States'
import { formatDateTime, formatPKR, humanize, rupeesToPaisa } from '../lib/format'
import { useApi } from '../lib/useApi'
import type { AppNotification, BargainSession, Enquiry, Order } from '../seller/types'
import { useWishlistOptional } from '../wishlist/WishlistContext'

type Tab = 'orders' | 'wishlist' | 'addresses' | 'recent' | 'questions' | 'offers' | 'notifications'

function DeliveryCode({ orderId }: { orderId: string }) {
  const [code, setCode] = useState<{ otp: string; expires_at: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const show = async () => {
    setBusy(true)
    setError(null)
    try {
      setCode(await api<{ otp: string; expires_at: string }>(`/orders/${orderId}/delivery-otp`, { method: 'POST' }))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  if (code)
    return (
      <div className="otp-reveal" role="status">
        <span className="otp-reveal__code">{code.otp}</span>
        <span className="small muted">Give this code to the seller only when you have the parcel. Valid until {formatDateTime(code.expires_at)}.</span>
      </div>
    )
  return (
    <div>
      {error && <Notice tone="error">{error}</Notice>}
      <button type="button" className="btn btn--small" onClick={show} disabled={busy}>
        {busy ? 'Getting code…' : 'Show my delivery code'}
      </button>
    </div>
  )
}

interface OwnReview {
  id: string
  order_item_id: string
  rating: number
  body?: string | null
  status: string
  seller_reply?: string | null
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
  buyer_id?: string
  seller_id?: string
  reason: string
  status: string
  resolution_notes?: string | null
  messages?: DisputeMessage[]
}

const DISPUTE_CLOSED = ['resolved_buyer_refund', 'resolved_partial_refund', 'resolved_seller_payout', 'closed']

const CANCELLABLE = ['pending_payment', 'confirmed', 'paid']
const DISPUTABLE = ['paid', 'processing', 'shipped', 'out_for_delivery', 'ready_for_pickup', 'delivered']
const DISPUTE_REASONS = [
  { value: 'item_not_received', label: 'I did not receive it' },
  { value: 'damaged_item', label: 'It arrived damaged' },
  { value: 'wrong_item', label: 'I got the wrong item' },
  { value: 'not_as_described', label: 'Not as described' },
]

type OrderDialog =
  | { kind: 'cancel'; order: Order }
  | { kind: 'dispute'; order: Order }
  | { kind: 'review'; order: Order; itemId: string; title: string }
  | { kind: 'edit_review'; review: OwnReview; title: string }
  | null

function Orders() {
  const { user } = useAuth()
  const orders = useApi((signal) => api<Order[]>('/orders/buyer', { signal, query: { limit: 25 } }), [])
  const reviews = useApi((signal) => api<OwnReview[]>('/reviews/me', { signal }), [])
  const disputes = useApi((signal) => api<Dispute[]>('/disputes/me', { signal, query: { limit: 100 } }), [])
  const [dialog, setDialog] = useState<OrderDialog>(null)
  const [disputeDrafts, setDisputeDrafts] = useState<Record<string, string>>({})
  const [disputeBusy, setDisputeBusy] = useState<string | null>(null)
  const [protectionByOrder, setProtectionByOrder] = useState<Record<string, PaymentProtectionRecord>>({})

  const loadProtection = async (orderId: string) => {
    try {
      const rec = await api<PaymentProtectionRecord>(`/payment-protection/orders/${orderId}`)
      setProtectionByOrder((cur) => ({ ...cur, [orderId]: rec }))
    } catch (err) {
      setError(errorMessage(err))
    }
  }
  const [toast, setToast] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const sendDisputeMessage = async (e: FormEvent, disputeId: string) => {
    e.preventDefault()
    const body = (disputeDrafts[disputeId] ?? '').trim()
    if (!body) {
      setError('Enter a message for the dispute thread.')
      return
    }
    setDisputeBusy(disputeId)
    setError(null)
    try {
      await api(`/disputes/${disputeId}/messages`, {
        method: 'POST',
        body: { message_body: body },
      })
      setDisputeDrafts((cur) => ({ ...cur, [disputeId]: '' }))
      setToast('Message added to dispute.')
      disputes.reload()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setDisputeBusy(null)
    }
  }

  const reload = () => {
    orders.reload()
    reviews.reload()
    disputes.reload()
  }
  const confirmCod = async (o: Order) => {
    setBusy(o.id)
    setError(null)
    try {
      await api('/payments/initiate', { method: 'POST', body: { order_id: o.id, payment_gateway: 'cod' } })
      setToast(`Order ${o.order_number} confirmed with cash on delivery.`)
      orders.reload()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  if (orders.loading) return <Loading />
  if (orders.error) return <ErrorState message={orders.error} onRetry={orders.reload} />
  if (!orders.data?.length)
    return (
      <EmptyState title="No orders yet" action={<Link className="btn btn--small" to="/products">Find products</Link>}>
        Orders you place appear here, with their status and your delivery code.
      </EmptyState>
    )
  const reviewByItem = new Map((reviews.data ?? []).map((r) => [r.order_item_id, r]))
  const disputeByOrder = new Map((disputes.data ?? []).map((d) => [d.order_id, d]))

  return (
    <>
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="activity-list">
        {orders.data.map((o) => {
          const dispute = disputeByOrder.get(o.id)
          return (
            <li key={o.id} className="activity-card glass" data-testid="buyer-order">
              <div className="activity-card__main">
                <div>
                  <h3>{o.order_number}</h3>
                  <p className="small muted">
                    {formatDateTime(o.created_at)} · {o.fulfilment_method === 'pickup' ? 'Pickup' : `Delivery to ${o.shipping_area}, ${o.shipping_city}`} · {o.payment_method && o.payment_method !== 'cod' ? humanize(o.payment_method) : 'cash on delivery'}
                  </p>
                  {o.tracking_number && (
                    <p className="small" style={{ margin: '4px 0 0' }}>
                      Tracking ({(o.courier_code ?? 'courier').toUpperCase()}): <code>{o.tracking_number}</code>
                      {o.tracking_status ? ` · ${humanize(o.tracking_status)}` : ''}
                    </p>
                  )}
                </div>
                <div className="activity-card__side">
                  <strong>{formatPKR(o.total_amount_paisa)}</strong>
                  <StatusBadge value={o.status} />
                </div>
              </div>
              <ul className="order-items">
                {o.items.map((i) => {
                  const review = reviewByItem.get(i.id)
                  return (
                    <li key={i.id}>
                      <span>
                        {i.quantity} × {i.product_title ?? 'item'}
                        {i.variant_title ? <span className="muted"> ({i.variant_title})</span> : null}
                      </span>
                      {o.status === 'delivered' &&
                        (review ? (
                          <span className="small muted">
                            Your review: {review.rating}/5{review.status !== 'published' ? ` (${review.status})` : ''}{' '}
                            {review.status === 'published' && (
                              <button
                                type="button"
                                className="link-button small"
                                onClick={() => setDialog({ kind: 'edit_review', review, title: i.product_title ?? 'this item' })}
                              >
                                Edit review
                              </button>
                            )}
                          </span>
                        ) : (
                          <button type="button" className="link-button small" onClick={() => setDialog({ kind: 'review', order: o, itemId: i.id, title: i.product_title ?? 'this item' })}>
                            Write a review
                          </button>
                        ))}
                    </li>
                  )
                })}
              </ul>
              {(o.status === 'out_for_delivery' || o.status === 'ready_for_pickup') && <DeliveryCode orderId={o.id} />}
              {dispute && (
                <div style={{ marginTop: 10, display: 'grid', gap: 8 }}>
                  <p className="small" style={{ margin: 0 }}>
                    Problem reported: <StatusBadge value={dispute.status} />
                    {dispute.resolution_notes ? ` · PakFind: ${dispute.resolution_notes}` : ''}
                  </p>
                  {dispute.messages && dispute.messages.length > 0 && (
                    <ol className="thread">
                      {dispute.messages.map((m) => (
                        <li key={m.id} className={m.sender_id === user?.id ? 'thread__msg thread__msg--me' : 'thread__msg'}>
                          <span className="thread__who">
                            {m.sender_id === user?.id ? 'You' : m.sender_id === dispute.seller_id ? 'Seller' : 'PakFind'}
                            {m.created_at ? ` · ${formatDateTime(m.created_at)}` : ''}
                          </span>
                          <p>{m.message_body}</p>
                        </li>
                      ))}
                    </ol>
                  )}
                  {!DISPUTE_CLOSED.includes(dispute.status) && (
                    <form onSubmit={(e) => void sendDisputeMessage(e, dispute.id)} style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                      <input
                        className="input"
                        placeholder="Add a message to this dispute…"
                        aria-label="Reply to dispute"
                        value={disputeDrafts[dispute.id] ?? ''}
                        onChange={(e) => setDisputeDrafts((cur) => ({ ...cur, [dispute.id]: e.target.value }))}
                        disabled={disputeBusy === dispute.id}
                        style={{ flex: 1, minWidth: 200 }}
                      />
                      <button type="submit" className="btn btn--ghost btn--small" disabled={disputeBusy === dispute.id}>
                        {disputeBusy === dispute.id ? 'Sending…' : 'Send message'}
                      </button>
                    </form>
                  )}
                </div>
              )}
              <div className="row-actions">
                {o.status === 'pending_payment' && (
                  <button type="button" className="btn btn--small" onClick={() => confirmCod(o)} disabled={busy === o.id}>
                    {busy === o.id ? 'Confirming…' : 'Confirm cash on delivery'}
                  </button>
                )}
                {CANCELLABLE.includes(o.status) && (
                  <button type="button" className="btn btn--ghost btn--small" onClick={() => setDialog({ kind: 'cancel', order: o })}>
                    Cancel order
                  </button>
                )}
                {DISPUTABLE.includes(o.status) && !dispute && (
                  <button type="button" className="btn btn--ghost btn--small" onClick={() => setDialog({ kind: 'dispute', order: o })}>
                    Report a problem
                  </button>
                )}
                <button type="button" className="btn btn--ghost btn--small" onClick={() => void loadProtection(o.id)}>
                  Payment protection
                </button>
              </div>
              {protectionByOrder[o.id] && (
                <p className="small muted" style={{ marginTop: 6 }}>
                  Payment protection: <strong>{humanize(protectionByOrder[o.id].protection_status)}</strong> ({protectionByOrder[o.id].custody_mode.replace(/_/g, ' ')})
                </p>
              )}
            </li>
          )
        })}
      </ul>
      <ActionDialog
        open={dialog?.kind === 'cancel'}
        title="Cancel this order?"
        description="The seller is told, and nothing is charged. This cannot be undone."
        fields={[]}
        danger
        submitLabel="Cancel order"
        onClose={() => setDialog(null)}
        onSubmit={async () => {
          if (dialog?.kind !== 'cancel') return
          await api(`/orders/${dialog.order.id}/cancel`, { method: 'POST' })
          setToast(`Order ${dialog.order.order_number} cancelled.`)
          reload()
        }}
      />
      <ActionDialog
        open={dialog?.kind === 'dispute'}
        title="Report a problem with this order"
        description="PakFind reviews the report with you and the seller. While it is open, the seller's commission on this order is on hold."
        fields={[
          { name: 'reason', label: 'What went wrong?', type: 'select', options: DISPUTE_REASONS },
          { name: 'description', label: 'Describe the problem', type: 'textarea', minLength: 10, hint: 'At least 10 characters.' },
        ]}
        submitLabel="Send report"
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          if (dialog?.kind !== 'dispute') return
          await api('/disputes', { method: 'POST', body: { order_id: dialog.order.id, reason: v.reason, description: String(v.description).trim() } })
          setToast('Problem reported. PakFind will contact you.')
          reload()
        }}
      />
      <ActionDialog
        open={dialog?.kind === 'review'}
        title={dialog?.kind === 'review' ? `Review ${dialog.title}` : 'Review'}
        description="Reviews show a “Delivered order” label because only buyers who received the item can write one."
        fields={[
          {
            name: 'rating',
            label: 'Rating',
            type: 'select',
            options: [
              { value: '5', label: '5 · Excellent' },
              { value: '4', label: '4 · Good' },
              { value: '3', label: '3 · Okay' },
              { value: '2', label: '2 · Poor' },
              { value: '1', label: '1 · Very poor' },
            ],
          },
          { name: 'body', label: 'Your review (optional)', type: 'textarea', required: false },
        ]}
        submitLabel="Publish review"
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          if (dialog?.kind !== 'review') return
          await api('/reviews', { method: 'POST', body: { order_item_id: dialog.itemId, rating: Number(v.rating), body: String(v.body || '').trim() || null } })
          setToast('Thank you for your review.')
          reviews.reload()
        }}
      />
      <ActionDialog
        open={dialog?.kind === 'edit_review'}
        title={dialog?.kind === 'edit_review' ? `Edit review for ${dialog.title}` : 'Edit review'}
        description="Update your rating or review text."
        fields={[
          {
            name: 'rating',
            label: 'Rating',
            type: 'select',
            initial: dialog?.kind === 'edit_review' ? String(dialog.review.rating) : '5',
            options: [
              { value: '5', label: '5 · Excellent' },
              { value: '4', label: '4 · Good' },
              { value: '3', label: '3 · Okay' },
              { value: '2', label: '2 · Poor' },
              { value: '1', label: '1 · Very poor' },
            ],
          },
          {
            name: 'body',
            label: 'Your review (optional)',
            type: 'textarea',
            required: false,
            initial: dialog?.kind === 'edit_review' ? (dialog.review.body ?? '') : '',
          },
        ]}
        submitLabel="Save review"
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          if (dialog?.kind !== 'edit_review') return
          await api(`/reviews/${dialog.review.id}`, {
            method: 'PATCH',
            body: { rating: Number(v.rating), body: String(v.body || '').trim() || null },
          })
          setToast('Your review was updated.')
          reviews.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </>
  )
}

function Wishlist() {
  const wishlist = useWishlistOptional()
  const list = useApi((signal) => api<WishlistResponse>('/wishlist', { signal, query: { limit: 100 } }), [])
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  if (list.loading) return <Loading />
  if (list.error) return <ErrorState message={list.error} onRetry={list.reload} />
  const items = list.data?.items ?? []
  if (!items.length) {
    return (
      <EmptyState title="No saved products yet" action={<Link className="btn btn--small" to="/products">Browse products</Link>}>
        Tap “Save” on any product card or product page to keep track of it here.
      </EmptyState>
    )
  }

  const remove = async (productId: string) => {
    setBusyId(productId)
    setError(null)
    try {
      if (wishlist) await wishlist.remove(productId)
      else await api(`/wishlist/${productId}`, { method: 'DELETE' })
      list.reload()
      setToast('Removed from wishlist.')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <>
      {toast && <Toast message={toast} onDone={() => setToast(null)} />}
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="activity-list">
        {items.map((item) => (
          <li key={item.id} className="activity-card glass">
            <div className="activity-card__main">
              <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
                <ProductPhoto
                  url={item.primary_image_url}
                  width={56}
                  height={56}
                  alt={item.product_title}
                  fallback={<span className="small muted" aria-hidden="true">□</span>}
                />
                <div>
                  <h3><Link to={`/products/${item.product_slug}`}>{item.product_title}</Link></h3>
                  <p className="small muted">{item.seller_name} · {item.seller_city}</p>
                  <p className="small">{formatPKR(item.base_price_paisa)}</p>
                </div>
              </div>
              <div className="activity-card__side">
                <span className={`badge ${item.in_stock ? 'badge--green' : 'badge--red'}`}>
                  {item.in_stock ? 'In stock' : 'Out of stock'}
                </span>
                <button
                  type="button"
                  className="btn btn--ghost btn--small"
                  disabled={busyId === item.product_id}
                  onClick={() => void remove(item.product_id)}
                >
                  {busyId === item.product_id ? 'Removing…' : 'Remove'}
                </button>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

function Questions() {
  const { user } = useAuth()
  const list = useApi((signal) => api<Enquiry[]>('/enquiries/buyer', { signal, query: { limit: 25 } }), [])
  const [replyOpen, setReplyOpen] = useState<string | null>(null)
  const [replyBody, setReplyBody] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  if (list.loading) return <Loading />
  if (list.error) return <ErrorState message={list.error} onRetry={list.reload} />
  if (!list.data?.length) return <EmptyState title="No questions yet">Ask a seller from any product page with “Ask the seller a question”.</EmptyState>

  const markRead = async (enquiryId: string) => {
    setBusyId(enquiryId)
    setError(null)
    try {
      await api(`/enquiries/${enquiryId}/read`, { method: 'POST' })
      list.reload()
      setToast('Marked messages as read.')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  const sendReply = async (e: FormEvent, enquiryId: string) => {
    e.preventDefault()
    const body = replyBody.trim()
    if (!body) {
      setError('Please enter a message before sending.')
      return
    }
    setBusyId(enquiryId)
    setError(null)
    try {
      await api(`/enquiries/${enquiryId}/reply`, {
        method: 'POST',
        body: { message_body: body },
      })
      setReplyBody('')
      setReplyOpen(null)
      list.reload()
      setToast('Reply sent to seller.')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <>
      {toast && <Toast message={toast} onDone={() => setToast(null)} />}
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="activity-list">
        {list.data.map((q) => {
          const unreadCount = q.messages.filter((m) => m.sender_id !== user?.id && m.is_read === false).length
          const isReplying = replyOpen === q.id
          return (
            <li key={q.id} className="activity-card glass">
              <div className="activity-card__main">
                <div>
                  <h3>{q.subject}</h3>
                  {q.question_topic && (
                    <p className="small muted">
                      Topic: {q.question_topic}
                      {q.requested_attribute ? ` · ${q.requested_attribute}` : ''}
                      {q.confirmed_at ? ` · Confirmed ${formatDateTime(q.confirmed_at)}` : ''}
                    </p>
                  )}
                </div>
                <div className="activity-card__side">
                  {unreadCount > 0 && <span className="badge badge--amber">{unreadCount} unread</span>}
                  <StatusBadge value={q.status} />
                </div>
              </div>
              <ol className="thread">
                {q.messages.map((m) => (
                  <li key={m.id} className={m.sender_id === user?.id ? 'thread__msg thread__msg--me' : 'thread__msg'}>
                    <span className="thread__who">{m.sender_id === user?.id ? 'You' : 'Seller'} · {formatDateTime(m.created_at)}</span>
                    <p>{m.message_body}</p>
                  </li>
                ))}
              </ol>
              <div className="activity-card__actions">
                <button
                  type="button"
                  className="btn btn--small"
                  disabled={busyId === q.id}
                  onClick={() => {
                    setError(null)
                    setReplyOpen(isReplying ? null : q.id)
                    setReplyBody('')
                  }}
                >
                  {isReplying ? 'Cancel reply' : 'Reply'}
                </button>
                {unreadCount > 0 && (
                  <button
                    type="button"
                    className="btn btn--ghost btn--small"
                    disabled={busyId === q.id}
                    onClick={() => void markRead(q.id)}
                  >
                    {busyId === q.id ? 'Updating…' : 'Mark as read'}
                  </button>
                )}
              </div>
              {isReplying && (
                <form className="reply-form" onSubmit={(e) => void sendReply(e, q.id)} style={{ marginTop: 10 }}>
                  <p className="small muted">Contact details (phone numbers, emails, links) are automatically hidden to protect both parties.</p>
                  <textarea
                    rows={3}
                    maxLength={2000}
                    placeholder="Write your reply to the seller…"
                    value={replyBody}
                    onChange={(e) => setReplyBody(e.target.value)}
                    disabled={busyId === q.id}
                    style={{ width: '100%', marginTop: 6 }}
                  />
                  <div style={{ marginTop: 8 }}>
                    <button type="submit" className="btn btn--small" disabled={busyId === q.id}>
                      {busyId === q.id ? 'Sending…' : 'Send reply'}
                    </button>
                  </div>
                </form>
              )}
            </li>
          )
        })}
      </ul>
    </>
  )
}

function Offers() {
  const { user } = useAuth()
  const list = useApi((signal) => api<BargainSession[]>('/bargains/buyer', { signal, query: { limit: 25 } }), [])
  const [counterOpen, setCounterOpen] = useState<string | null>(null)
  const [counterPkr, setCounterPkr] = useState('')
  const [counterNote, setCounterNote] = useState('')
  const [confirm, setConfirm] = useState<{ session: BargainSession; action: 'accept' | 'reject' | 'cancel' } | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  if (list.loading) return <Loading />
  if (list.error) return <ErrorState message={list.error} onRetry={list.reload} />
  if (!list.data?.length) return <EmptyState title="No price offers yet">Products marked “Seller accepts offers” can be bargained on.</EmptyState>

  const submitRespond = async (
    sessionId: string,
    payload: { action: 'accept' | 'counter' | 'reject'; counter_price_paisa?: number; note?: string },
  ) => {
    setBusyId(sessionId)
    setError(null)
    try {
      await api<BargainSession>(`/bargains/${sessionId}/respond`, { method: 'POST', body: payload })
      setCounterOpen(null)
      setCounterPkr('')
      setCounterNote('')
      setConfirm(null)
      list.reload()
      setToast(
        payload.action === 'accept'
          ? 'Counteroffer accepted! Add the product to your cart to checkout at the agreed price.'
          : payload.action === 'counter'
            ? 'Counteroffer sent to seller.'
            : 'Offer rejected.',
      )
    } catch (err) {
      setError(errorMessage(err))
      setConfirm(null)
    } finally {
      setBusyId(null)
    }
  }

  const submitCancel = async (sessionId: string) => {
    setBusyId(sessionId)
    setError(null)
    try {
      await api<BargainSession>(`/bargains/${sessionId}/cancel`, { method: 'POST' })
      setConfirm(null)
      list.reload()
      setToast('Bargain offer cancelled.')
    } catch (err) {
      setError(errorMessage(err))
      setConfirm(null)
    } finally {
      setBusyId(null)
    }
  }

  const handleCounterSubmit = async (e: FormEvent, s: BargainSession) => {
    e.preventDefault()
    const paisa = rupeesToPaisa(counterPkr)
    if (!paisa || paisa <= 0) {
      setError('Enter a valid counteroffer amount in PKR.')
      return
    }
    if (paisa >= s.original_price_paisa) {
      setError(`Counteroffer must be lower than the listed price (${formatPKR(s.original_price_paisa)}).`)
      return
    }
    await submitRespond(s.id, {
      action: 'counter',
      counter_price_paisa: paisa,
      note: counterNote.trim() || undefined,
    })
  }

  return (
    <>
      {toast && <Toast message={toast} onDone={() => setToast(null)} />}
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="activity-list">
        {list.data.map((s) => {
          const latest = s.offers[s.offers.length - 1]
          const isOpen = s.status === 'pending' || s.status === 'countered'
          const isExpired = Boolean(s.expires_at && new Date(s.expires_at).getTime() <= Date.now())
          const canRespondToSeller = Boolean(isOpen && !isExpired && latest && latest.sender_id !== user?.id)
          const canCancel = Boolean(isOpen && !isExpired)
          const isCountering = counterOpen === s.id

          return (
            <li key={s.id} className="activity-card glass">
              <div className="activity-card__main">
                <div>
                  <h3>Listed at {formatPKR(s.original_price_paisa)}</h3>
                  <p className="small muted">
                    Latest offer {latest ? formatPKR(latest.offered_price_paisa) : '—'} · {formatDateTime(s.created_at)}
                    {s.expires_at ? ` · Expires ${formatDateTime(s.expires_at)}` : ''}
                  </p>
                </div>
                <div className="activity-card__side">
                  {s.final_agreed_price_paisa ? <strong>Agreed {formatPKR(s.final_agreed_price_paisa)}</strong> : null}
                  <StatusBadge value={s.status} />
                </div>
              </div>

              {s.offers.length > 0 && (
                <ol className="thread">
                  {s.offers.map((o) => (
                    <li key={o.id} className={o.sender_id === user?.id ? 'thread__msg thread__msg--me' : 'thread__msg'}>
                      <span className="thread__who">
                        {o.sender_id === user?.id ? 'You' : 'Seller'} · {formatPKR(o.offered_price_paisa)} · {formatDateTime(o.created_at)}
                      </span>
                      {o.note && <p>{o.note}</p>}
                    </li>
                  ))}
                </ol>
              )}

              {(canRespondToSeller || canCancel) && (
                <div className="activity-card__actions">
                  {canRespondToSeller && (
                    <>
                      <button
                        type="button"
                        className="btn btn--small"
                        disabled={busyId === s.id}
                        onClick={() => setConfirm({ session: s, action: 'accept' })}
                      >
                        Accept {formatPKR(latest!.offered_price_paisa)}
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost btn--small"
                        disabled={busyId === s.id}
                        onClick={() => {
                          setError(null)
                          setCounterOpen(isCountering ? null : s.id)
                          setCounterPkr('')
                          setCounterNote('')
                        }}
                      >
                        {isCountering ? 'Close counter' : 'Counteroffer'}
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost btn--small"
                        disabled={busyId === s.id}
                        onClick={() => setConfirm({ session: s, action: 'reject' })}
                      >
                        Reject
                      </button>
                    </>
                  )}
                  {canCancel && (
                    <button
                      type="button"
                      className="btn btn--ghost btn--small"
                      disabled={busyId === s.id}
                      onClick={() => setConfirm({ session: s, action: 'cancel' })}
                    >
                      Cancel offer
                    </button>
                  )}
                </div>
              )}

              {isCountering && (
                <form className="reply-form" onSubmit={(e) => void handleCounterSubmit(e, s)} style={{ marginTop: 10 }}>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                    <input
                      type="number"
                      min={1}
                      step={1}
                      placeholder="Counter price (PKR)"
                      value={counterPkr}
                      onChange={(e) => setCounterPkr(e.target.value)}
                      disabled={busyId === s.id}
                      style={{ maxWidth: 180 }}
                    />
                    <input
                      type="text"
                      maxLength={255}
                      placeholder="Optional note"
                      value={counterNote}
                      onChange={(e) => setCounterNote(e.target.value)}
                      disabled={busyId === s.id}
                      style={{ flex: 1, minWidth: 160 }}
                    />
                    <button type="submit" className="btn btn--small" disabled={busyId === s.id}>
                      {busyId === s.id ? 'Sending…' : 'Send counteroffer'}
                    </button>
                  </div>
                </form>
              )}
            </li>
          )
        })}
      </ul>

      <ActionDialog
        open={Boolean(confirm)}
        title={
          confirm?.action === 'accept'
            ? 'Accept seller counteroffer?'
            : confirm?.action === 'reject'
              ? 'Reject this counteroffer?'
              : 'Cancel your bargain offer?'
        }
        description={
          confirm?.action === 'accept'
            ? `You are agreeing to buy at ${formatPKR(
                confirm.session.offers[confirm.session.offers.length - 1]?.offered_price_paisa ?? 0,
              )}. After accepting, add the item to your cart and complete checkout.`
            : confirm?.action === 'reject'
              ? 'Rejecting will close this negotiation session permanently.'
              : 'Cancelling will withdraw your pending offer and close this session.'
        }
        fields={[]}
        submitLabel={
          confirm?.action === 'accept'
            ? 'Accept offer'
            : confirm?.action === 'reject'
              ? 'Reject offer'
              : 'Cancel offer'
        }
        danger={confirm?.action !== 'accept'}
        onClose={() => setConfirm(null)}
        onSubmit={async () => {
          if (!confirm) return
          if (confirm.action === 'cancel') await submitCancel(confirm.session.id)
          else await submitRespond(confirm.session.id, { action: confirm.action })
        }}
      />
    </>
  )
}

const NOTIF_PAGE_SIZE = 20

function Notifications() {
  const [items, setItems] = useState<AppNotification[]>([])
  const [offset, setOffset] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const loadPage = useCallback(async (nextOffset: number, append: boolean) => {
    if (append) setLoadingMore(true)
    else setLoading(true)
    setError(null)
    try {
      const batch = await api<AppNotification[]>('/notifications', {
        query: { limit: NOTIF_PAGE_SIZE, offset: nextOffset },
      })
      setItems((cur) => (append ? [...cur, ...batch.filter((n) => !cur.some((x) => x.id === n.id))] : batch))
      setOffset(nextOffset + batch.length)
      setHasMore(batch.length === NOTIF_PAGE_SIZE)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
      setLoadingMore(false)
    }
  }, [])

  useEffect(() => {
    void loadPage(0, false)
  }, [loadPage])

  const markAllRead = async () => {
    try {
      await api('/notifications/read-all', { method: 'POST' })
      setItems((cur) => cur.map((n) => ({ ...n, is_read: true })))
      window.dispatchEvent(new Event('pakfind:notifications-updated'))
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const markOneRead = async (id: string) => {
    try {
      await api(`/notifications/${id}/read`, { method: 'PATCH' })
      setItems((cur) => cur.map((n) => (n.id === id ? { ...n, is_read: true } : n)))
      window.dispatchEvent(new Event('pakfind:notifications-updated'))
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  if (loading) return <Loading />
  if (error && !items.length) return <ErrorState message={error} onRetry={() => void loadPage(0, false)} />
  if (!items.length) return <EmptyState title="No notifications">You are all caught up.</EmptyState>
  const unread = items.filter((n) => !n.is_read).length

  return (
    <>
      {error && <Notice tone="error">{error}</Notice>}
      {unread > 0 && (
        <button type="button" className="btn btn--ghost btn--small" onClick={() => void markAllRead()}>
          Mark all {unread} as read
        </button>
      )}
      <ul className="activity-list">
        {items.map((n) => (
          <li key={n.id} className={`activity-card glass${n.is_read ? '' : ' activity-card--unread'}`}>
            <div className="activity-card__main">
              <div>
                <h3>{n.title}</h3>
                <p className="small">{n.message}</p>
                <p className="small muted">{formatDateTime(n.created_at)}</p>
              </div>
              {!n.is_read && (
                <button type="button" className="btn btn--ghost btn--small" onClick={() => void markOneRead(n.id)}>
                  Mark read
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {hasMore && (
        <div style={{ marginTop: 12 }}>
          <button
            type="button"
            className="btn btn--ghost btn--small"
            disabled={loadingMore}
            onClick={() => void loadPage(offset, true)}
          >
            {loadingMore ? 'Loading more…' : 'Load more'}
          </button>
        </div>
      )}
    </>
  )
}

function SavedAddresses() {
  const { data, loading, error, reload } = useApi((signal) => api<SavedAddress[]>('/addresses', { signal }), [])
  const [dialog, setDialog] = useState<'create' | SavedAddress | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const setDefault = async (id: string) => {
    setBusyId(id)
    setActionError(null)
    try {
      await api(`/addresses/${id}/default`, { method: 'POST' })
      setToast('Default delivery address updated.')
      reload()
    } catch (err) {
      setActionError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  const remove = async (id: string) => {
    setBusyId(id)
    setActionError(null)
    try {
      await api(`/addresses/${id}`, { method: 'DELETE' })
      setToast('Address deleted.')
      reload()
    } catch (err) {
      setActionError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={reload} />

  const editing = dialog && dialog !== 'create' ? dialog : null
  return (
    <>
      {actionError && <Notice tone="error">{actionError}</Notice>}
      <div style={{ marginBottom: 12 }}>
        <button type="button" className="btn btn--small" onClick={() => setDialog('create')}>
          + Add delivery address
        </button>
      </div>
      {data && data.length > 0 ? (
        <ul className="activity-list">
          {data.map((a) => (
            <li key={a.id} className="activity-card glass">
              <div className="activity-card__main">
                <div>
                  <h3>
                    {a.label} {a.is_default && <span className="badge badge--green">Default</span>}
                  </h3>
                  <p className="small">
                    <strong>{a.recipient_name}</strong> · {a.phone_number}
                  </p>
                  <p className="small muted">
                    {a.address_line}, {a.area}, {a.city}
                    {a.postal_code ? ` (${a.postal_code})` : ''}
                  </p>
                </div>
                <div className="row-actions">
                  {!a.is_default && (
                    <button type="button" className="btn btn--ghost btn--small" disabled={busyId === a.id} onClick={() => void setDefault(a.id)}>
                      Set default
                    </button>
                  )}
                  <button type="button" className="btn btn--ghost btn--small" onClick={() => setDialog(a)}>
                    Edit
                  </button>
                  <button type="button" className="btn btn--ghost btn--small" disabled={busyId === a.id} onClick={() => void remove(a.id)}>
                    Delete
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title="No saved addresses">
          Save your home or office address once so checkout fills it automatically.
        </EmptyState>
      )}
      <ActionDialog
        open={Boolean(dialog)}
        title={editing ? `Edit ${editing.label}` : 'Add delivery address'}
        fields={[
          { name: 'label', label: 'Label (e.g. Home, Office)', initial: editing?.label ?? 'Home' },
          { name: 'recipient_name', label: 'Recipient name', initial: editing?.recipient_name ?? '' },
          { name: 'phone_number', label: 'Mobile number', initial: editing?.phone_number ?? '' },
          { name: 'city', label: 'City', initial: editing?.city ?? '' },
          { name: 'area', label: 'Area', initial: editing?.area ?? '' },
          { name: 'address_line', label: 'Full address', type: 'textarea', initial: editing?.address_line ?? '' },
          { name: 'postal_code', label: 'Postal code (optional)', required: false, initial: editing?.postal_code ?? '' },
          { name: 'is_default', label: 'Make this my default address', type: 'checkbox', initial: editing?.is_default ?? false },
        ]}
        submitLabel={editing ? 'Save address' : 'Add address'}
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          const body = {
            label: String(v.label).trim(),
            recipient_name: String(v.recipient_name).trim(),
            phone_number: String(v.phone_number).trim(),
            city: String(v.city).trim(),
            area: String(v.area).trim(),
            address_line: String(v.address_line).trim(),
            postal_code: String(v.postal_code || '').trim() || null,
            is_default: Boolean(v.is_default),
          }
          if (editing) {
            await api(`/addresses/${editing.id}`, { method: 'PATCH', body })
            setToast('Address updated.')
          } else {
            await api('/addresses', { method: 'POST', body })
            setToast('Address saved.')
          }
          reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </>
  )
}

function RecentlyViewed() {
  const { data, loading, error, reload } = useApi(
    (signal) => api<RecentlyViewedItem[]>('/products/recently-viewed', { signal, query: { limit: 20 } }),
    [],
  )
  const [busy, setBusy] = useState(false)

  const clearAll = async () => {
    setBusy(true)
    try {
      await api('/products/recently-viewed', { method: 'DELETE' })
      reload()
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={reload} />
  if (!data || data.length === 0) {
    return (
      <EmptyState title="No recently viewed products" action={<Link className="btn btn--small" to="/products">Browse products</Link>}>
        Products you open while signed in appear here so you can return to them easily.
      </EmptyState>
    )
  }

  return (
    <>
      <div style={{ marginBottom: 12 }}>
        <button type="button" className="btn btn--ghost btn--small" disabled={busy} onClick={() => void clearAll()}>
          {busy ? 'Clearing…' : 'Clear history'}
        </button>
      </div>
      <ul className="activity-list">
        {data.map((item) => (
          <li key={item.id} className="activity-card glass">
            <div className="activity-card__main">
              <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
                <ProductPhoto url={item.primary_image_url ?? null} width={56} height={56} fallback={<CategoryArt size={28} />} />
                <div>
                  <h3>
                    <Link to={`/products/${item.product_slug}`}>{item.product_title}</Link>
                  </h3>
                  <p className="small muted">
                    {formatPKR(item.base_price_paisa)} · Viewed {formatDateTime(item.viewed_at)}
                  </p>
                </div>
              </div>
              <span className={`badge ${item.in_stock ? 'badge--green' : 'badge--red'}`}>
                {item.in_stock ? 'In stock' : 'Out of stock'}
              </span>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

const TABS: { key: Tab; label: string }[] = [
  { key: 'orders', label: 'My orders' },
  { key: 'wishlist', label: 'Saved' },
  { key: 'addresses', label: 'Addresses' },
  { key: 'recent', label: 'Recently viewed' },
  { key: 'questions', label: 'My questions' },
  { key: 'offers', label: 'My offers' },
  { key: 'notifications', label: 'Notifications' },
]

/** Shopper activity on the account page; every list comes from the buyer endpoints. */
export function AccountActivity() {
  const [tab, setTab] = useState<Tab>('orders')
  return (
    <section className="account__activity" aria-labelledby="activity-title">
      <h2 id="activity-title">My shopping</h2>
      <div className="lens-tabs" role="tablist" aria-label="Shopping activity">
        {TABS.map((t) => (
          <button key={t.key} type="button" role="tab" className="lens-tab" aria-selected={tab === t.key} aria-controls="activity-panel" onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>
      <div id="activity-panel" role="tabpanel" className="account__activity-panel" key={tab}>
        {tab === 'orders' ? (
          <Orders />
        ) : tab === 'wishlist' ? (
          <Wishlist />
        ) : tab === 'addresses' ? (
          <SavedAddresses />
        ) : tab === 'recent' ? (
          <RecentlyViewed />
        ) : tab === 'questions' ? (
          <Questions />
        ) : tab === 'offers' ? (
          <Offers />
        ) : (
          <Notifications />
        )}
      </div>
    </section>
  )
}
