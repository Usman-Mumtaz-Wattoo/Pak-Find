import { useState } from 'react'
import { api } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatDate, formatPKR, humanize } from '../lib/format'
import { useApi } from '../lib/useApi'
import { ActionDialog, AdminPage, PAGE_SIZE, Pager, StatusBadge, Toast } from './common'
import type { AdminUser, SellerProfile } from './types'

export function UsersPage() {
  const { user: me } = useAuth()
  const [q, setQ] = useState('')
  const [search, setSearch] = useState('')
  const [role, setRole] = useState('')
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)
  const [target, setTarget] = useState<AdminUser | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const users = useApi(
    (signal) =>
      api<AdminUser[]>('/admin/users', {
        signal,
        query: { q: search || undefined, role: role || undefined, account_status: status || undefined, limit: PAGE_SIZE, offset },
      }),
    [search, role, status, offset],
  )

  const suspend = target?.account_status === 'active'

  return (
    <AdminPage title="Users" intro="Find accounts and suspend or reactivate them. Suspending signs the person out everywhere.">
      <form
        className="toolbar"
        onSubmit={(e) => {
          e.preventDefault()
          setOffset(0)
          setSearch(q.trim())
        }}
      >
        <label className="visually-hidden" htmlFor="u-q">
          Search by name or e-mail
        </label>
        <input id="u-q" className="input" placeholder="Name or e-mail" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="visually-hidden" htmlFor="u-role">
          Role
        </label>
        <select id="u-role" className="input" value={role} onChange={(e) => { setRole(e.target.value); setOffset(0) }}>
          <option value="">All roles</option>
          <option value="buyer">Buyers</option>
          <option value="seller">Sellers</option>
          <option value="admin">Admins</option>
        </select>
        <label className="visually-hidden" htmlFor="u-status">
          Status
        </label>
        <select id="u-status" className="input" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0) }}>
          <option value="">Any status</option>
          <option value="active">Active</option>
          <option value="suspended">Suspended</option>
        </select>
        <button className="btn btn--small" type="submit">
          Search
        </button>
      </form>
      {users.loading ? (
        <Loading />
      ) : users.error ? (
        <ErrorState message={users.error} onRetry={users.reload} />
      ) : users.data && users.data.length ? (
        <>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>E-mail</th>
                  <th>Roles</th>
                  <th>E-mail verified</th>
                  <th>Status</th>
                  <th>Joined</th>
                  <th>
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {users.data.map((u) => (
                  <tr key={u.id}>
                    <td>{u.full_name}</td>
                    <td>{u.email}</td>
                    <td>{u.roles.map(humanize).join(', ')}</td>
                    <td>{u.is_email_verified ? 'Yes' : 'No'}</td>
                    <td>
                      <StatusBadge value={u.account_status} />
                    </td>
                    <td>{formatDate(u.created_at)}</td>
                    <td>
                      {u.id !== me?.id && (
                        <button type="button" className={`btn btn--small ${u.account_status === 'active' ? 'btn--ghost' : ''}`} onClick={() => setTarget(u)}>
                          {u.account_status === 'active' ? 'Suspend' : 'Reactivate'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager offset={offset} count={users.data.length} onChange={setOffset} />
        </>
      ) : (
        <EmptyState title="No users found">Try another name, e-mail or filter.</EmptyState>
      )}
      <ActionDialog
        open={Boolean(target)}
        title={suspend ? `Suspend ${target?.full_name}` : `Reactivate ${target?.full_name}`}
        description={suspend ? 'The person is signed out on every device and cannot log in until reactivated.' : 'The person can log in again.'}
        fields={[{ name: 'reason', label: 'Reason (stored in the audit log)', type: 'textarea', minLength: 10 }]}
        submitLabel={suspend ? 'Suspend account' : 'Reactivate account'}
        danger={suspend}
        onClose={() => setTarget(null)}
        onSubmit={async (v) => {
          await api(`/admin/users/${target!.id}/status`, { method: 'PATCH', body: { status: suspend ? 'suspended' : 'active', reason: String(v.reason).trim() } })
          setToast(suspend ? 'Account suspended.' : 'Account reactivated.')
          users.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

export function SellersPage() {
  const [status, setStatus] = useState('pending')
  const [offset, setOffset] = useState(0)
  const [open, setOpen] = useState<string | null>(null)
  const [decision, setDecision] = useState<{ seller: SellerProfile; status: 'verified' | 'rejected' | 'suspended' } | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const sellers = useApi(
    (signal) =>
      status === 'pending'
        ? api<SellerProfile[]>('/admin/sellers/pending', { signal })
        : api<SellerProfile[]>('/admin/sellers', { signal, query: { verification_status: status || undefined, limit: PAGE_SIZE, offset } }),
    [status, offset],
  )

  const labels = { verified: 'Approve', rejected: 'Reject', suspended: 'Suspend' } as const

  return (
    <AdminPage title="Sellers and verification" intro="Review storefront applications. Only verified storefronts appear in search and can take orders.">
      <div className="tabs" role="tablist" aria-label="Verification status">
        {[
          ['pending', 'Waiting for review'],
          ['verified', 'Verified'],
          ['rejected', 'Rejected'],
          ['suspended', 'Suspended'],
          ['draft', 'Draft'],
          ['', 'All'],
        ].map(([value, label]) => (
          <button key={value || 'all'} type="button" role="tab" aria-selected={status === value} className="tab" onClick={() => { setStatus(value); setOffset(0) }}>
            {label}
          </button>
        ))}
      </div>
      {sellers.loading ? (
        <Loading />
      ) : sellers.error ? (
        <ErrorState message={sellers.error} onRetry={sellers.reload} />
      ) : sellers.data && sellers.data.length ? (
        <>
          <ul className="record-list">
            {sellers.data.map((s) => (
              <li key={s.id} className="record">
                <div className="record__main">
                  <div>
                    <h3>{s.business_name}</h3>
                    <p className="muted small">
                      {s.primary_area}, {s.city} — applied {formatDate(s.created_at)}
                    </p>
                  </div>
                  <StatusBadge value={s.verification_status} />
                </div>
                <button type="button" className="link-button small" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? null : s.id)}>
                  {open === s.id ? 'Hide details' : 'Show details and documents'}
                </button>
                {open === s.id && (
                  <div className="record__details">
                    {s.description && <p>{s.description}</p>}
                    <dl className="facts">
                      <div><dt>Business phone</dt><dd>{s.business_phone ?? '—'}</dd></div>
                      <div><dt>Pickup</dt><dd>{s.pickup_enabled ? 'Offered' : 'Not offered'}</dd></div>
                      <div>
                        <dt>Delivery areas</dt>
                        <dd>{s.delivery_zones?.length ? s.delivery_zones.map((z) => `${z.area_name}, ${z.city} (${formatPKR(z.delivery_fee_paisa)})`).join('; ') : 'None'}</dd>
                      </div>
                      {s.rejection_reason && <div><dt>Last rejection reason</dt><dd>{s.rejection_reason}</dd></div>}
                    </dl>
                    <h4>Documents</h4>
                    {s.documents?.length ? (
                      <ul className="doc-list">
                        {s.documents.map((d) => (
                          <li key={d.id}>
                            <a href={`/api/v1/admin/sellers/${s.id}/documents/${d.id}/download`} target="_blank" rel="noopener noreferrer">
                              {humanize(d.document_type)}: {d.original_filename}
                            </a>{' '}
                            <span className="muted small">({Math.round(d.file_size_bytes / 1024)} KB)</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted small">No documents uploaded.</p>
                    )}
                  </div>
                )}
                <div className="record__actions">
                  {s.verification_status !== 'verified' && (
                    <button type="button" className="btn btn--small" onClick={() => setDecision({ seller: s, status: 'verified' })}>
                      Approve
                    </button>
                  )}
                  {s.verification_status === 'pending' && (
                    <button type="button" className="btn btn--small btn--ghost" onClick={() => setDecision({ seller: s, status: 'rejected' })}>
                      Reject
                    </button>
                  )}
                  {s.verification_status === 'verified' && (
                    <button type="button" className="btn btn--small btn--ghost" onClick={() => setDecision({ seller: s, status: 'suspended' })}>
                      Suspend
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
          {status !== 'pending' && <Pager offset={offset} count={sellers.data.length} onChange={setOffset} />}
        </>
      ) : (
        <EmptyState title={status === 'pending' ? 'No applications waiting' : 'No storefronts in this list'} />
      )}
      <ActionDialog
        open={Boolean(decision)}
        title={decision ? `${labels[decision.status]} ${decision.seller.business_name}` : ''}
        description={
          decision?.status === 'verified'
            ? 'The storefront and its products become public.'
            : decision?.status === 'suspended'
              ? 'The storefront and its products disappear from search immediately.'
              : 'The seller sees your reason and can correct the application.'
        }
        fields={decision?.status === 'verified' ? [] : [{ name: 'reason', label: 'Reason shown to the seller', type: 'textarea', minLength: 5 }]}
        submitLabel={decision ? labels[decision.status] : ''}
        danger={decision?.status !== 'verified'}
        onClose={() => setDecision(null)}
        onSubmit={async (v) => {
          await api(`/admin/sellers/${decision!.seller.id}/verify`, {
            method: 'PATCH',
            body: { status: decision!.status, rejection_reason: v.reason ? String(v.reason).trim() : null },
          })
          setToast(`${decision!.seller.business_name}: ${humanize(decision!.status)}.`)
          sellers.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}
