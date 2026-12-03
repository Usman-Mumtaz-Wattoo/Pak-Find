import { useEffect, useState, type FormEvent } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { BargainAdviseResponse, Product } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { useCart } from '../cart/CartContext'
import { ActionDialog, Toast } from '../admin/common'
import { formatPKR, rupeesToPaisa } from '../lib/format'
import { CartIcon } from './AddToCartButton'
import { Notice } from './States'
import '../styles/shop.css'

/** Option choice, quantity, Add to cart / Buy now, "Make an offer", and AI Bargaining Assistant on the product page. */
export function BuyBox({ product }: { product: Product }) {
  const { user } = useAuth()
  const { add } = useCart()
  const navigate = useNavigate()
  const location = useLocation()
  const [params] = useSearchParams()
  const active = product.variants.filter((v) => v.is_active)
  const firstInStock = active.find((v) => v.stock_quantity > 0) ?? active[0]
  const [variantId, setVariantId] = useState<string | undefined>(product.has_variants ? undefined : firstInStock?.id)
  const [qty, setQty] = useState(1)
  const [busy, setBusy] = useState<'add' | 'buy' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [offerOpen, setOfferOpen] = useState(false)
  const [offerInitialPrice, setOfferInitialPrice] = useState('')
  const [offerInitialNote, setOfferInitialNote] = useState('')

  // AI Bargaining Assistant state
  const [adviseOpen, setAdviseOpen] = useState(false)
  const [budgetRs, setBudgetRs] = useState('')
  const [tone, setTone] = useState<'polite' | 'friendly' | 'firm'>('polite')
  const [adviseBusy, setAdviseBusy] = useState(false)
  const [adviseError, setAdviseError] = useState<string | null>(null)
  const [advice, setAdvice] = useState<BargainAdviseResponse | null>(null)

  useEffect(() => {
    setVariantId(product.has_variants ? undefined : firstInStock?.id)
    setQty(1)
    setAdvice(null)
    setAdviseError(null)
  }, [product.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const variant = active.find((v) => v.id === variantId)
  const stock = variant?.stock_quantity ?? 0
  const needsChoice = product.has_variants && !variant
  const max = Math.min(stock, 100)
  const bargainQty = Math.max(1, Math.min(qty, Math.min(stock || 1, 20)))

  const requireLogin = () => {
    navigate(`/login?next=${encodeURIComponent(location.pathname)}`)
  }

  const addToCart = async (then: 'stay' | 'cart') => {
    if (needsChoice) return setError('Choose an option first.')
    setBusy(then === 'cart' ? 'buy' : 'add')
    setError(null)
    try {
      await add(product.id, variant?.id ?? null, qty)
      if (then === 'cart') navigate('/cart')
      else setToast(`Added ${qty} to your cart.`)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  const requestAdvice = async (e: FormEvent) => {
    e.preventDefault()
    if (!user) return requireLogin()
    if (needsChoice) {
      setAdviseError('Choose an option first, then ask for bargaining advice.')
      return
    }
    const budgetPaisa = budgetRs.trim() ? rupeesToPaisa(budgetRs) : undefined
    if (budgetRs.trim() && (budgetPaisa == null || budgetPaisa <= 0)) {
      setAdviseError('Enter a valid target budget in rupees.')
      return
    }
    setAdviseBusy(true)
    setAdviseError(null)
    try {
      const res = await api<BargainAdviseResponse>('/bargains/assistant/advise', {
        method: 'POST',
        body: {
          role: 'buyer',
          product_id: product.id,
          variant_id: variant?.id ?? null,
          quantity: bargainQty,
          buyer_budget_paisa: budgetPaisa ?? undefined,
          tone,
        },
      })
      setAdvice(res)
    } catch (err) {
      setAdviseError(errorMessage(err))
    } finally {
      setAdviseBusy(false)
    }
  }

  const openOfferDialog = (priceRs = '', note = '') => {
    if (!user) return requireLogin()
    if (needsChoice) {
      setError('Choose an option first, then make an offer.')
      return
    }
    setOfferInitialPrice(priceRs)
    setOfferInitialNote(note)
    setOfferOpen(true)
  }

  if (!active.length) return <Notice tone="warning">This product is currently unavailable.</Notice>

  return (
    <div className="buy-box" data-testid="buy-box">
      {product.has_variants && (
        <div>
          <p className="small muted" style={{ marginBottom: 6 }}>
            {params.get('choose') && !variant ? <strong>Choose an option to add this product to your cart:</strong> : 'Options'}
          </p>
          <div className="buy-box__options" role="group" aria-label="Options">
            {active.map((v) => (
              <button
                key={v.id}
                type="button"
                className="option-pill"
                aria-pressed={v.id === variantId}
                disabled={v.stock_quantity <= 0}
                onClick={() => {
                  setVariantId(v.id)
                  setQty(1)
                  setError(null)
                  setAdvice(null)
                }}
              >
                {v.title} · {formatPKR(v.price_paisa)}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="buy-box__row">
        {variant && <strong className="buy-box__price">{formatPKR(variant.price_paisa * qty)}</strong>}
        <span className="buy-box__stock">
          {needsChoice ? 'Choose an option to see stock' : stock > 0 ? `${stock} in stock` : 'Out of stock'}
        </span>
      </div>
      <div className="buy-box__row">
        <div className="qty" role="group" aria-label="Quantity">
          <button type="button" className="qty__btn" aria-label="Decrease quantity" disabled={qty <= 1} onClick={() => setQty(qty - 1)}>−</button>
          <span className="qty__value" aria-live="polite">{qty}</span>
          <button type="button" className="qty__btn" aria-label="Increase quantity" disabled={needsChoice || qty >= max} onClick={() => setQty(qty + 1)}>+</button>
        </div>
        <button type="button" className="btn" onClick={() => addToCart('stay')} disabled={busy !== null || (!needsChoice && stock <= 0)}>
          <CartIcon size={18} /> {busy === 'add' ? 'Adding…' : 'Add to cart'}
        </button>
        <button type="button" className="btn btn--ghost" onClick={() => addToCart('cart')} disabled={busy !== null || (!needsChoice && stock <= 0)}>
          {busy === 'buy' ? 'Adding…' : 'Buy now'}
        </button>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <p className="small muted" style={{ margin: 0 }}>Cash on delivery. You pay the seller when the parcel arrives.</p>
      {product.bargaining_enabled && (
        <div style={{ display: 'grid', gap: 8 }}>
          <p className="small" style={{ margin: 0, display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            <span>The seller accepts offers.</span>
            <button type="button" className="link-button" onClick={() => openOfferDialog()}>
              Make an offer
            </button>
            <button
              type="button"
              className="btn btn--soft btn--small"
              onClick={() => (user ? setAdviseOpen((v) => !v) : requireLogin())}
            >
              {adviseOpen ? 'Hide AI bargain advice' : 'Get AI bargain advice'}
            </button>
          </p>

          {adviseOpen && (
            <div className="assistant-panel" role="region" aria-label="AI Bargaining Assistant">
              <form onSubmit={requestAdvice} style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <input
                  type="number"
                  min={1}
                  className="input"
                  placeholder="Your budget (Rs, optional)"
                  value={budgetRs}
                  onChange={(e) => setBudgetRs(e.target.value)}
                  style={{ maxWidth: 190 }}
                />
                <select
                  className="input"
                  aria-label="Message tone"
                  value={tone}
                  onChange={(e) => setTone(e.target.value as 'polite' | 'friendly' | 'firm')}
                  style={{ width: 'auto' }}
                >
                  <option value="polite">Polite tone</option>
                  <option value="friendly">Friendly tone</option>
                  <option value="firm">Firm tone</option>
                </select>
                <button type="submit" className="btn btn--small" disabled={adviseBusy}>
                  {adviseBusy ? 'Analysing…' : 'Advise me'}
                </button>
              </form>
              {adviseError && <p className="error small" role="alert" style={{ marginTop: 8 }}>{adviseError}</p>}
              {advice && (
                <div className="assistant-panel__reply" style={{ marginTop: 10, display: 'grid', gap: 6 }}>
                  <p className="small muted" style={{ margin: 0 }}>
                    <span className={`badge ${advice.ai_capability_status === 'pending_external_ai' ? 'badge--amber' : 'badge--green'}`}>
                      {advice.ai_capability_status === 'pending_external_ai' ? 'Deterministic advisor (external AI pending)' : advice.provider_name}
                    </span>{' '}
                    · Advisory only (no offer submitted automatically; acceptance not guaranteed)
                  </p>
                  <p className="small" style={{ margin: 0 }}><strong>{advice.price_assessment}</strong></p>
                  {advice.comparable_listings_count > 0 && (
                    <p className="small muted" style={{ margin: 0 }}>
                      Category comparables ({advice.comparable_listings_count}): min {advice.comparable_min_paisa != null ? formatPKR(advice.comparable_min_paisa) : '—'} · median {advice.comparable_median_paisa != null ? formatPKR(advice.comparable_median_paisa) : '—'}
                    </p>
                  )}
                  <p className="small" style={{ margin: 0 }}>{advice.strategy_explanation}</p>
                  {advice.suggested_offer_paisa != null && (
                    <p className="small" style={{ margin: 0 }}>
                      Suggested offer for {advice.quantity} unit(s): <strong>{formatPKR(advice.suggested_offer_paisa)} / unit</strong>
                    </p>
                  )}
                  {advice.draft_messages.length > 0 && (
                    <div style={{ display: 'grid', gap: 6 }}>
                      {advice.draft_messages.map((draft, idx) => (
                        <div key={idx} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                          <span className="small muted">“{draft}”</span>
                          <button
                            type="button"
                            className="btn btn--ghost btn--small"
                            onClick={() =>
                              openOfferDialog(
                                advice.suggested_offer_paisa ? String(Math.round(advice.suggested_offer_paisa / 100)) : '',
                                draft,
                              )
                            }
                          >
                            Use in offer
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
      <ActionDialog
        open={offerOpen}
        title="Make an offer"
        description={
          <>
            Suggest a per-unit price{variant ? ` for ${variant.title}` : ''}. Listed at {formatPKR(variant?.price_paisa ?? product.base_price_paisa)}. The seller can accept,
            reject or counter. Stock is checked for your requested quantity (max 20).
          </>
        }
        fields={[
          { name: 'quantity', label: 'Quantity', type: 'number', initial: String(bargainQty) },
          { name: 'price', label: 'Your price per unit (Rs)', initial: offerInitialPrice },
          { name: 'note', label: 'Message to the seller (optional)', required: false, initial: offerInitialNote },
        ]}
        submitLabel="Send offer"
        onClose={() => setOfferOpen(false)}
        onSubmit={async (v) => {
          const requestedQty = Number(v.quantity)
          if (!Number.isInteger(requestedQty) || requestedQty < 1 || requestedQty > Math.min(stock || 20, 20)) {
            throw new Error(`Enter a quantity between 1 and ${Math.min(stock || 20, 20)}.`)
          }
          const paisa = rupeesToPaisa(String(v.price))
          if (paisa === null || paisa <= 0) throw new Error('Enter the price in rupees.')
          const created = await api<{ status?: string; final_agreed_price_paisa?: number | null }>('/bargains', {
            method: 'POST',
            body: {
              product_id: product.id,
              variant_id: variant?.id ?? null,
              quantity: requestedQty,
              offered_price_paisa: paisa,
              note: String(v.note || '') || null,
            },
          })
          if (created?.status === 'accepted') {
            setToast('Offer automatically accepted! See My account → My offers to add it to your cart.')
          } else {
            setToast('Offer sent. You will get a notification when the seller answers; see My account → My offers.')
          }
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </div>
  )
}
