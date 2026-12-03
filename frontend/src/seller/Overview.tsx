import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { SellerDashboardMetrics } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { AdminPage, StatusBadge } from '../admin/common'
import { ErrorState, Loading, Notice } from '../components/States'
import { formatDateTime, formatPKR } from '../lib/format'
import { useApi } from '../lib/useApi'
import { useSeller } from './SellerLayout'
import type { CommissionLedger, Order, SellerProduct } from './types'

const ACTIVE_ORDER = ['confirmed', 'paid', 'processing', 'shipped', 'out_for_delivery', 'ready_for_pickup']

interface Snapshot {
  metrics: SellerDashboardMetrics
  outOfStock: SellerProduct[]
  orders: Order[]
  ledger: CommissionLedger
}

export default function SellerOverview() {
  const { profile } = useSeller()
  const { user } = useAuth()
  const snap = useApi<Snapshot>(async (signal) => {
    const [metrics, outOfStock, orders, ledger] = await Promise.all([
      api<SellerDashboardMetrics>('/sellers/me/dashboard', { signal }),
      api<SellerProduct[]>('/products/me/inventory-review', { signal }),
      api<Order[]>('/orders/seller', { signal, query: { limit: 6 } }),
      api<CommissionLedger>('/settlements/commission/ledger', { signal }),
    ])
    return { metrics, outOfStock, orders, ledger }
  }, [])

  const verified = profile.verification_status === 'verified'
  const steps = [
    { done: true, label: 'Create your store', to: '/seller/store' },
    { done: profile.documents.length > 0, label: 'Upload verification documents', to: '/seller/store' },
    { done: verified, label: 'PakFind verifies your store', to: '/seller/store' },
    { done: (snap.data?.metrics.products_total ?? 0) > 0, label: 'Add your first product', to: '/seller/products/new' },
    { done: profile.delivery_zones.length > 0 || profile.pickup_enabled, label: 'Set delivery areas or pickup', to: '/seller/settings' },
  ]

  const activeOrderCount = snap.data
    ? ACTIVE_ORDER.reduce((sum, st) => sum + (snap.data!.metrics.orders_by_status[st] ?? 0), 0)
    : 0

  return (
    <AdminPage title={`Salaam, ${user?.full_name.split(' ')[0] ?? 'seller'}`} intro={`${profile.business_name} · ${profile.primary_area}, ${profile.city}`}>
      {!verified && (
        <Notice tone="warning">
          Store status: <StatusBadge value={profile.verification_status} />{' '}
          {profile.verification_status === 'rejected'
            ? `PakFind could not verify your store${profile.rejection_reason ? `: ${profile.rejection_reason}` : '.'} Upload corrected documents from Store profile.`
            : 'Shoppers cannot see your products until PakFind verifies your store.'}
        </Notice>
      )}

      {steps.some((s) => !s.done) && (
        <section className="panel" aria-labelledby="checklist-title">
          <h2 className="admin-h3" id="checklist-title">Get ready to sell</h2>
          <ol className="checklist">
            {steps.map((s) => (
              <li key={s.label} className={s.done ? 'is-done' : ''}>
                <span className="checklist__mark" aria-hidden="true">{s.done ? '✓' : ''}</span>
                {s.done ? <span>{s.label}</span> : <Link to={s.to}>{s.label}</Link>}
                <span className="visually-hidden">{s.done ? '(done)' : '(to do)'}</span>
              </li>
            ))}
          </ol>
        </section>
      )}

      {snap.loading ? (
        <Loading label="Loading your numbers" />
      ) : snap.error ? (
        <ErrorState message={snap.error} onRetry={snap.reload} />
      ) : snap.data ? (
        <>
          <div className="kpi-grid kpi-grid--attention">
            <Link className="kpi kpi--link" to="/seller/orders">
              <span className="kpi__label">Orders to handle</span>
              <span className="kpi__value">{activeOrderCount}</span>
              <span className="kpi__hint">{snap.data.metrics.orders_total} total orders</span>
            </Link>
            <Link className="kpi kpi--link" to="/seller/enquiries">
              <span className="kpi__label">Open enquiries</span>
              <span className="kpi__value">{snap.data.metrics.open_enquiries_count}</span>
              <span className="kpi__hint">Customer questions</span>
            </Link>
            <Link className="kpi kpi--link" to="/seller/bargains">
              <span className="kpi__label">Open offers</span>
              <span className="kpi__value">{snap.data.metrics.active_bargains_count}</span>
              <span className="kpi__hint">Price offers to answer</span>
            </Link>
            <Link className="kpi kpi--link" to="/seller/products">
              <span className="kpi__label">Products</span>
              <span className="kpi__value">{snap.data.metrics.products_total}</span>
              <span className="kpi__hint">{snap.data.metrics.products_out_of_stock} out of stock</span>
            </Link>
            <Link className="kpi kpi--link" to="/seller/earnings">
              <span className="kpi__label">Commission outstanding</span>
              <span className="kpi__value">{formatPKR(snap.data.ledger.outstanding_paisa)}</span>
              <span className="kpi__hint">Delivered sales {formatPKR(snap.data.metrics.revenue_delivered_paisa)}</span>
            </Link>
            {snap.data.metrics.open_disputes_count > 0 && (
              <Link className="kpi kpi--link" to="/seller/disputes">
                <span className="kpi__label">Open disputes</span>
                <span className="kpi__value">{snap.data.metrics.open_disputes_count}</span>
                <span className="kpi__hint">Needs attention</span>
              </Link>
            )}
          </div>

          <div className="admin-split">
            <section className="panel" aria-labelledby="recent-title">
              <div className="panel__head">
                <h2 className="admin-h3" id="recent-title">Recent orders</h2>
                <Link to="/seller/orders" className="small">All orders</Link>
              </div>
              {snap.data.orders.length ? (
                <ul className="activity">
                  {snap.data.orders.slice(0, 6).map((o) => (
                    <li key={o.id}>
                      <Link to={`/seller/orders/${o.id}`}>{o.order_number}</Link>
                      <span className="small muted">{formatDateTime(o.created_at)}</span>
                      <span>{formatPKR(o.total_amount_paisa)}</span>
                      <StatusBadge value={o.status} />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted small">No orders yet. Orders appear here when customers buy from your store.</p>
              )}
            </section>
            <section className="panel" aria-labelledby="stock-title">
              <div className="panel__head">
                <h2 className="admin-h3" id="stock-title">Needs stock</h2>
                <Link to="/seller/products" className="small">Manage stock</Link>
              </div>
              {snap.data.outOfStock.length ? (
                <ul className="status-list">
                  {snap.data.outOfStock.slice(0, 6).map((p) => (
                    <li key={p.id}>
                      <Link to={`/seller/products/${p.id}/edit`}>{p.title}</Link>
                      <span className="stock stock--out">0</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted small">Every active product has stock.</p>
              )}
            </section>
          </div>
        </>
      ) : null}
    </AdminPage>
  )
}
