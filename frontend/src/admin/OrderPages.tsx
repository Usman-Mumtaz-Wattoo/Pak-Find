import { Fragment, useState } from 'react'
import { api } from '../api/client'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatDate, formatDateTime, formatPKR, humanize, rupeesToPaisa } from '../lib/format'
import { useApi } from '../lib/useApi'
import { ActionDialog, AdminPage, PAGE_SIZE, Pager, StatusBadge, Toast, shortId } from './common'
import type { AuditEntry, CommissionPayment, Dispute, Order, PlatformCommission, ProductReport, Refund, ReviewReport } from './types'

const ORDER_STATUSES = ['pending_payment', 'confirmed', 'processing', 'shipped', 'out_for_delivery', 'ready_for_pickup', 'delivered', 'cancelled']
const PAYMENT_STATUSES = ['pending', 'collected', 'voided', 'refund_due', 'partial_refund_due', 'refunded', 'partially_refunded', 'unverified']
const PAYMENT_METHODS = [
  { value: 'bank_transfer', label: 'Bank transfer' },
  { value: 'mobile_wallet', label: 'Mobile wallet' },
  { value: 'cash_deposit', label: 'Cash deposit' },
  { value: 'other', label: 'Other' },
]
const today = () => new Date().toISOString().slice(0, 10)

export function OrdersPage() {
  const [status, setStatus] = useState('')
  const [payment, setPayment] = useState('')
  const [number, setNumber] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [open, setOpen] = useState<string | null>(null)
  const [action, setAction] = useState<{ order: Order; kind: 'override' | 'reissue' } | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const orders = useApi(
    (signal) =>
      api<Order[]>('/admin/orders', {
        signal,
        query: { status: status || undefined, payment_status: payment || undefined, order_number: search || undefined, limit: PAGE_SIZE, offset },
      }),
    [status, payment, search, offset],
  )
  return (
    <AdminPage title="Orders" intro="Monitor orders across all sellers. Delivery can only be confirmed by the buyer’s code, or here with a written reason.">
      <form className="toolbar" onSubmit={(e) => { e.preventDefault(); setOffset(0); setSearch(number.trim()) }}>
        <label className="visually-hidden" htmlFor="o-num">Order number</label>
        <input id="o-num" className="input" placeholder="Order number" value={number} onChange={(e) => setNumber(e.target.value)} />
        <label className="visually-hidden" htmlFor="o-status">Order status</label>
        <select id="o-status" className="input" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0) }}>
          <option value="">Any order status</option>
          {ORDER_STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
        </select>
        <label className="visually-hidden" htmlFor="o-pay">Payment status</label>
        <select id="o-pay" className="input" value={payment} onChange={(e) => { setPayment(e.target.value); setOffset(0) }}>
          <option value="">Any payment status</option>
          {PAYMENT_STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
        </select>
        <button className="btn btn--small" type="submit">Search</button>
      </form>
      {orders.loading ? <Loading /> : orders.error ? <ErrorState message={orders.error} onRetry={orders.reload} /> : orders.data && orders.data.length ? (
        <>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Order</th><th>Placed</th><th>Status</th><th>Payment</th><th>Delivery to</th><th className="num">Total</th><th><span className="visually-hidden">Details</span></th></tr></thead>
              <tbody>
                {orders.data.map((o) => (
                  <Fragment key={o.id}>
                    <tr>
                      <td><strong>{o.order_number}</strong><div className="muted small">{humanize(o.fulfilment_method ?? 'delivery')}</div></td>
                      <td>{formatDateTime(o.created_at)}</td>
                      <td><StatusBadge value={o.status} /></td>
                      <td><StatusBadge value={o.payment_status} /></td>
                      <td>{o.shipping_area ? `${o.shipping_area}, ${o.shipping_city}` : '—'}</td>
                      <td className="num">{formatPKR(o.total_amount_paisa)}</td>
                      <td>
                        <button type="button" className="link-button" aria-expanded={open === o.id} onClick={() => setOpen(open === o.id ? null : o.id)}>
                          {open === o.id ? 'Hide' : 'Details'}
                        </button>
                      </td>
                    </tr>
                    {open === o.id && (
                      <tr className="row-details">
                        <td colSpan={7}>
                          <ul className="plain-list">
                            {(o.items ?? []).map((i) => (
                              <li key={i.id}>{i.quantity} × {i.product_title}{i.variant_title ? ` (${i.variant_title})` : ''} — {formatPKR(i.total_price_paisa)}</li>
                            ))}
                          </ul>
                          <p className="small">Subtotal {formatPKR(o.subtotal_paisa)}, delivery {formatPKR(o.delivery_fee_paisa)}. Contact {o.contact_phone}. {o.shipping_address}</p>
                          {(o.status === 'out_for_delivery' || o.status === 'ready_for_pickup') && (
                            <div className="row-actions">
                              <button type="button" className="btn btn--small btn--ghost" onClick={() => setAction({ order: o, kind: 'reissue' })}>Allow a new delivery code</button>
                              <button type="button" className="btn btn--small btn--danger" onClick={() => setAction({ order: o, kind: 'override' })}>Confirm delivery without code</button>
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <Pager offset={offset} count={orders.data.length} onChange={setOffset} />
        </>
      ) : <EmptyState title="No orders match" />}
      <ActionDialog
        open={Boolean(action)}
        title={action?.kind === 'override' ? `Confirm delivery of ${action.order.order_number}` : `New delivery code for ${action?.order.order_number}`}
        description={action?.kind === 'override' ? 'Use only with evidence that the buyer received the order (for example a courier proof). This is recorded in the audit log.' : 'The buyer can then generate a fresh code, for example after 5 wrong entries.'}
        fields={[{ name: 'reason', label: 'Reason and evidence', type: 'textarea', minLength: 10 }]}
        submitLabel={action?.kind === 'override' ? 'Confirm delivery' : 'Allow new code'}
        danger={action?.kind === 'override'}
        onClose={() => setAction(null)}
        onSubmit={async (v) => {
          const path = action!.kind === 'override' ? 'delivery-override' : 'delivery-otp/reissue'
          await api(`/admin/orders/${action!.order.id}/${path}`, { method: 'POST', body: { reason: String(v.reason).trim() } })
          setToast(action!.kind === 'override' ? 'Delivery confirmed.' : 'The buyer can now request a new code.')
          orders.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

export function DisputesPage() {
  const [offset, setOffset] = useState(0)
  const [target, setTarget] = useState<Dispute | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const disputes = useApi((signal) => api<Dispute[]>('/admin/disputes', { signal, query: { limit: PAGE_SIZE, offset } }), [offset])
  return (
    <AdminPage title="Disputes" intro="Buyers can open a dispute after an order is confirmed. Resolving one creates refund records; no money moves automatically.">
      {disputes.loading ? <Loading /> : disputes.error ? <ErrorState message={disputes.error} onRetry={disputes.reload} /> : disputes.data && disputes.data.length ? (
        <>
          <ul className="record-list">
            {disputes.data.map((d) => (
              <li key={d.id} className="record">
                <div className="record__main">
                  <div>
                    <h3>{humanize(d.reason)}</h3>
                    <p className="muted small">Order {shortId(d.order_id)} — opened {formatDate(d.created_at)}</p>
                  </div>
                  <StatusBadge value={d.status} />
                </div>
                <p>{d.description}</p>
                {d.messages && d.messages.length > 0 && (
                  <ul className="plain-list small">
                    {d.messages.map((m) => (
                      <li key={m.id}>
                        <span className="muted">{m.sender_id === d.buyer_id ? 'Buyer' : m.sender_id === d.seller_id ? 'Seller' : 'Admin'}:</span> {m.message_body}
                      </li>
                    ))}
                  </ul>
                )}
                {d.resolution_notes && <p className="small">Resolution: {d.resolution_notes}</p>}
                {(d.status === 'open' || d.status === 'under_review') && (
                  <div className="record__actions">
                    <button type="button" className="btn btn--small" onClick={() => setTarget(d)}>Resolve</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
          <Pager offset={offset} count={disputes.data.length} onChange={setOffset} />
        </>
      ) : <EmptyState title="No disputes" />}
      <ActionDialog
        open={Boolean(target)}
        title="Resolve dispute"
        fields={[
          {
            name: 'action',
            label: 'Outcome',
            type: 'select',
            options: [
              { value: 'refund_buyer', label: 'Full refund to the buyer' },
              { value: 'partial_refund', label: 'Partial refund to the buyer' },
              { value: 'payout_seller', label: 'In favour of the seller' },
            ],
          },
          { name: 'amount', label: 'Partial refund amount in rupees (only for a partial refund)', required: false },
          { name: 'notes', label: 'Resolution notes', type: 'textarea', minLength: 5 },
        ]}
        submitLabel="Resolve dispute"
        onClose={() => setTarget(null)}
        onSubmit={async (v) => {
          const partial = v.action === 'partial_refund'
          const amount = partial ? rupeesToPaisa(String(v.amount)) : null
          if (partial && !amount) throw new Error('Enter the partial refund amount in rupees.')
          await api(`/admin/disputes/${target!.id}/resolve`, {
            method: 'POST',
            body: { resolution_action: v.action, resolution_notes: String(v.notes).trim(), refund_amount_paisa: amount },
          })
          setToast('Dispute resolved.')
          disputes.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

export function ReportsPage() {
  const [status, setStatus] = useState('open')
  const [target, setTarget] = useState<{ kind: 'product'; report: ProductReport } | { kind: 'review'; report: ReviewReport } | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const products = useApi((signal) => api<ProductReport[]>('/admin/product-reports', { signal, query: { status: status || undefined, limit: 100 } }), [status])
  const reviews = useApi((signal) => api<ReviewReport[]>('/admin/review-reports', { signal, query: { status: status || undefined, limit: 100 } }), [status])
  return (
    <AdminPage title="Reports" intro="Reports from users about products (for example counterfeits) and reviews. Reporters are never shown to sellers.">
      <div className="tabs" role="tablist" aria-label="Report status">
        {[['open', 'Open'], ['actioned', 'Actioned'], ['dismissed', 'Dismissed'], ['', 'All']].map(([v, l]) => (
          <button key={v || 'all'} type="button" role="tab" aria-selected={status === v} className="tab" onClick={() => setStatus(v)}>{l}</button>
        ))}
      </div>
      <section className="panel">
        <h2 className="admin-h3">Product reports</h2>
        {products.loading ? <Loading /> : products.error ? <ErrorState message={products.error} onRetry={products.reload} /> : products.data && products.data.length ? (
          <ul className="record-list">
            {products.data.map((r) => (
              <li key={r.id} className="record">
                <div className="record__main">
                  <div><h3>{humanize(r.reason)}</h3><p className="muted small">Product {shortId(r.product_id)} — {formatDate(r.created_at)}</p></div>
                  <StatusBadge value={r.status} />
                </div>
                <p>{r.details}</p>
                {r.review_note && <p className="small">Decision: {humanize(r.review_action)} — {r.review_note}</p>}
                {r.status === 'open' && <div className="record__actions"><button type="button" className="btn btn--small" onClick={() => setTarget({ kind: 'product', report: r })}>Review</button></div>}
              </li>
            ))}
          </ul>
        ) : <p className="muted">No product reports in this list.</p>}
      </section>
      <section className="panel">
        <h2 className="admin-h3">Review reports</h2>
        {reviews.loading ? <Loading /> : reviews.error ? <ErrorState message={reviews.error} onRetry={reviews.reload} /> : reviews.data && reviews.data.length ? (
          <ul className="record-list">
            {reviews.data.map((r) => (
              <li key={r.id} className="record">
                <div className="record__main">
                  <div><h3>{humanize(r.reason)}</h3><p className="muted small">Review {shortId(r.review_id)} — {formatDate(r.created_at)}</p></div>
                  <StatusBadge value={r.status} />
                </div>
                {r.details && <p>{r.details}</p>}
                {r.status === 'open' && <div className="record__actions"><button type="button" className="btn btn--small" onClick={() => setTarget({ kind: 'review', report: r })}>Review</button></div>}
              </li>
            ))}
          </ul>
        ) : <p className="muted">No review reports in this list.</p>}
      </section>
      <ActionDialog
        open={Boolean(target)}
        title={target?.kind === 'product' ? 'Review product report' : 'Review report about a review'}
        fields={[
          {
            name: 'action',
            label: 'Decision',
            type: 'select',
            options:
              target?.kind === 'product'
                ? [
                    { value: 'dismiss', label: 'Dismiss — no problem found' },
                    { value: 'remove_brand_tag', label: 'Remove the brand tag' },
                    { value: 'unpublish', label: 'Unpublish the product' },
                  ]
                : [
                    { value: 'dismiss', label: 'Dismiss — keep the review' },
                    { value: 'hide_review', label: 'Hide the review' },
                  ],
          },
          { name: 'note', label: 'Note (stored in the audit log)', type: 'textarea', minLength: 10 },
        ]}
        submitLabel="Save decision"
        onClose={() => setTarget(null)}
        onSubmit={async (v) => {
          const path = target!.kind === 'product' ? `/admin/product-reports/${target!.report.id}/review` : `/admin/review-reports/${target!.report.id}/review`
          await api(path, { method: 'POST', body: { action: v.action, note: String(v.note).trim() } })
          setToast('Decision saved.')
          products.reload()
          reviews.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

export function RefundsPage() {
  const [status, setStatus] = useState('due')
  const [target, setTarget] = useState<Refund | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const refunds = useApi((signal) => api<Refund[]>('/admin/refunds', { signal, query: { status: status || undefined } }), [status])
  return (
    <AdminPage title="Refunds" intro="Refunds owed to buyers after dispute decisions. Record a refund as paid only after the money has actually been sent.">
      <div className="tabs" role="tablist" aria-label="Refund status">
        {[['due', 'Due'], ['paid', 'Paid'], ['', 'All']].map(([v, l]) => (
          <button key={v || 'all'} type="button" role="tab" aria-selected={status === v} className="tab" onClick={() => setStatus(v)}>{l}</button>
        ))}
      </div>
      {refunds.loading ? <Loading /> : refunds.error ? <ErrorState message={refunds.error} onRetry={refunds.reload} /> : refunds.data && refunds.data.length ? (
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th>Order</th><th>Kind</th><th>Reason</th><th className="num">Amount</th><th>Status</th><th>Paid</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
            <tbody>
              {refunds.data.map((r) => (
                <tr key={r.id}>
                  <td>{shortId(r.order_id)}</td>
                  <td>{humanize(r.kind)}</td>
                  <td>{r.reason}</td>
                  <td className="num">{formatPKR(r.amount_paisa)}</td>
                  <td><StatusBadge value={r.status} /></td>
                  <td>{r.paid_on ? `${formatDate(r.paid_on)}, ${humanize(r.paid_method)} (${r.paid_reference})` : '—'}</td>
                  <td>{r.status === 'due' && <button type="button" className="btn btn--small" onClick={() => setTarget(r)}>Record payment</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <EmptyState title={status === 'due' ? 'No refunds due' : 'No refunds in this list'} />}
      <ActionDialog
        open={Boolean(target)}
        title={`Record refund of ${formatPKR(target?.amount_paisa)}`}
        description="This only records a payment that has already been made outside PakFind."
        fields={[
          { name: 'method', label: 'How it was paid', type: 'select', options: PAYMENT_METHODS },
          { name: 'paid_on', label: 'Date paid', type: 'date', initial: today() },
          { name: 'reference', label: 'Transaction reference', minLength: 3 },
        ]}
        submitLabel="Record as paid"
        onClose={() => setTarget(null)}
        onSubmit={async (v) => {
          await api(`/admin/refunds/${target!.id}/record-payment`, { method: 'POST', body: { method: v.method, paid_on: v.paid_on, reference: String(v.reference).trim() } })
          setToast('Refund recorded as paid.')
          refunds.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

export function CommissionPage() {
  const [status, setStatus] = useState('submitted')
  const [target, setTarget] = useState<CommissionPayment | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const payments = useApi((signal) => api<CommissionPayment[]>('/admin/commission/payments', { signal, query: { status: status || undefined } }), [status])
  const pending = useApi((signal) => api<PlatformCommission[]>('/admin/settlements/pending', { signal, query: { limit: 50 } }), [])
  return (
    <AdminPage title="Commission" intro="Sellers owe PakFind 5% on Cash on Delivery orders. Payments are marked as received only after an admin checks the evidence.">
      <section className="panel">
        <h2 className="admin-h3">Commission payments</h2>
        <div className="tabs" role="tablist" aria-label="Payment status">
          {[['submitted', 'To review'], ['verified', 'Verified'], ['rejected', 'Rejected'], ['', 'All']].map(([v, l]) => (
            <button key={v || 'all'} type="button" role="tab" aria-selected={status === v} className="tab" onClick={() => setStatus(v)}>{l}</button>
          ))}
        </div>
        {payments.loading ? <Loading /> : payments.error ? <ErrorState message={payments.error} onRetry={payments.reload} /> : payments.data && payments.data.length ? (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Seller</th><th>Paid on</th><th>Method</th><th>Reference</th><th className="num">Amount</th><th>Evidence</th><th>Status</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
              <tbody>
                {payments.data.map((p) => (
                  <tr key={p.id}>
                    <td>{shortId(p.seller_id)}</td>
                    <td>{formatDate(p.paid_on)}</td>
                    <td>{humanize(p.payment_method)}</td>
                    <td>{p.reference}</td>
                    <td className="num">{formatPKR(p.amount_paisa)}{p.credit_applied_paisa ? <div className="muted small">+ {formatPKR(p.credit_applied_paisa)} credit</div> : null}</td>
                    <td>
                      {p.attachments?.length ? p.attachments.map((a) => (
                        <div key={a.id}><a href={`/api/v1/admin/commission/payments/${p.id}/attachments/${a.id}`} target="_blank" rel="noopener noreferrer">{a.original_filename}</a></div>
                      )) : <span className="muted">None</span>}
                    </td>
                    <td><StatusBadge value={p.status} /></td>
                    <td>{p.status === 'submitted' && <button type="button" className="btn btn--small" onClick={() => setTarget(p)}>Review</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="muted">No payments in this list.</p>}
      </section>
      <section className="panel">
        <h2 className="admin-h3">Seller balances waiting for payout records</h2>
        {pending.loading ? <Loading /> : pending.error ? <ErrorState message={pending.error} onRetry={pending.reload} /> : pending.data && pending.data.length ? (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Order</th><th>Seller</th><th className="num">Order amount</th><th className="num">Commission</th><th className="num">Seller share</th><th>Status</th></tr></thead>
              <tbody>
                {pending.data.map((c) => (
                  <tr key={c.id}>
                    <td>{shortId(c.order_id)}</td>
                    <td>{shortId(c.seller_id)}</td>
                    <td className="num">{formatPKR(c.gross_amount_paisa)}</td>
                    <td className="num">{formatPKR(c.commission_amount_paisa)}</td>
                    <td className="num">{formatPKR(c.net_seller_amount_paisa)}</td>
                    <td><StatusBadge value={c.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="muted">Nothing pending.</p>}
      </section>
      <ActionDialog
        open={Boolean(target)}
        title={`Review payment ${target?.reference ?? ''}`}
        description="Verify only if the money is visible in PakFind’s account. Rejecting returns the commission to outstanding."
        fields={[
          { name: 'decision', label: 'Decision', type: 'select', options: [{ value: 'verified', label: 'Verified — money received' }, { value: 'rejected', label: 'Rejected — not received or wrong amount' }] },
          { name: 'note', label: 'Note', type: 'textarea', minLength: 5 },
        ]}
        submitLabel="Save review"
        onClose={() => setTarget(null)}
        onSubmit={async (v) => {
          await api(`/admin/commission/payments/${target!.id}/review`, { method: 'POST', body: { decision: v.decision, note: String(v.note).trim() } })
          setToast('Review saved.')
          payments.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

export function AuditPage() {
  const [entity, setEntity] = useState('')
  const [action, setAction] = useState('')
  const [applied, setApplied] = useState({ entity: '', action: '' })
  const [offset, setOffset] = useState(0)
  const [open, setOpen] = useState<string | null>(null)
  const logs = useApi(
    (signal) => api<AuditEntry[]>('/admin/audit-logs', { signal, query: { entity_type: applied.entity || undefined, action: applied.action || undefined, limit: PAGE_SIZE, offset } }),
    [applied, offset],
  )
  return (
    <AdminPage title="Audit log" intro="Every administrative and money-related action, newest first. Entries cannot be edited from the application.">
      <form className="toolbar" onSubmit={(e) => { e.preventDefault(); setOffset(0); setApplied({ entity: entity.trim(), action: action.trim() }) }}>
        <label className="visually-hidden" htmlFor="a-entity">Record type</label>
        <input id="a-entity" className="input" placeholder="Record type, e.g. product" value={entity} onChange={(e) => setEntity(e.target.value)} />
        <label className="visually-hidden" htmlFor="a-action">Action</label>
        <input id="a-action" className="input" placeholder="Action, e.g. user.status_change" value={action} onChange={(e) => setAction(e.target.value)} />
        <button className="btn btn--small" type="submit">Filter</button>
      </form>
      {logs.loading ? <Loading /> : logs.error ? <ErrorState message={logs.error} onRetry={logs.reload} /> : logs.data && logs.data.length ? (
        <>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>When</th><th>Action</th><th>Record</th><th>By</th><th><span className="visually-hidden">Details</span></th></tr></thead>
              <tbody>
                {logs.data.map((a) => (
                  <Fragment key={a.id}>
                    <tr>
                      <td>{formatDateTime(a.created_at)}</td>
                      <td>{a.action}</td>
                      <td>{a.entity_type} {shortId(a.entity_id)}</td>
                      <td>{humanize(a.actor_role)} {shortId(a.actor_id)}</td>
                      <td><button type="button" className="link-button" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>{open === a.id ? 'Hide' : 'Details'}</button></td>
                    </tr>
                    {open === a.id && (
                      <tr className="row-details">
                        <td colSpan={5}>
                          <dl className="facts">
                            {Object.entries(a.details).map(([k, v]) => (
                              <div key={k}><dt>{humanize(k)}</dt><dd>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</dd></div>
                            ))}
                            {a.request_id && <div><dt>Request</dt><dd>{a.request_id}</dd></div>}
                          </dl>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <Pager offset={offset} count={logs.data.length} onChange={setOffset} />
        </>
      ) : <EmptyState title="No entries match" />}
    </AdminPage>
  )
}
