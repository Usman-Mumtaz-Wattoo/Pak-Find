import { useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import { AdminPage, Dialog, StatusBadge, Toast } from '../admin/common'
import { EmptyState, ErrorState, Loading, Notice } from '../components/States'
import { formatDate, formatPKR, humanize } from '../lib/format'
import { useApi } from '../lib/useApi'
import type { BalanceSummary, CommissionLedger, CommissionLine, CommissionPayment, CommissionStatement } from './types'

function monthRange(offset: number): { start: string; end: string; label: string } {
  const now = new Date()
  const first = new Date(now.getFullYear(), now.getMonth() - offset, 1)
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0)
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  return { start: iso(first), end: iso(last), label: first.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) }
}


const PAY_METHODS = [
  { value: 'bank_transfer', label: 'Bank transfer' },
  { value: 'mobile_wallet', label: 'Mobile wallet (JazzCash, Easypaisa)' },
  { value: 'cash_deposit', label: 'Cash deposit' },
  { value: 'other', label: 'Other' },
]

function today(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/**
 * Report a commission payment the seller already made to PakFind outside the website
 * (bank, wallet, deposit). This only records it: PakFind checks the reference and verifies
 * or rejects it. Nothing here moves money.
 */
function ReportPaymentDialog({ open, lines, credit, onClose, onDone }: { open: boolean; lines: CommissionLine[]; credit: number; onClose: () => void; onDone: () => void }) {
  const [picked, setPicked] = useState<Set<string>>(() => new Set(lines.map((l) => l.commission_id)))
  const [method, setMethod] = useState('bank_transfer')
  const [reference, setReference] = useState('')
  const [paidOn, setPaidOn] = useState(today())
  const [note, setNote] = useState('')
  const [useCredit, setUseCredit] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const total = lines.filter((l) => picked.has(l.commission_id)).reduce((n, l) => n + l.commission_amount_paisa, 0)
  const creditUsed = useCredit ? Math.min(credit, total) : 0
  const cash = total - creditUsed

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!picked.size) return setError('Choose at least one order.')
    if (reference.trim().length < 3) return setError('Enter the transaction ID or receipt number (at least 3 characters).')
    if (!paidOn || paidOn > today()) return setError('Choose the date you paid. It cannot be in the future.')
    setBusy(true)
    try {
      await api('/settlements/commission/payments', {
        method: 'POST',
        body: {
          commission_ids: [...picked],
          amount_paisa: cash,
          apply_credit_paisa: creditUsed,
          payment_method: method,
          reference: reference.trim(),
          // Today means "now" (a later hour today would count as the future); earlier days use midday.
          paid_on: (paidOn === today() ? new Date() : new Date(`${paidOn}T12:00:00`)).toISOString(),
          evidence_note: note.trim() || null,
        },
      })
      onDone()
      onClose()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} title="Report a commission payment" onClose={onClose}>
      <form className="dialog__body" onSubmit={submit} noValidate>
        <p className="small muted">Pay PakFind first (bank, wallet or deposit), then report it here. PakFind checks the reference before marking the commission paid.</p>
        <fieldset className="pay-lines">
          <legend>Orders this payment covers</legend>
          {lines.map((l) => (
            <label key={l.commission_id} className="check">
              <input
                type="checkbox"
                checked={picked.has(l.commission_id)}
                onChange={(e) => {
                  const next = new Set(picked)
                  if (e.target.checked) next.add(l.commission_id)
                  else next.delete(l.commission_id)
                  setPicked(next)
                }}
              />
              <span>{l.order_number} · {formatDate(l.accrued_at)} · <strong>{formatPKR(l.commission_amount_paisa)}</strong></span>
            </label>
          ))}
        </fieldset>
        {credit > 0 && (
          <label className="check">
            <input type="checkbox" checked={useCredit} onChange={(e) => setUseCredit(e.target.checked)} />
            <span>Use my commission credit ({formatPKR(credit)} available)</span>
          </label>
        )}
        <p>Amount you paid: <strong data-testid="pay-total">{formatPKR(cash)}</strong>{creditUsed ? <span className="small muted"> + {formatPKR(creditUsed)} credit</span> : null}</p>
        <div className="form-grid">
          <div className="field">
            <label htmlFor="cp-method">How you paid</label>
            <select id="cp-method" className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
              {PAY_METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="cp-date">Date paid</label>
            <input id="cp-date" type="date" className="input" max={today()} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
          </div>
        </div>
        <div className="field">
          <label htmlFor="cp-ref">Transaction ID or receipt number</label>
          <input id="cp-ref" className="input" maxLength={120} value={reference} onChange={(e) => setReference(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="cp-note">Note for PakFind (optional)</label>
          <textarea id="cp-note" className="input" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        {error && <Notice tone="error">{error}</Notice>}
        <div className="row-actions">
          <button type="submit" className="btn" disabled={busy}>{busy ? 'Sending…' : 'Report payment'}</button>
          <button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

/**
 * Sales and commission. Customers pay sellers directly (cash on delivery); the seller then owes
 * PakFind a commission on each delivered order. Every figure here comes from the backend ledger.
 */
export function EarningsPage() {
  const [month, setMonth] = useState(0)
  const range = monthRange(month)
  const balance = useApi((signal) => api<BalanceSummary>('/settlements/me', { signal }), [])
  const ledger = useApi((signal) => api<CommissionLedger>('/settlements/commission/ledger', { signal }), [])
  const statement = useApi(
    (signal) => api<CommissionStatement>('/settlements/commission/statement', { signal, query: { period_start: range.start, period_end: range.end } }),
    [range.start, range.end],
  )
  const payments = useApi((signal) => api<CommissionPayment[]>('/settlements/commission/payments', { signal }), [])
  // Everything still owed and not yet covered by a reported payment (statements cover at most a year).
  const payable = useApi((signal) => {
    const end = new Date(Date.now() + 86400000)
    const start = new Date(end.getTime() - 365 * 86400000)
    return api<CommissionStatement>('/settlements/commission/statement', { signal, query: { period_start: start.toISOString(), period_end: end.toISOString() } })
  }, [])
  const [reporting, setReporting] = useState(false)
  const [attachingId, setAttachingId] = useState<string | null>(null)
  const [attachError, setAttachError] = useState<string | null>(null)
  const verifiedPaid = (ledger.data?.entries ?? []).filter((e) => e.kind === 'payment_verified').reduce((n, e) => n + (e.credit_paisa ?? 0), 0)
  const [toast, setToast] = useState<string | null>(null)
  const unpaid = (payable.data?.outstanding_lines ?? []).filter((l) => !l.commission_payment_id)

  const uploadReceipt = async (paymentId: string, file: File) => {
    setAttachError(null)
    if (file.size > 5 * 1024 * 1024) {
      setAttachError('Receipt file exceeds 5 MB.')
      return
    }
    if (!['image/jpeg', 'image/png', 'application/pdf'].includes(file.type)) {
      setAttachError('Upload a JPEG, PNG, or PDF receipt.')
      return
    }
    setAttachingId(paymentId)
    try {
      const form = new FormData()
      form.append('file', file)
      await api(`/settlements/commission/payments/${paymentId}/attachments`, {
        method: 'POST',
        form,
      })
      setToast('Receipt uploaded for PakFind review.')
      payments.reload()
    } catch (err) {
      setAttachError(errorMessage(err))
    } finally {
      setAttachingId(null)
    }
  }

  return (
    <AdminPage
      title="Sales and commission"
      intro="Customers pay you directly with cash on delivery. For each delivered order you owe PakFind a commission, shown below from PakFind's records."
    >
      <section aria-labelledby="sales-title">
        <h2 className="admin-h3" id="sales-title">Sales</h2>
        {balance.loading ? (
          <Loading />
        ) : balance.error ? (
          <ErrorState message={balance.error} onRetry={balance.reload} />
        ) : balance.data ? (
          <div className="kpi-grid kpi-grid--attention">
            <div className="kpi"><span className="kpi__label">Sales after commission</span><span className="kpi__value">{formatPKR(balance.data.total_earned_paisa)}</span><span className="kpi__hint">Your share of delivered orders</span></div>
            <div className="kpi"><span className="kpi__label">Commission charged</span><span className="kpi__value">{formatPKR(balance.data.total_commission_paid_paisa)}</span><span className="kpi__hint">Paid or still owed</span></div>
            <div className="kpi"><span className="kpi__label">Commission paid (verified)</span><span className="kpi__value">{ledger.data ? formatPKR(verifiedPaid) : '—'}</span><span className="kpi__hint">Checked by PakFind</span></div>
            <div className="kpi"><span className="kpi__label">Commission outstanding</span><span className="kpi__value">{ledger.data ? formatPKR(ledger.data.outstanding_paisa) : '—'}</span></div>
          </div>
        ) : null}
      </section>

      <section className="panel" aria-labelledby="owed-title">
        <h2 className="admin-h3" id="owed-title">Commission you owe</h2>
        {ledger.loading ? (
          <Loading />
        ) : ledger.error ? (
          <ErrorState message={ledger.error} onRetry={ledger.reload} />
        ) : ledger.data ? (
          <>
            <dl className="facts">
              <div><dt>Outstanding</dt><dd><strong>{formatPKR(ledger.data.outstanding_paisa)}</strong></dd></div>
              <div><dt>Awaiting PakFind check</dt><dd>{formatPKR(ledger.data.awaiting_verification_paisa)}</dd></div>
              <div><dt>On hold (disputes)</dt><dd>{formatPKR(ledger.data.on_hold_paisa)}</dd></div>
              {ledger.data.available_credit_paisa ? <div><dt>Credit available</dt><dd>{formatPKR(ledger.data.available_credit_paisa)}</dd></div> : null}
            </dl>
            {ledger.data.entries.length > 0 && (
              <div className="table-wrap">
                <table className="data">
                  <thead><tr><th>Date</th><th>Entry</th><th>Reference</th><th className="num">Owed</th><th className="num">Paid</th><th className="num">Balance</th></tr></thead>
                  <tbody>
                    {ledger.data.entries.slice(-15).reverse().map((e, i) => (
                      <tr key={i}>
                        <td className="small">{formatDate(e.date)}</td>
                        <td>{humanize(e.kind)}</td>
                        <td className="small">{e.reference}</td>
                        <td className="num">{e.debit_paisa ? formatPKR(e.debit_paisa) : '—'}</td>
                        <td className="num">{e.credit_paisa ? formatPKR(e.credit_paisa) : '—'}</td>
                        <td className="num">{formatPKR(e.balance_paisa)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        ) : null}
      </section>

      <section className="panel" aria-labelledby="statement-title">
        <div className="panel__head">
          <h2 className="admin-h3" id="statement-title">Monthly statement: {range.label}</h2>
          <div className="row-actions">
            <button type="button" className="btn btn--ghost btn--small" onClick={() => setMonth(month + 1)}>Previous month</button>
            <button type="button" className="btn btn--ghost btn--small" disabled={month === 0} onClick={() => setMonth(Math.max(0, month - 1))}>Next month</button>
          </div>
        </div>
        {statement.loading ? (
          <Loading />
        ) : statement.error ? (
          <ErrorState message={statement.error} onRetry={statement.reload} />
        ) : statement.data ? (
          <>
            <dl className="facts">
              <div><dt>Commission this month</dt><dd>{formatPKR(statement.data.accrued_in_period_paisa)}</dd></div>
              <div><dt>Payments verified</dt><dd>{formatPKR(statement.data.verified_payments_in_period_paisa)}</dd></div>
              <div><dt>Outstanding at month end</dt><dd>{formatPKR(statement.data.outstanding_at_period_end_paisa)}</dd></div>
            </dl>
            {statement.data.accrued_lines.length ? (
              <div className="table-wrap">
                <table className="data">
                  <thead><tr><th>Order</th><th>Date</th><th className="num">Order value</th><th className="num">Commission</th><th>Status</th></tr></thead>
                  <tbody>
                    {statement.data.accrued_lines.map((l) => (
                      <tr key={l.commission_id}>
                        <td>{l.order_number}</td>
                        <td className="small">{formatDate(l.accrued_at)}</td>
                        <td className="num">{formatPKR(l.gross_amount_paisa)}</td>
                        <td className="num">{formatPKR(l.commission_amount_paisa)}</td>
                        <td><StatusBadge value={l.status} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted small">No commission was recorded in {range.label}.</p>
            )}
          </>
        ) : null}
      </section>

      <section className="panel" aria-labelledby="payments-title">
        <div className="panel__head">
          <h2 className="admin-h3" id="payments-title">Commission payments you reported</h2>
          {unpaid.length > 0 && (
            <button type="button" className="btn btn--small" onClick={() => setReporting(true)}>Report a payment</button>
          )}
        </div>
        {payable.error && <Notice tone="error">{payable.error}</Notice>}
        {attachError && <Notice tone="error">{attachError}</Notice>}
        {payments.loading ? (
          <Loading />
        ) : payments.error ? (
          <ErrorState message={payments.error} onRetry={payments.reload} />
        ) : payments.data && payments.data.length ? (
          <ul className="record-list">
            {payments.data.map((p) => {
              const count = p.attachments?.length ?? 0
              const canAttach = p.status === 'submitted' && count < 3
              return (
                <li key={p.id} className="record">
                  <div className="record__main">
                    <h3>{formatPKR(p.amount_paisa)} · {humanize(p.payment_method)}</h3>
                    <StatusBadge value={p.status} />
                  </div>
                  <p className="small muted">Paid {formatDate(p.paid_on)} · reference {p.reference}</p>
                  {p.review_note && <p className="small">PakFind note: {p.review_note}</p>}
                  {count > 0 && (
                    <p className="small muted">
                      Receipts attached ({count}/3): {p.attachments!.map((a) => a.original_filename ?? a.id).join(', ')}
                    </p>
                  )}
                  {canAttach && (
                    <div className="row-actions" style={{ marginTop: 6 }}>
                      <label className={`btn btn--ghost btn--small${attachingId === p.id ? ' is-busy' : ''}`}>
                        {attachingId === p.id ? 'Uploading receipt…' : 'Attach receipt (JPEG, PNG, PDF)'}
                        <input
                          type="file"
                          hidden
                          accept="image/jpeg,image/png,application/pdf"
                          disabled={attachingId === p.id}
                          onChange={(e) => {
                            const f = e.target.files?.[0]
                            e.target.value = ''
                            if (f) void uploadReceipt(p.id, f)
                          }}
                        />
                      </label>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        ) : (
          <EmptyState title="No payments reported">
            {unpaid.length
              ? 'After you pay PakFind its commission by bank, wallet or deposit, use “Report a payment” with the transaction ID.'
              : 'Nothing is waiting to be reported. Commission appears here after an order is delivered.'}
          </EmptyState>
        )}
      </section>
      {reporting && (
        <ReportPaymentDialog
          open={reporting}
          lines={unpaid}
          credit={ledger.data?.available_credit_paisa ?? 0}
          onClose={() => setReporting(false)}
          onDone={() => {
            setToast('Payment reported. PakFind will check it.')
            payments.reload()
            payable.reload()
            ledger.reload()
          }}
        />
      )}
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}
