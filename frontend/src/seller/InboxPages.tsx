import { useMemo, useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import type { BargainAdviseResponse } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { ActionDialog, AdminPage, Pager, PAGE_SIZE, StatusBadge, Toast } from '../admin/common'
import { EmptyState, ErrorState, Loading, Notice } from '../components/States'
import { formatDateTime, formatPKR, rupeesToPaisa } from '../lib/format'
import { useApi } from '../lib/useApi'
import type { AppNotification, BargainSession, Enquiry, SellerProduct } from './types'

/** Product titles for the seller's own products (enquiries and bargains only carry product ids). */
function useProductTitles(): Record<string, string> {
  const products = useApi((signal) => api<SellerProduct[]>('/products/me', { signal, query: { limit: 200 } }), [])
  return useMemo(() => Object.fromEntries((products.data ?? []).map((p) => [p.id, p.title])), [products.data])
}

function EnquiryThread({ enquiry, me, onReplied }: { enquiry: Enquiry; me: string; onReplied: () => void }) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!text.trim()) return setError('Write a reply first.')
    setBusy(true)
    setError(null)
    try {
      await api(`/enquiries/${enquiry.id}/reply`, { method: 'POST', body: { message_body: text.trim() } })
      setText('')
      onReplied()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  const confirmAndReply = async (available: boolean | null) => {
    const body = text.trim() || (available ? 'Yes, this item is currently in stock and ready to ship.' : 'Sorry, this item is currently out of stock.')
    setBusy(true)
    setError(null)
    try {
      await api(`/enquiries/${enquiry.id}/confirm`, {
        method: 'POST',
        body: { confirmed_available: available, message_body: body },
      })
      setText('')
      onReplied()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="record__details">
      {enquiry.question_topic && (
        <p className="small muted">
          Topic: <strong>{enquiry.question_topic}</strong>
          {enquiry.requested_attribute ? ` · Requested: ${enquiry.requested_attribute}` : ''}
          {enquiry.confirmed_at ? ` · Confirmed ${formatDateTime(enquiry.confirmed_at)}` : ''}
        </p>
      )}
      <ol className="thread">
        {enquiry.messages.map((m) => (
          <li key={m.id} className={m.sender_id === me ? 'thread__msg thread__msg--me' : 'thread__msg'}>
            <span className="thread__who">{m.sender_id === me ? 'You' : 'Customer'} · {formatDateTime(m.created_at)}</span>
            <p>{m.message_body}</p>
          </li>
        ))}
      </ol>
      {error && <Notice tone="error">{error}</Notice>}
      <form onSubmit={submit} className="thread__form" noValidate>
        <label className="visually-hidden" htmlFor={`reply-${enquiry.id}`}>Your reply</label>
        <textarea id={`reply-${enquiry.id}`} className="input" placeholder="Answer the customer's question" value={text} onChange={(e) => setText(e.target.value)} />
        <div className="row-actions">
          <button type="submit" className="btn btn--small" disabled={busy}>{busy ? 'Sending…' : 'Send reply'}</button>
          <button type="button" className="btn btn--soft btn--small" disabled={busy} onClick={() => confirmAndReply(true)}>
            Confirm in stock &amp; reply
          </button>
          <button type="button" className="btn btn--ghost btn--small" disabled={busy} onClick={() => confirmAndReply(false)}>
            Mark unavailable &amp; reply
          </button>
        </div>
      </form>
      <p className="small muted">Phone numbers, e-mail addresses and links in messages are hidden by PakFind to keep both sides safe.</p>
    </div>
  )
}

export function EnquiriesPage() {
  const { user } = useAuth()
  const titles = useProductTitles()
  const [offset, setOffset] = useState(0)
  const [openId, setOpenId] = useState<string | null>(null)
  const list = useApi((signal) => api<Enquiry[]>('/enquiries/seller', { signal, query: { limit: PAGE_SIZE, offset } }), [offset])
  return (
    <AdminPage title="Customer enquiries" intro="Questions shoppers asked about your products. Quick, clear answers turn questions into orders.">
      {list.loading ? (
        <Loading />
      ) : list.error ? (
        <ErrorState message={list.error} onRetry={list.reload} />
      ) : list.data && list.data.length ? (
        <>
          <ul className="record-list">
            {list.data.map((q) => {
              const last = q.messages[q.messages.length - 1]
              const waiting = last && last.sender_id !== user?.id
              return (
                <li key={q.id} className="record">
                  <div className="record__main">
                    <div>
                      <h3>{q.subject}</h3>
                      <p className="small muted">{titles[q.product_id] ?? 'Your product'} · {formatDateTime(q.created_at)} · {q.messages.length} messages</p>
                    </div>
                    <div className="row-actions">
                      {waiting ? <span className="badge badge--amber">Awaiting your reply</span> : <StatusBadge value={q.status} />}
                      <button type="button" className="btn btn--ghost btn--small" aria-expanded={openId === q.id} onClick={() => setOpenId(openId === q.id ? null : q.id)}>
                        {openId === q.id ? 'Close' : 'Open'}
                      </button>
                    </div>
                  </div>
                  {openId === q.id && user && <EnquiryThread enquiry={q} me={user.id} onReplied={list.reload} />}
                </li>
              )
            })}
          </ul>
          <Pager offset={offset} count={list.data.length} onChange={setOffset} />
        </>
      ) : (
        <EmptyState title="No enquiries yet">When a shopper asks about one of your products, the question appears here.</EmptyState>
      )}
    </AdminPage>
  )
}

export function BargainsPage() {
  const { user } = useAuth()
  const titles = useProductTitles()
  const [offset, setOffset] = useState(0)
  const [target, setTarget] = useState<{ s: BargainSession; action: 'accept' | 'counter' | 'reject'; priceInitial?: string; noteInitial?: string } | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [adviceBySession, setAdviceBySession] = useState<Record<string, BargainAdviseResponse>>({})
  const [adviceBusyId, setAdviceBusyId] = useState<string | null>(null)
  const [adviceError, setAdviceError] = useState<string | null>(null)
  const list = useApi((signal) => api<BargainSession[]>('/bargains/seller', { signal, query: { limit: PAGE_SIZE, offset } }), [offset])
  const finalStatuses = ['accepted', 'rejected', 'expired', 'used', 'cancelled']

  const loadAdvice = async (s: BargainSession) => {
    const latest = s.offers[s.offers.length - 1]
    setAdviceBusyId(s.id)
    setAdviceError(null)
    try {
      const res = await api<BargainAdviseResponse>('/bargains/assistant/advise', {
        method: 'POST',
        body: {
          role: 'seller',
          product_id: s.product_id,
          variant_id: s.variant_id ?? null,
          session_id: s.id,
          incoming_offer_paisa: latest?.offered_price_paisa,
          tone: 'polite',
        },
      })
      setAdviceBySession((cur) => ({ ...cur, [s.id]: res }))
    } catch (err) {
      setAdviceError(errorMessage(err))
    } finally {
      setAdviceBusyId(null)
    }
  }

  return (
    <AdminPage title="Bargaining requests" intro="Price offers from shoppers. Accept, reject or send a counter-offer. An accepted price is reserved for that shopper.">
      {adviceError && <p className="error small" role="alert">{adviceError}</p>}
      {list.loading ? (
        <Loading />
      ) : list.error ? (
        <ErrorState message={list.error} onRetry={list.reload} />
      ) : list.data && list.data.length ? (
        <>
          <ul className="record-list">
            {list.data.map((s) => {
              const latest = s.offers[s.offers.length - 1]
              const theirTurn = latest && latest.sender_id === user?.id
              const open = !finalStatuses.includes(s.status)
              const advice = adviceBySession[s.id]
              return (
                <li key={s.id} className="record">
                  <div className="record__main">
                    <div>
                      <h3>{titles[s.product_id] ?? 'Your product'}</h3>
                      <p className="small muted">
                        Listed at {formatPKR(s.original_price_paisa)} · latest offer {latest ? formatPKR(latest.offered_price_paisa) : '—'} by {theirTurn ? 'you' : 'the shopper'}
                        {s.expires_at ? ` · expires ${formatDateTime(s.expires_at)}` : ''}
                      </p>
                      {s.final_agreed_price_paisa ? <p className="small">Agreed price: <strong>{formatPKR(s.final_agreed_price_paisa)}</strong></p> : null}
                    </div>
                    <StatusBadge value={s.status} />
                  </div>
                  {open && (
                    <div className="row-actions">
                      {!theirTurn && (
                        <>
                          <button type="button" className="btn btn--small" onClick={() => setTarget({ s, action: 'accept' })}>Accept offer</button>
                          <button type="button" className="btn btn--soft btn--small" onClick={() => setTarget({ s, action: 'counter' })}>Counter-offer</button>
                        </>
                      )}
                      <button type="button" className="btn btn--ghost btn--small" onClick={() => setTarget({ s, action: 'reject' })}>Reject</button>
                      <button type="button" className="btn btn--ghost btn--small" disabled={adviceBusyId === s.id} onClick={() => void loadAdvice(s)}>
                        {adviceBusyId === s.id ? 'Getting AI advice…' : 'Get AI advice'}
                      </button>
                      {theirTurn && <span className="small muted">Waiting for the shopper to answer your offer.</span>}
                    </div>
                  )}
                  {advice && (
                    <div className="reply-box" style={{ marginTop: 10, display: 'grid', gap: 6 }}>
                      <p className="small muted" style={{ margin: 0 }}>
                        <span className={`badge ${advice.ai_capability_status === 'pending_external_ai' ? 'badge--amber' : 'badge--green'}`}>
                          {advice.ai_capability_status === 'pending_external_ai' ? 'Deterministic advisor (external AI pending)' : advice.provider_name}
                        </span>{' '}
                        · Advisory only (no offer accepted or sent automatically)
                      </p>
                      <p className="small" style={{ margin: 0 }}><strong>{advice.price_assessment}</strong></p>
                      <p className="small" style={{ margin: 0 }}>{advice.strategy_explanation}</p>
                      {advice.suggested_offer_paisa != null && (
                        <p className="small" style={{ margin: 0 }}>Suggested counter: <strong>{formatPKR(advice.suggested_offer_paisa)}</strong></p>
                      )}
                      {advice.draft_messages.map((draft, idx) => (
                        <div key={idx} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                          <span className="small muted">“{draft}”</span>
                          {!theirTurn && open && (
                            <button
                              type="button"
                              className="btn btn--ghost btn--small"
                              onClick={() =>
                                setTarget({
                                  s,
                                  action: 'counter',
                                  priceInitial: advice.suggested_offer_paisa ? String(Math.round(advice.suggested_offer_paisa / 100)) : '',
                                  noteInitial: draft,
                                })
                              }
                            >
                              Use in counter-offer
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
          <Pager offset={offset} count={list.data.length} onChange={setOffset} />
        </>
      ) : (
        <EmptyState title="No offers yet">Shoppers can send offers on products where bargaining is switched on.</EmptyState>
      )}
      <ActionDialog
        open={Boolean(target)}
        title={target?.action === 'accept' ? 'Accept this offer?' : target?.action === 'counter' ? 'Send a counter-offer' : 'Reject this offer?'}
        description={
          target?.action === 'accept'
            ? `The shopper can buy at ${formatPKR(target.s.offers[target.s.offers.length - 1]?.offered_price_paisa)}.`
            : target?.action === 'reject'
              ? 'The negotiation ends. The shopper can still buy at the listed price.'
              : 'Suggest a price between their offer and your listed price.'
        }
        fields={
          target?.action === 'counter'
            ? [
                { name: 'price', label: 'Your price (Rs)', initial: target.priceInitial ?? '' },
                { name: 'note', label: 'Note (optional)', required: false, initial: target.noteInitial ?? '' },
              ]
            : [{ name: 'note', label: 'Note (optional)', required: false }]
        }
        danger={target?.action === 'reject'}
        submitLabel={target?.action === 'accept' ? 'Accept offer' : target?.action === 'counter' ? 'Send counter-offer' : 'Reject offer'}
        onClose={() => setTarget(null)}
        onSubmit={async (v) => {
          if (!target) return
          const body: Record<string, unknown> = { action: target.action, note: String(v.note || '') || null }
          if (target.action === 'counter') {
            const p = rupeesToPaisa(String(v.price))
            if (p === null) throw new Error('Enter the price in rupees.')
            body.counter_price_paisa = p
          }
          await api(`/bargains/${target.s.id}/respond`, { method: 'POST', body })
          setToast(target.action === 'accept' ? 'Offer accepted.' : target.action === 'counter' ? 'Counter-offer sent.' : 'Offer rejected.')
          list.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

export function NotificationsPage({ title = 'Notifications' }: { title?: string }) {
  const list = useApi((signal) => api<AppNotification[]>('/notifications', { signal, query: { limit: 100 } }), [])
  const [error, setError] = useState<string | null>(null)
  const markAll = async () => {
    setError(null)
    try {
      await api('/notifications/read-all', { method: 'POST' })
      list.reload()
    } catch (err) {
      setError(errorMessage(err))
    }
  }
  const markOne = async (id: string) => {
    try {
      await api(`/notifications/${id}/read`, { method: 'PATCH' })
      list.reload()
    } catch (err) {
      setError(errorMessage(err))
    }
  }
  const unread = (list.data ?? []).filter((n) => !n.is_read).length
  return (
    <AdminPage
      title={title}
      intro="Updates about orders, offers, enquiries and your account."
      actions={unread > 0 ? <button type="button" className="btn btn--ghost btn--small" onClick={markAll}>Mark all as read</button> : undefined}
    >
      {error && <Notice tone="error">{error}</Notice>}
      {list.loading ? (
        <Loading />
      ) : list.error ? (
        <ErrorState message={list.error} onRetry={list.reload} />
      ) : list.data && list.data.length ? (
        <ul className="record-list">
          {list.data.map((n) => (
            <li key={n.id} className={`record notif${n.is_read ? '' : ' notif--unread'}`}>
              <div className="record__main">
                <div>
                  <h3>{n.title}</h3>
                  <p className="small">{n.message}</p>
                  <p className="small muted">{formatDateTime(n.created_at)}</p>
                </div>
                {!n.is_read && (
                  <button type="button" className="btn btn--ghost btn--small" onClick={() => markOne(n.id)}>Mark read</button>
                )}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title="No notifications">You are all caught up.</EmptyState>
      )}
    </AdminPage>
  )
}
