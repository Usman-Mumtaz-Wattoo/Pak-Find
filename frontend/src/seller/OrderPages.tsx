import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { ActionDialog, AdminPage, Pager, PAGE_SIZE, StatusBadge, Toast } from '../admin/common'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatDateTime, formatPKR, humanize } from '../lib/format'
import { useApi } from '../lib/useApi'
import type { Order, Refund } from './types'

export function OrdersPage() {
  const [offset, setOffset] = useState(0)
  const orders = useApi((signal) => api<Order[]>('/orders/seller', { signal, query: { limit: PAGE_SIZE, offset } }), [offset])
  return (
    <AdminPage title="Orders" intro="Orders customers placed with your store, newest first. Open one to update its progress or confirm delivery.">
      {orders.loading ? (
        <Loading />
      ) : orders.error ? (
        <ErrorState message={orders.error} onRetry={orders.reload} />
      ) : orders.data && orders.data.length ? (
        <>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Placed</th>
                  <th>Items</th>
                  <th>Delivery</th>
                  <th className="num">Total</th>
                  <th>Status</th>
                  <th>Payment</th>
                </tr>
              </thead>
              <tbody>
                {orders.data.map((o) => (
                  <tr key={o.id}>
                    <td>
                      <Link to={`/seller/orders/${o.id}`}>{o.order_number}</Link>
                    </td>
                    <td className="small">{formatDateTime(o.created_at)}</td>
                    <td className="small">{o.items.reduce((n, i) => n + i.quantity, 0)}</td>
                    <td className="small">{o.fulfilment_method === 'pickup' ? 'Pickup' : [o.shipping_area, o.shipping_city].filter(Boolean).join(', ') || 'Delivery'}</td>
                    <td className="num">{formatPKR(o.total_amount_paisa)}</td>
                    <td><StatusBadge value={o.status} /></td>
                    <td><StatusBadge value={o.payment_status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager offset={offset} count={orders.data.length} onChange={setOffset} />
        </>
      ) : (
        <EmptyState title="No orders yet">When a customer orders from your store, it appears here and you get a notification.</EmptyState>
      )}
    </AdminPage>
  )
}

/** Mirrors the backend's FULFILMENT_TRANSITIONS; "delivered" is reached only with the buyer's code. */
const NEXT: Record<string, string[]> = {
  pending_payment: ['cancelled'],
  confirmed: ['processing', 'cancelled'],
  paid: ['processing', 'cancelled'],
  processing: ['shipped', 'ready_for_pickup', 'cancelled'],
  shipped: ['out_for_delivery'],
}

const ACTION_LABEL: Record<string, string> = {
  processing: 'Start preparing',
  shipped: 'Mark as shipped',
  out_for_delivery: 'Out for delivery',
  ready_for_pickup: 'Ready for pickup',
  cancelled: 'Cancel order',
}

export function OrderDetailPage() {
  const { id = '' } = useParams()
  const order = useApi((signal) => api<Order>(`/orders/${id}`, { signal }), [id])
  const refunds = useApi((signal) => api<Refund[]>(`/orders/${id}/refunds`, { signal }), [id])
  const [toast, setToast] = useState<string | null>(null)
  const [dialog, setDialog] = useState<null | { kind: 'status'; status: string } | { kind: 'deliver' } | { kind: 'cod' } | { kind: 'shipment' }>(null)

  if (order.loading) return <Loading label="Loading order" />
  if (order.error || !order.data) return <ErrorState message={order.error ?? 'Order not found.'} onRetry={order.reload} />
  const o = order.data
  const next = (NEXT[o.status] ?? []).filter((s) => {
    if (s === 'shipped' || s === 'out_for_delivery') return o.fulfilment_method === 'delivery'
    if (s === 'ready_for_pickup') return o.fulfilment_method === 'pickup'
    return true
  })
  const canConfirm = o.status === 'out_for_delivery' || o.status === 'ready_for_pickup'
  const canCollect = o.status === 'delivered' && o.payment_method === 'cod' && !o.payment_collected_at

  return (
    <AdminPage
      title={`Order ${o.order_number}`}
      intro={`Placed ${formatDateTime(o.created_at)}`}
      actions={<Link to="/seller/orders" className="btn btn--ghost btn--small">All orders</Link>}
    >
      <div className="admin-split">
        <section className="panel" aria-labelledby="items-title">
          <h2 className="admin-h3" id="items-title">Items</h2>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr><th>Product</th><th className="num">Qty</th><th className="num">Price</th><th className="num">Total</th></tr>
              </thead>
              <tbody>
                {o.items.map((i) => (
                  <tr key={i.id}>
                    <td>{i.product_title ?? 'Product'}{i.variant_title ? <div className="small muted">{i.variant_title}</div> : null}</td>
                    <td className="num">{i.quantity}</td>
                    <td className="num">{formatPKR(i.unit_price_paisa)}</td>
                    <td className="num">{formatPKR(i.total_price_paisa)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <dl className="facts">
            <div><dt>Subtotal</dt><dd>{formatPKR(o.subtotal_paisa)}</dd></div>
            <div><dt>Delivery fee</dt><dd>{formatPKR(o.delivery_fee_paisa)}</dd></div>
            <div><dt>Total</dt><dd><strong>{formatPKR(o.total_amount_paisa)}</strong></dd></div>
          </dl>
        </section>
        <section className="panel" aria-labelledby="progress-title">
          <h2 className="admin-h3" id="progress-title">Progress</h2>
          <dl className="facts facts--stack">
            <div><dt>Status</dt><dd><StatusBadge value={o.status} /></dd></div>
            <div><dt>Payment</dt><dd><StatusBadge value={o.payment_status} /> {o.payment_method ? humanize(o.payment_method === 'cod' ? 'cash_on_delivery' : o.payment_method) : ''}</dd></div>
            <div><dt>Fulfilment</dt><dd>{o.fulfilment_method === 'pickup' ? 'Customer collects from your shop' : 'Delivery'}</dd></div>
            {o.fulfilment_method === 'delivery' && (
              <div><dt>Deliver to</dt><dd>{[o.shipping_address, o.shipping_area, o.shipping_city].filter(Boolean).join(', ') || '—'}</dd></div>
            )}
            <div><dt>Customer phone</dt><dd>{o.buyer_contact_hidden ? `${o.contact_phone} (hidden for privacy: visible only while the order is active and shortly after delivery)` : o.contact_phone}</dd></div>
            {o.delivered_at && <div><dt>Delivered</dt><dd>{formatDateTime(o.delivered_at)}</dd></div>}
            {o.payment_collected_at && <div><dt>Cash collected</dt><dd>{formatDateTime(o.payment_collected_at)}</dd></div>}
            {o.tracking_number && (
              <div>
                <dt>Courier tracking</dt>
                <dd>
                  {(o.courier_code ?? 'seller_arranged').toUpperCase()} · <code>{o.tracking_number}</code>
                  {o.tracking_status ? ` (${humanize(o.tracking_status)})` : ''}
                </dd>
              </div>
            )}
          </dl>
          <div className="row-actions">
            {next.map((s) => (
              <button key={s} type="button" className={`btn btn--small${s === 'cancelled' ? ' btn--ghost' : ''}`} onClick={() => setDialog({ kind: 'status', status: s })}>
                {ACTION_LABEL[s] ?? humanize(s)}
              </button>
            ))}
            {o.fulfilment_method === 'delivery' && o.status !== 'cancelled' && (
              <button type="button" className="btn btn--ghost btn--small" onClick={() => setDialog({ kind: 'shipment' })}>
                {o.tracking_number ? 'Update tracking' : 'Assign courier tracking'}
              </button>
            )}
            {canConfirm && (
              <button type="button" className="btn btn--small" onClick={() => setDialog({ kind: 'deliver' })}>
                Confirm delivery with code
              </button>
            )}
            {canCollect && (
              <button type="button" className="btn btn--soft btn--small" onClick={() => setDialog({ kind: 'cod' })}>
                Record cash collected
              </button>
            )}
          </div>
          {canConfirm && <p className="small muted">The customer shows you a six-digit delivery code when they receive the order. Enter it to complete delivery.</p>}
        </section>
      </div>

      <section className="panel" aria-labelledby="refunds-title">
        <h2 className="admin-h3" id="refunds-title">Refunds</h2>
        {refunds.loading ? (
          <Loading />
        ) : refunds.error ? (
          <ErrorState message={refunds.error} onRetry={refunds.reload} />
        ) : refunds.data && refunds.data.length ? (
          <ul className="record-list">
            {refunds.data.map((r) => (
              <li key={r.id} className="record">
                <div className="record__main">
                  <h3>{formatPKR(r.amount_paisa)} · {humanize(r.kind)}</h3>
                  <StatusBadge value={r.status} />
                </div>
                <p className="small">{r.reason}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted small">No refunds for this order.</p>
        )}
      </section>

      <ActionDialog
        open={dialog?.kind === 'status'}
        title={dialog?.kind === 'status' ? (ACTION_LABEL[dialog.status] ?? humanize(dialog.status)) : ''}
        description={dialog?.kind === 'status' && dialog.status === 'cancelled' ? 'The customer is notified and reserved stock is returned. This cannot be undone.' : 'The customer is notified of the new status.'}
        fields={[]}
        danger={dialog?.kind === 'status' && dialog.status === 'cancelled'}
        submitLabel="Confirm"
        onClose={() => setDialog(null)}
        onSubmit={async () => {
          if (dialog?.kind !== 'status') return
          await api(`/orders/${o.id}/status`, { method: 'PATCH', body: { status: dialog.status } })
          setToast(`Order marked ${humanize(dialog.status).toLowerCase()}.`)
          order.reload()
        }}
      />
      <ActionDialog
        open={dialog?.kind === 'deliver'}
        title="Confirm delivery"
        description="Ask the customer for the six-digit code shown in their PakFind account."
        fields={[{ name: 'otp', label: 'Delivery code', hint: '6 digits' }]}
        submitLabel="Confirm delivery"
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          const code = String(v.otp).replace(/\s/g, '')
          if (!/^\d{6}$/.test(code)) throw new Error('Enter the six digits of the code.')
          await api(`/orders/${o.id}/confirm-delivery`, { method: 'POST', body: { otp: code } })
          setToast('Delivery confirmed.')
          order.reload()
        }}
      />
      <ActionDialog
        open={dialog?.kind === 'cod'}
        title="Record cash collected"
        description="Only record cash you have actually received from the customer. PakFind uses it to calculate the commission you owe."
        fields={[
          { name: 'amount', label: 'Amount received (Rs)', initial: String(o.total_amount_paisa / 100) },
          { name: 'note', label: 'Note (optional)', required: false },
        ]}
        submitLabel="Record payment"
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          const rupees = Number(String(v.amount).replace(/,/g, ''))
          if (!Number.isFinite(rupees) || rupees <= 0) throw new Error('Enter the amount in rupees.')
          await api(`/orders/${o.id}/cod-collection`, { method: 'POST', body: { amount_paisa: Math.round(rupees * 100), note: String(v.note || '') || null } })
          setToast('Cash collection recorded.')
          order.reload()
        }}
      />
      <ActionDialog
        open={dialog?.kind === 'shipment'}
        title="Assign courier tracking"
        description="Record the courier partner and tracking number for this shipment. PakFind never invents courier tracking."
        fields={[
          {
            name: 'courier_code',
            label: 'Courier partner',
            type: 'select',
            initial: o.courier_code ?? 'tcs',
            options: [
              { value: 'tcs', label: 'TCS' },
              { value: 'leopards', label: 'Leopards Courier' },
              { value: 'postex', label: 'PostEx' },
              { value: 'mp', label: 'M&P Express Logistics' },
              { value: 'seller_arranged', label: 'Seller-arranged delivery' },
            ],
          },
          { name: 'tracking_number', label: 'Tracking number', initial: o.tracking_number ?? '' },
          { name: 'tracking_status', label: 'Tracking status', initial: o.tracking_status ?? 'in_transit' },
        ]}
        submitLabel="Save tracking"
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          await api(`/orders/${o.id}/shipment`, {
            method: 'POST',
            body: {
              courier_code: String(v.courier_code),
              tracking_number: String(v.tracking_number).trim(),
              tracking_status: String(v.tracking_status || 'booked').trim(),
            },
          })
          setToast('Courier tracking saved.')
          order.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}
