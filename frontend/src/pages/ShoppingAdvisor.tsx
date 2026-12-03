import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowUp, History, Plus, ShieldCheck, Sparkles } from 'lucide-react'
import { api, errorMessage } from '../api/client'
import type {
  AdvisorCartDraftResponse,
  AdvisorRecommendationItem,
  AdvisorSession,
  AdvisorSessionWithTurnResponse,
  AdvisorTurnResponse,
} from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { useCart } from '../cart/CartContext'
import { AddToCartButton } from '../components/AddToCartButton'
import { CategoryArt } from '../components/CategoryArt'
import { ProductPhoto } from '../components/ProductPhoto'
import { ErrorState, Loading, Notice } from '../components/States'
import { formatDateTime, formatPKR, rupeesToPaisa } from '../lib/format'
import { useApi } from '../lib/useApi'
import { ADVISOR_SUGGESTIONS } from '../lib/advisorPrompts'
import '../styles/discover.css'
import '../styles/advisor.css'

interface SelectionState {
  checked: boolean
  quantity: number
}

interface ThreadEntry {
  id: string
  role: 'user' | 'assistant'
  content: string
  at?: string
}


function CapabilityBadge({ status, provider }: { status?: string; provider?: string }) {
  if (!status && !provider) return null
  const isDeterministic = status === 'pending_external_ai'
  return (
    <span className={`badge ${isDeterministic ? 'badge--amber' : 'badge--green'}`}>
      {isDeterministic ? 'Deterministic Catalog Advisor (External LLM pending)' : `AI: ${provider ?? status}`}
    </span>
  )
}

/** Only plain preference values are echoed back to the guest endpoint between turns. */
function carryPreferences(prefs: Record<string, unknown> | undefined): Record<string, string> {
  const out: Record<string, string> = {}
  for (const key of ['color', 'size', 'occasion', 'style', 'brand_hint', 'category_hint', 'last_query']) {
    const v = prefs?.[key]
    if (typeof v === 'string' && v.trim()) out[key] = v
  }
  return out
}

export default function ShoppingAdvisor() {
  const { user, loading: authLoading } = useAuth()
  const { refresh: refreshCart } = useCart()
  const [params] = useSearchParams()

  const cities = useApi((signal) => api<string[]>('/search/cities', { signal }), [])
  const sessions = useApi(
    (signal) => (user ? api<AdvisorSession[]>('/shopping-advisor/sessions', { signal, query: { limit: 25 } }) : Promise.resolve([])),
    [user?.id],
  )

  const [activeId, setActiveId] = useState<string | null>(null)
  const [thread, setThread] = useState<ThreadEntry[]>([])
  const [latestTurn, setLatestTurn] = useState<AdvisorTurnResponse | null>(null)
  const [loadingSession, setLoadingSession] = useState(false)

  const [prompt, setPrompt] = useState(() => params.get('q')?.slice(0, 500) ?? '')
  const [budgetMinRs, setBudgetMinRs] = useState('')
  const [budgetMaxRs, setBudgetMaxRs] = useState('')
  const [preferredCity, setPreferredCity] = useState('')
  const [showPrefs, setShowPrefs] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [selected, setSelected] = useState<Record<string, SelectionState>>({})
  const [draftBusy, setDraftBusy] = useState(false)
  const [draftResult, setDraftResult] = useState<AdvisorCartDraftResponse | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    document.title = 'Shopping Advisor · PakFind'
  }, [])

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' })
  }, [thread.length, latestTurn])

  const openSession = async (sessionId: string) => {
    setActiveId(sessionId)
    setLoadingSession(true)
    setError(null)
    setDraftResult(null)
    try {
      const s = await api<AdvisorSession>(`/shopping-advisor/sessions/${sessionId}`)
      setThread(s.messages.map((m) => ({ id: m.id, role: m.role === 'user' ? 'user' : 'assistant', content: m.content, at: m.created_at })))
      setLatestTurn(null)
      setSelected({})
      setBudgetMinRs(s.budget_min_paisa != null ? String(Math.round(s.budget_min_paisa / 100)) : '')
      setBudgetMaxRs(s.budget_max_paisa != null ? String(Math.round(s.budget_max_paisa / 100)) : '')
      setPreferredCity(s.preferred_city ?? '')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoadingSession(false)
    }
  }

  const startNew = () => {
    setActiveId(null)
    setThread([])
    setLatestTurn(null)
    setSelected({})
    setDraftResult(null)
    setError(null)
    inputRef.current?.focus()
  }

  const sendTurn = async (textOverride?: string) => {
    const message = (textOverride ?? prompt).trim()
    if (message.length < 2) {
      setError('Describe what you are looking for (at least 2 characters).')
      return
    }
    const minPaisa = budgetMinRs.trim() ? rupeesToPaisa(budgetMinRs) : undefined
    const maxPaisa = budgetMaxRs.trim() ? rupeesToPaisa(budgetMaxRs) : undefined
    if ((budgetMinRs.trim() && minPaisa === null) || (budgetMaxRs.trim() && maxPaisa === null)) {
      setError('Enter valid rupee amounts for budget.')
      return
    }
    if (minPaisa != null && maxPaisa != null && minPaisa > maxPaisa) {
      setError('Minimum budget cannot be higher than maximum budget.')
      return
    }
    const prefs = {
      budget_min_paisa: minPaisa ?? undefined,
      budget_max_paisa: maxPaisa ?? undefined,
      preferred_city: preferredCity || undefined,
    }

    setSending(true)
    setError(null)
    setDraftResult(null)
    const userEntry: ThreadEntry = { id: `u-${Date.now()}`, role: 'user', content: message, at: new Date().toISOString() }
    setThread((t) => [...t, userEntry])
    setPrompt('')
    try {
      let turn: AdvisorTurnResponse | null
      if (!user) {
        turn = await api<AdvisorTurnResponse>('/shopping-advisor/guest/turn', {
          method: 'POST',
          body: { message, ...prefs, preferences: carryPreferences(latestTurn?.extracted_preferences) },
        })
      } else if (!activeId) {
        const res = await api<AdvisorSessionWithTurnResponse>('/shopping-advisor/sessions', {
          method: 'POST',
          body: { initial_message: message, ...prefs },
        })
        setActiveId(res.session.id)
        turn = res.initial_turn ?? null
        sessions.reload()
      } else {
        turn = await api<AdvisorTurnResponse>(`/shopping-advisor/sessions/${activeId}/messages`, {
          method: 'POST',
          body: { message, ...prefs },
        })
      }
      setLatestTurn(turn)
      setSelected({})
      if (turn) {
        setThread((t) => [...t, { id: `a-${Date.now()}`, role: 'assistant', content: turn.reply, at: new Date().toISOString() }])
      }
    } catch (err) {
      setThread((t) => t.filter((e) => e.id !== userEntry.id))
      setPrompt(message)
      setError(errorMessage(err))
    } finally {
      setSending(false)
    }
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    void sendTurn()
  }

  const onComposerKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      void sendTurn()
    }
  }

  const submitCartDraft = async (buyerConfirmed: boolean) => {
    if (!activeId) return
    const items = Object.entries(selected)
      .filter(([, s]) => s.checked && s.quantity > 0)
      .map(([product_id, s]) => ({ product_id, quantity: s.quantity }))
    if (!items.length) {
      setError('Select at least one in-stock local shop recommendation first.')
      return
    }
    setDraftBusy(true)
    setError(null)
    try {
      const res = await api<AdvisorCartDraftResponse>(`/shopping-advisor/sessions/${activeId}/cart-draft`, {
        method: 'POST',
        body: { items, buyer_confirmed: buyerConfirmed },
      })
      setDraftResult(res)
      if (buyerConfirmed) await refreshCart()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setDraftBusy(false)
    }
  }

  if (authLoading) return <div className="page"><Loading /></div>

  const recommendations: AdvisorRecommendationItem[] = latestTurn?.recommendations ?? []
  const prefs = (latestTurn?.extracted_preferences ?? {}) as Record<string, unknown>
  const prefEntries = Object.entries(prefs).filter(([k, v]) => k !== 'last_query' && v !== null && v !== undefined && String(v).trim() !== '')
  const started = thread.length > 0

  return (
    <div className="page advisor">
      <header className="advisor__head">
        <div>
          <span className="eyebrow">
            <Sparkles size={14} aria-hidden="true" /> Shopping Advisor
          </span>
          <h1>Tell us what you need. We’ll find it in the catalogue.</h1>
          <p>
            Describe the occasion, budget, city or style. Every suggestion is a real PakFind listing with its listed price — nothing is
            invented, and nothing reaches your cart unless you choose it.
          </p>
        </div>
        {started && (
          <button type="button" className="btn btn--ghost" onClick={startNew}>
            <Plus size={16} aria-hidden="true" /> New conversation
          </button>
        )}
      </header>

      <div className={`advisor__layout${user ? ' has-side' : ''}`}>
        {user && (
          <aside className="advisor__side" aria-label="Previous sessions">
            <h2>
              <History size={15} aria-hidden="true" /> Saved sessions
            </h2>
            {sessions.loading ? (
              <Loading label="Loading sessions" />
            ) : sessions.error ? (
              <ErrorState message={sessions.error} onRetry={sessions.reload} />
            ) : sessions.data && sessions.data.length > 0 ? (
              <ul className="advisor-sessions">
                {sessions.data.map((s) => (
                  <li key={s.id}>
                    <button type="button" className={`advisor-session-btn${activeId === s.id ? ' is-active' : ''}`} onClick={() => void openSession(s.id)}>
                      <strong>{s.title}</strong>
                      <span className="small muted">{formatDateTime(s.updated_at)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="small muted">Your conversations are saved here.</p>
            )}
          </aside>
        )}

        <section className="advisor__panel" aria-label="Shopping advisor conversation">
          <div className="advisor__toolbar">
            <CapabilityBadge status={latestTurn?.ai_capability_status ?? (started ? 'pending_external_ai' : undefined)} provider={latestTurn?.provider_name} />
            {prefEntries.length > 0 && (
              <div className="filter-chips" style={{ marginBottom: 0 }}>
                <span className="filter-chips__label">Understood</span>
                {prefEntries.map(([k, v]) => (
                  <span key={k} className="filter-chip">
                    {k.replace(/_/g, ' ').replace(' hint', '')}: {k.includes('paisa') && typeof v === 'number' ? formatPKR(v) : String(v)}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="advisor__thread" aria-live="polite">
            {loadingSession ? (
              <Loading label="Loading conversation" />
            ) : !started ? (
              <div className="advisor__welcome">
                <span className="advisor__welcome-mark" aria-hidden="true">
                  <Sparkles size={22} />
                </span>
                <h2>Not sure what to buy?</h2>
                <p>Start with one of these, or write your own request.</p>
                <div className="advisor__suggestions">
                  {ADVISOR_SUGGESTIONS.map((s) => (
                    <button key={s} type="button" className="advisor__suggestion" onClick={() => void sendTurn(s)} disabled={sending}>
                      {s}
                    </button>
                  ))}
                </div>
                {!user && (
                  <p className="advisor__guest-note small">
                    <ShieldCheck size={14} aria-hidden="true" /> No account needed. <Link to="/login?next=/advisor">Sign in</Link> to save conversations and add several picks to your cart at once.
                  </p>
                )}
              </div>
            ) : (
              thread.map((m, i) => {
                const isLastAssistant = m.role === 'assistant' && i === thread.length - 1
                return (
                  <div key={m.id} className={`advisor-msg advisor-msg--${m.role}`}>
                    <span className="advisor-msg__who">{m.role === 'user' ? 'You' : 'PakFind Advisor'}</span>
                    <p>{m.content}</p>
                    {isLastAssistant && recommendations.length > 0 && (
                      <div className="advisor-recs" aria-labelledby="advisor-recs-title">
                        <div className="advisor-recs__head">
                          <h3 id="advisor-recs-title">From the PakFind catalogue ({recommendations.length})</h3>
                          {user && activeId && (
                            <div className="row-actions">
                              <button type="button" className="btn btn--ghost btn--small" disabled={draftBusy} onClick={() => void submitCartDraft(false)}>
                                {draftBusy ? 'Checking…' : 'Preview cart draft'}
                              </button>
                              <button type="button" className="btn btn--small" disabled={draftBusy} onClick={() => void submitCartDraft(true)}>
                                Confirm &amp; add selected to cart
                              </button>
                            </div>
                          )}
                        </div>
                        <div className="advisor-recs__grid">
                          {recommendations.map((rec) => (
                            <RecommendationCard
                              key={rec.product_id}
                              rec={rec}
                              selectable={Boolean(user && activeId)}
                              selection={selected[rec.product_id] ?? { checked: false, quantity: 1 }}
                              onSelect={(next) => setSelected((cur) => ({ ...cur, [rec.product_id]: next }))}
                            />
                          ))}
                        </div>
                        <p className="advisor-recs__note small">
                          Prices and stock are the sellers’ current listings. Delivery fees are added at checkout by each seller.
                        </p>
                        {draftResult && (
                          <div className={`notice ${draftResult.buyer_confirmed ? 'notice--success' : ''}`} style={{ marginTop: 12 }}>
                            <div>
                              <strong>{draftResult.message}</strong>
                              <ul className="plain-list small" style={{ marginTop: 6 }}>
                                {draftResult.lines.map((l) => (
                                  <li key={l.product_id}>
                                    {l.quantity} × {l.title} — {formatPKR(l.line_total_paisa)}{' '}
                                    {l.added_to_cart ? <span className="badge badge--green">Added to cart</span> : !l.in_stock ? <span className="badge badge--red">Out of stock</span> : null}
                                  </li>
                                ))}
                              </ul>
                              <p className="small" style={{ marginTop: 6, marginBottom: 0 }}>
                                Estimated subtotal: <strong>{formatPKR(draftResult.estimated_subtotal_paisa)}</strong>
                                {draftResult.buyer_confirmed && (
                                  <>
                                    {' '}
                                    · <Link to="/cart">Go to cart →</Link>
                                  </>
                                )}
                              </p>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                    {isLastAssistant && latestTurn?.follow_up_questions && latestTurn.follow_up_questions.length > 0 && (
                      <div className="advisor-followups">
                        {latestTurn.follow_up_questions.map((q) => (
                          <button key={q} type="button" className="advisor__suggestion advisor__suggestion--small" onClick={() => {
                              if (/budget|city/i.test(q)) setShowPrefs(true)
                              inputRef.current?.focus()
                            }}>
                            {q}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )
              })
            )}
            {sending && (
              <div className="advisor-msg advisor-msg--assistant advisor-msg--typing" aria-label="Advisor is searching the catalogue">
                <span className="advisor-msg__who">PakFind Advisor</span>
                <span className="typing-dots" aria-hidden="true">
                  <i />
                  <i />
                  <i />
                </span>
              </div>
            )}
            <div ref={endRef} />
          </div>

          {error && <Notice tone="error">{error}</Notice>}

          <form className="advisor__composer" onSubmit={handleSubmit} noValidate>
            {showPrefs && (
              <div className="advisor__prefs">
                <div className="field">
                  <label htmlFor="adv-bmin">Min budget (Rs)</label>
                  <input id="adv-bmin" className="input" inputMode="decimal" placeholder="e.g. 2000" value={budgetMinRs} onChange={(e) => setBudgetMinRs(e.target.value)} />
                </div>
                <div className="field">
                  <label htmlFor="adv-bmax">Max budget (Rs)</label>
                  <input id="adv-bmax" className="input" inputMode="decimal" placeholder="e.g. 15000" value={budgetMaxRs} onChange={(e) => setBudgetMaxRs(e.target.value)} />
                </div>
                <div className="field">
                  <label htmlFor="adv-city">City</label>
                  <select id="adv-city" className="input" value={preferredCity} onChange={(e) => setPreferredCity(e.target.value)}>
                    <option value="">Any city</option>
                    {(cities.data ?? []).map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}
            <div className="advisor__inputrow">
              <label htmlFor="adv-msg" className="visually-hidden">
                Your shopping request
              </label>
              <textarea
                id="adv-msg"
                ref={inputRef}
                className="advisor__input"
                rows={1}
                maxLength={1500}
                placeholder={started ? 'Refine by size, colour, budget or occasion…' : 'e.g. A pastel lawn suit for Eid under Rs 8,000 in Lahore'}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                onKeyDown={onComposerKey}
                disabled={sending}
              />
              <button type="button" className="advisor__prefs-toggle" aria-expanded={showPrefs} onClick={() => setShowPrefs((v) => !v)}>
                Budget &amp; city
              </button>
              <button type="submit" className="btn advisor__send" disabled={sending}>
                <span>{sending ? 'Thinking…' : activeId || (!user && started) ? 'Send' : 'Start advising'}</span>
                <ArrowUp size={16} aria-hidden="true" />
              </button>
            </div>
            <p className="advisor__disclaimer small">
              Suggestions are matched from live listings. Seller-confirmed details (stock, delivery) are shown on each product page.
            </p>
          </form>
        </section>
      </div>
    </div>
  )
}

function RecommendationCard({
  rec,
  selectable,
  selection,
  onSelect,
}: {
  rec: AdvisorRecommendationItem
  selectable: boolean
  selection: SelectionState
  onSelect: (next: SelectionState) => void
}) {
  const isExternal = Boolean(rec.external_url) || rec.listing_type === 'official_brand'
  return (
    <article className="advisor-rec-card">
      <div className="advisor-rec-card__media">
        <ProductPhoto url={rec.primary_image_url ?? null} width={96} height={96} fallback={<CategoryArt size={34} />} />
      </div>
      <div className="advisor-rec-card__body">
        <div className="advisor-rec-card__top">
          {isExternal && rec.external_url ? (
            <a href={rec.external_url} target="_blank" rel="noopener noreferrer">
              <strong>{rec.title}</strong>
            </a>
          ) : (
            <Link to={`/products/${rec.slug}`}>
              <strong>{rec.title}</strong>
            </Link>
          )}
          <span className="advisor-rec-card__price">{rec.price_paisa != null ? formatPKR(rec.price_paisa) : 'See brand site'}</span>
        </div>
        <p className="small muted">
          {rec.seller_name}
          {rec.seller_city ? ` · ${rec.seller_city}` : ''}
          {isExternal ? ' · Official brand site' : ''}
        </p>
        <p className="small advisor-rec-card__reason">{rec.reason}</p>
        <div className="advisor-rec-card__actions">
          <span className={`badge ${rec.in_stock ? 'badge--green' : 'badge--red'}`}>{rec.in_stock ? rec.availability_status.replace(/_/g, ' ') : 'Out of stock'}</span>
          {!isExternal && rec.in_stock && selectable && (
            <label className="check small">
              <input type="checkbox" checked={selection.checked} onChange={(e) => onSelect({ checked: e.target.checked, quantity: selection.quantity })} />
              <span>Select</span>
              {selection.checked && (
                <input
                  type="number"
                  min={1}
                  max={20}
                  className="input"
                  aria-label={`Quantity for ${rec.title}`}
                  value={selection.quantity}
                  onChange={(e) => onSelect({ checked: true, quantity: Math.max(1, Math.min(20, Number(e.target.value) || 1)) })}
                  style={{ width: 68, minHeight: 32, padding: '2px 8px' }}
                />
              )}
            </label>
          )}
          {!isExternal && rec.in_stock && !selectable && <AddToCartButton productId={rec.product_id} slug={rec.slug} />}
          {isExternal && rec.external_url && (
            <a className="btn btn--ghost btn--small" href={rec.external_url} target="_blank" rel="noopener noreferrer">
              Visit brand site ↗
            </a>
          )}
        </div>
      </div>
    </article>
  )
}
