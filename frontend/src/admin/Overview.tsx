import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { ErrorState, Loading } from '../components/States'
import { formatDateTime, formatPKR, humanize } from '../lib/format'
import { useApi } from '../lib/useApi'
import { AdminPage } from './common'
import type { AdminSummary, AuditEntry } from './types'

function Kpi({ label, value, to, hint }: { label: string; value: string | number; to?: string; hint?: string }) {
  const body = (
    <>
      <span className="kpi__label">{label}</span>
      <span className="kpi__value">{value}</span>
      {hint && <span className="kpi__hint">{hint}</span>}
    </>
  )
  return to ? (
    <Link className="kpi kpi--link" to={to}>
      {body}
    </Link>
  ) : (
    <div className="kpi">{body}</div>
  )
}

function OrdersChart({ days }: { days: AdminSummary['orders_last_14_days'] }) {
  const max = Math.max(1, ...days.map((d) => d.orders))
  const total = days.reduce((s, d) => s + d.orders, 0)
  return (
    <figure className="chart">
      <figcaption>
        Orders per day, last 14 days <span className="muted">({total} in total, cancelled orders excluded)</span>
      </figcaption>
      <div className="chart__bars" role="img" aria-label={`Orders per day: ${days.map((d) => `${d.day} ${d.orders}`).join(', ')}`}>
        {days.map((d) => (
          <div key={d.day} className="chart__col" title={`${d.day}: ${d.orders} orders, ${formatPKR(d.order_value_paisa)}`}>
            <span className="chart__n">{d.orders || ''}</span>
            <span className="chart__bar" style={{ height: `${(d.orders / max) * 100}%` }} />
            <span className="chart__day">{new Date(d.day + 'T00:00:00').getDate()}</span>
          </div>
        ))}
      </div>
      {total === 0 && <p className="muted small">No orders in this period.</p>}
    </figure>
  )
}

export default function Overview() {
  const summary = useApi((signal) => api<AdminSummary>('/admin/summary', { signal }), [])
  const activity = useApi((signal) => api<AuditEntry[]>('/admin/audit-logs', { signal, query: { limit: 8 } }), [])
  const s = summary.data

  return (
    <AdminPage title="Overview" intro={s ? `Figures counted from the database at ${formatDateTime(s.generated_at)}.` : undefined}>
      {summary.loading ? (
        <Loading label="Counting" />
      ) : summary.error ? (
        <ErrorState message={summary.error} onRetry={summary.reload} />
      ) : s ? (
        <>
          <section aria-labelledby="queue-title">
            <h2 id="queue-title" className="admin-h2">
              Needs attention
            </h2>
            <div className="kpi-grid kpi-grid--attention">
              <Kpi label="Sellers awaiting verification" value={s.sellers_by_status.pending ?? 0} to="/admin/sellers" />
              <Kpi label="Open disputes" value={s.disputes_open} to="/admin/disputes" />
              <Kpi label="Open product reports" value={s.product_reports_open} to="/admin/reports" />
              <Kpi label="Open review reports" value={s.review_reports_open} to="/admin/reports" />
              <Kpi label="Refunds due" value={s.refunds_due_count} hint={formatPKR(s.refunds_due_paisa)} to="/admin/refunds" />
              <Kpi label="Commission payments to review" value={s.commission_payments_to_review} to="/admin/commission" />
              <Kpi label="Brands not yet verified" value={s.brands_unverified} to="/admin/brands" />
            </div>
          </section>

          <section aria-labelledby="platform-title">
            <h2 id="platform-title" className="admin-h2">
              Platform
            </h2>
            <div className="kpi-grid">
              <Kpi label="Users" value={s.users_total} hint={Object.entries(s.users_by_role).map(([r, n]) => `${n} ${r}`).join(', ')} to="/admin/users" />
              <Kpi label="Suspended accounts" value={s.users_suspended} />
              <Kpi label="E-mail not verified" value={s.users_unverified_email} />
              <Kpi label="Verified sellers" value={s.sellers_by_status.verified ?? 0} to="/admin/sellers" />
              <Kpi label="Active products" value={s.products_active} hint={`${s.products_inactive} inactive`} to="/admin/products" />
              <Kpi label="Orders" value={s.orders_total} to="/admin/orders" />
              <Kpi label="COD collected" value={formatPKR(s.cod_collected_paisa)} />
              <Kpi label="Commission outstanding" value={formatPKR(s.commission_outstanding_paisa)} to="/admin/commission" />
            </div>
          </section>

          <div className="admin-split">
            <section className="panel" aria-labelledby="chart-title">
              <h2 id="chart-title" className="visually-hidden">
                Orders chart
              </h2>
              <OrdersChart days={s.orders_last_14_days} />
            </section>
            <section className="panel" aria-labelledby="status-title">
              <h2 id="status-title" className="admin-h3">
                Orders by status
              </h2>
              {Object.keys(s.orders_by_status).length ? (
                <ul className="status-list">
                  {Object.entries(s.orders_by_status).map(([k, v]) => (
                    <li key={k}>
                      <span>{humanize(k)}</span>
                      <strong>{v}</strong>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted">No orders yet.</p>
              )}
            </section>
          </div>
        </>
      ) : null}

      <section className="panel" aria-labelledby="activity-title">
        <h2 id="activity-title" className="admin-h3">
          Recent admin activity
        </h2>
        {activity.loading ? (
          <Loading />
        ) : activity.error ? (
          <ErrorState message={activity.error} onRetry={activity.reload} />
        ) : activity.data && activity.data.length ? (
          <ul className="activity">
            {activity.data.map((a) => (
              <li key={a.id}>
                <span className="activity__what">{humanize(a.action.replace('.', ' '))}</span>
                <span className="muted small">
                  {a.entity_type}, {formatDateTime(a.created_at)}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No admin actions recorded yet.</p>
        )}
        <Link to="/admin/audit" className="small">
          Open the audit log
        </Link>
      </section>
    </AdminPage>
  )
}
