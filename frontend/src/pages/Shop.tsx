import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { GatewayCapability, SavedAddress } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { useCart, type CartLine } from '../cart/CartContext'
import { CheckoutAccount } from './CheckoutAccount'
import { CartIcon } from '../components/AddToCartButton'
import { CategoryArt } from '../components/CategoryArt'
import { ProductPhoto } from '../components/ProductPhoto'
import { EmptyState, ErrorState, Loading, Notice } from '../components/States'
import { formatPKR } from '../lib/format'
import { normalizePkMobile } from '../lib/validation'
import type { Order } from '../seller/types'
import '../styles/shop.css'

interface Zone {
  city: string
  area_name: string
  delivery_fee_paisa: number
  estimated_delivery_days: number
}

interface StoreInfo {
  id: string
  slug: string
  business_name: string
  city: string
  pickup_enabled: boolean
  pickup_address?: string | null
  pickup_instructions?: string | null
  delivery_zones: Zone[]
}

/** Cart lines grouped by seller: checkout creates one order per seller. */
function groupBySeller(lines: CartLine[]) {
  const groups = new Map<string, { sellerId: string; name: string; slug?: string | null; city?: string | null; lines: CartLine[]; subtotal: number }>()
  for (const line of lines) {
    const g = groups.get(line.seller_id) ?? { sellerId: line.seller_id, name: line.seller_name, slug: line.seller_slug, city: line.seller_city, lines: [], subtotal: 0 }
    g.lines.push(line)
    g.subtotal += line.total_price_paisa
    groups.set(line.seller_id, g)
  }
  return [...groups.values()]
}

function LineImage({ line }: { line: CartLine }) {
  return <ProductPhoto url={line.image_url} fallback={<CategoryArt size={26} />} />
}

/* ================= Cart ================= */

function CartRow({ line }: { line: CartLine }) {
  const { setQuantity, remove } = useCart()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const max = Math.min(line.available_stock ?? 100, line.bargain_applied ? 1 : 100)

  const change = async (q: number) => {
    if (q < 1 || q > max) return
    setBusy(true)
    setError(null)
    try {
      await setQuantity(line.id, q)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  const drop = async () => {
    setBusy(true)
    setError(null)
    try {
      await remove(line.id)
    } catch (err) {
      setError(errorMessage(err))
      setBusy(false)
    }
  }
  const outOfStock = line.available_stock !== null && line.available_stock !== undefined && line.available_stock < line.quantity

  return (
    <li className={`cart-line${busy ? ' is-busy' : ''}`} data-testid="cart-line">
      <span className="cart-line__img">
        <LineImage line={line} />
      </span>
      <div className="cart-line__info">
        {line.product_slug ? <Link to={`/products/${line.product_slug}`} className="cart-line__title">{line.product_title}</Link> : <span className="cart-line__title">{line.product_title}</span>}
        {line.variant_title && <span className="cart-line__variant">{line.variant_title}</span>}
        <span className="cart-line__unit">
          {formatPKR(line.unit_price_paisa)} each
          {line.bargain_applied && line.list_price_paisa ? (
            <>
              {' '}
              <s className="muted">{formatPKR(line.list_price_paisa)}</s> <span className="badge badge--green">Your accepted offer</span>
            </>
          ) : null}
        </span>
        {outOfStock && <span className="cart-line__warn">Only {line.available_stock} left. Lower the quantity to continue.</span>}
        {error && <span className="cart-line__warn" role="alert">{error}</span>}
      </div>
      <div className="qty" role="group" aria-label={`Quantity of ${line.product_title}`}>
        <button type="button" className="qty__btn" onClick={() => change(line.quantity - 1)} disabled={busy || line.quantity <= 1} aria-label="Decrease quantity">−</button>
        <span className="qty__value" aria-live="polite">{line.quantity}</span>
        <button type="button" className="qty__btn" onClick={() => change(line.quantity + 1)} disabled={busy || line.quantity >= max} aria-label="Increase quantity">+</button>
      </div>
      <strong className="cart-line__total">{formatPKR(line.total_price_paisa)}</strong>
      <button type="button" className="link-button cart-line__remove" onClick={drop} disabled={busy}>
        Remove
      </button>
    </li>
  )
}

export function CartPage() {
  const { loading: authLoading } = useAuth()
  const { cart, loading, refresh, isGuest, notices, clearNotices } = useCart()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    document.title = 'Your cart · PakFind'
  }, [])
  useEffect(() => {
    if (!authLoading) refresh().catch((e) => setError(errorMessage(e)))
  }, [authLoading, refresh])
  useEffect(() => () => clearNotices(), [clearNotices])

  if (authLoading) return <div className="page"><Loading /></div>
  if (error) return <div className="page shop"><ErrorState message={error} onRetry={() => refresh()} /></div>
  if (!cart) return <div className="page shop"><Loading label="Loading your cart" /></div>

  const groups = groupBySeller(cart.items)
  const blocked = cart.items.some((l) => l.available_stock !== null && l.available_stock !== undefined && l.available_stock < l.quantity)

  return (
    <div className="page shop">
      <CheckoutSteps current={1} />
      <h1 className="shop__title">Your cart</h1>
      {notices.length > 0 && (
        <Notice tone="warning">
          {[...new Set(notices)].join(' ')}
        </Notice>
      )}
      {cart.items.length === 0 ? (
        <EmptyState title="Your cart is empty" action={<Link className="btn" to="/products">Find products</Link>}>
          Add products from any verified seller. Each seller ships their part of your order separately.
        </EmptyState>
      ) : (
        <div className="shop__grid">
          <div className="shop__main">
            {groups.map((g) => (
              <section key={g.sellerId} className="cart-group glass" aria-label={`Items from ${g.name}`}>
                <header className="cart-group__head">
                  <span>
                    Sold by {g.slug ? <Link to={`/stores/${g.slug}`}>{g.name}</Link> : g.name}
                    {g.city ? <span className="muted">, {g.city}</span> : null}
                  </span>
                  <span className="muted small">Subtotal {formatPKR(g.subtotal)}</span>
                </header>
                <ul className="cart-lines">
                  {g.lines.map((l) => (
                    <CartRow key={l.id} line={l} />
                  ))}
                </ul>
              </section>
            ))}
          </div>
          <aside className="summary glass" aria-label="Order summary">
            <h2>Summary</h2>
            <dl>
              <div>
                <dt>Items ({cart.total_items})</dt>
                <dd>{formatPKR(cart.total_amount_paisa)}</dd>
              </div>
              <div>
                <dt>Delivery</dt>
                <dd className="muted">Calculated at checkout</dd>
              </div>
            </dl>
            {groups.length > 1 && <p className="small muted">Your cart has items from {groups.length} sellers, so you will get {groups.length} separate orders.</p>}
            <Link to="/checkout" className={`btn btn--large summary__go${blocked || loading ? ' is-disabled' : ''}`} aria-disabled={blocked || loading} onClick={(e) => (blocked || loading) && e.preventDefault()}>
              Go to checkout
            </Link>
            <p className="small muted">Payment: cash on delivery. You pay the seller when the parcel arrives.</p>
            {isGuest && <p className="small muted" data-testid="guest-cart-note">No account needed until checkout. Your cart is kept on this device; at checkout you log in or create an account and it moves with you.</p>}
          </aside>
        </div>
      )}
    </div>
  )
}

/* ================= Checkout ================= */

/** Guests first say who is ordering (new account or log in); then the delivery form below. */
export function CheckoutPage() {
  const { user, loading: authLoading } = useAuth()
  const { cart, loading } = useCart()
  useEffect(() => {
    document.title = 'Checkout · PakFind'
  }, [])
  if (authLoading || (!cart && loading)) return <div className="page"><Loading label="Loading your cart" /></div>
  if (user) return <CheckoutForm />
  if (!cart) return <div className="page"><Loading label="Loading your cart" /></div>
  if (cart.items.length === 0) return <Navigate to="/cart" replace />
  return (
    <div className="page shop">
      <nav className="crumbs" aria-label="Breadcrumb">
        <Link to="/cart">Cart</Link> <span aria-hidden="true">/</span> <span aria-current="page">Checkout</span>
      </nav>
      <CheckoutSteps current={2} />
      <h1 className="shop__title">Checkout</h1>
      <CheckoutAccount cart={cart} />
    </div>
  )
}

function localPhone(stored?: string | null): string {
  if (!stored) return ''
  return stored.startsWith('+92') ? `0${stored.slice(3)}` : stored
}

function CheckoutForm() {
  const { user } = useAuth()
  const { cart, refresh, notices, loading: cartLoading } = useCart()
  const [placedUrl, setPlacedUrl] = useState<string | null>(null)
  const [stores, setStores] = useState<Record<string, StoreInfo>>({})
  const [storesError, setStoresError] = useState<string | null>(null)
  const [method, setMethod] = useState<'delivery' | 'pickup'>('delivery')
  const [phone, setPhone] = useState(localPhone(user?.phone_number))
  const [city, setCity] = useState('')
  const [area, setArea] = useState('')
  const [address, setAddress] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [savedAddresses, setSavedAddresses] = useState<SavedAddress[]>([])
  const [selectedAddressId, setSelectedAddressId] = useState<string>('')
  const [gateways, setGateways] = useState<GatewayCapability[]>([])

  useEffect(() => {
    const ctrl = new AbortController()
    api<GatewayCapability[]>('/payments/gateways', { signal: ctrl.signal })
      .then((list) => setGateways(Array.isArray(list) ? list : []))
      .catch(() => undefined)
    return () => ctrl.abort()
  }, [])

  const groups = useMemo(() => groupBySeller(cart?.items ?? []), [cart])
  const slugs = groups.map((g) => g.slug).filter(Boolean).join(',')

  useEffect(() => {
    if (!user) return
    const ctrl = new AbortController()
    api<SavedAddress[]>('/addresses', { signal: ctrl.signal })
      .then((list) => {
        setSavedAddresses(list)
        const def = list.find((a) => a.is_default) ?? list[0]
        if (def && !address && !city) {
          setSelectedAddressId(def.id)
          setPhone(localPhone(def.phone_number))
          setCity(def.city)
          setArea(def.area)
          setAddress(def.address_line)
        }
      })
      .catch(() => undefined)
    return () => ctrl.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id])

  useEffect(() => {
    if (!slugs) return
    const ctrl = new AbortController()
    Promise.all(slugs.split(',').map((s) => api<StoreInfo>(`/sellers/${s}`, { signal: ctrl.signal })))
      .then((list) => setStores(Object.fromEntries(list.map((s) => [s.slug, s]))))
      .catch((e) => {
        if (!ctrl.signal.aborted) setStoresError(errorMessage(e))
      })
    return () => ctrl.abort()
  }, [slugs])

  // Cities every seller in the cart delivers to (checkout needs one address for all of them).
  const cities = useMemo(() => {
    const per = groups.map((g) => new Set((stores[g.slug ?? '']?.delivery_zones ?? []).map((z) => z.city.trim())))
    if (!per.length) return []
    return [...per[0]].filter((c) => per.every((s) => [...s].some((x) => x.toLowerCase() === c.toLowerCase()))).sort()
  }, [groups, stores])
  const areas = useMemo(() => {
    const set = new Set<string>()
    for (const g of groups) for (const z of stores[g.slug ?? '']?.delivery_zones ?? []) if (z.city.trim().toLowerCase() === city.toLowerCase()) set.add(z.area_name.trim())
    return [...set].sort()
  }, [groups, stores, city])

  const quotes = groups.map((g) => {
    const store = stores[g.slug ?? '']
    if (!store) return { g, fee: null as number | null, problem: null as string | null, days: null as number | null }
    if (method === 'pickup') {
      return store.pickup_enabled && store.pickup_address
        ? { g, fee: 0, problem: null, days: null }
        : { g, fee: null, problem: `${g.name} does not offer pickup.`, days: null }
    }
    if (!city || !area) return { g, fee: null, problem: null, days: null }
    const zone = store.delivery_zones.find((z) => z.city.trim().toLowerCase() === city.toLowerCase() && z.area_name.trim().toLowerCase() === area.toLowerCase())
    return zone ? { g, fee: zone.delivery_fee_paisa, problem: null, days: zone.estimated_delivery_days } : { g, fee: null, problem: `${g.name} does not deliver to ${area}, ${city}.`, days: null }
  })
  const delivery = quotes.reduce((n, q) => n + (q.fee ?? 0), 0)
  const problems = quotes.map((q) => q.problem).filter(Boolean) as string[]
  const pickupPossible = groups.every((g) => stores[g.slug ?? '']?.pickup_enabled && stores[g.slug ?? '']?.pickup_address)

  if (placedUrl) return <Navigate to={placedUrl} replace />
  if (!cart) return <div className="page"><Loading label="Loading your cart" /></div>
  if (cart.items.length === 0) return <Navigate to="/cart" replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    const normalizedPhone = normalizePkMobile(phone)
    if (!normalizedPhone) return setError('Enter a Pakistani mobile number, for example 0300 1234567.')
    if (method === 'delivery' && (!city || !area || address.trim().length < 5)) return setError('Choose your city and area, and write your full address.')
    if (problems.length) return setError(problems.join(' '))
    setBusy(true)
    try {
      const orders = await api<Order[]>('/orders/checkout', {
        method: 'POST',
        body: {
          fulfilment_method: method,
          contact_phone: normalizedPhone,
          ...(method === 'delivery' ? { shipping_city: city, shipping_area: area, shipping_address: address.trim() } : {}),
        },
      })
      // Choose cash on delivery for each new order (the only payment method PakFind offers).
      const failed: string[] = []
      for (const o of orders) {
        try {
          await api('/payments/initiate', { method: 'POST', body: { order_id: o.id, payment_gateway: 'cod' } })
        } catch {
          failed.push(o.id)
        }
      }
      // Remember where to go first: once the (now empty) cart reloads, the empty-cart redirect must not win.
      setPlacedUrl(`/order-placed?ids=${orders.map((o) => o.id).join(',')}${failed.length ? '&cod=retry' : ''}`)
      void refresh()
    } catch (err) {
      setError(errorMessage(err))
      await refresh()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page shop">
      <nav className="crumbs" aria-label="Breadcrumb">
        <Link to="/cart">Cart</Link> <span aria-hidden="true">/</span> <span aria-current="page">Checkout</span>
      </nav>
      <CheckoutSteps current={2} />
      <h1 className="shop__title">Checkout</h1>
      {notices.length > 0 && <Notice tone="warning">{[...new Set(notices)].join(' ')}</Notice>}
      {storesError && <Notice tone="error">{storesError}</Notice>}
      <form className="shop__grid" onSubmit={submit} noValidate>
        <div className="shop__main">
          <section className="checkout-step glass" aria-labelledby="co-method">
            <h2 id="co-method">1. How do you want it?</h2>
            <div className="choice-row">
              <label className={`choice${method === 'delivery' ? ' is-on' : ''}`}>
                <input type="radio" name="method" checked={method === 'delivery'} onChange={() => setMethod('delivery')} />
                <span>
                  <strong>Delivery</strong>
                  <span className="small muted">To your address. Fee depends on your area.</span>
                </span>
              </label>
              <label className={`choice${method === 'pickup' ? ' is-on' : ''}${pickupPossible ? '' : ' is-off'}`}>
                <input type="radio" name="method" checked={method === 'pickup'} disabled={!pickupPossible} onChange={() => setMethod('pickup')} />
                <span>
                  <strong>Pickup from the shop</strong>
                  <span className="small muted">{pickupPossible ? 'Free. Collect it yourself.' : 'Not offered by every seller in your cart.'}</span>
                </span>
              </label>
            </div>
          </section>

          <section className="checkout-step glass" aria-labelledby="co-contact">
            <h2 id="co-contact">2. {method === 'delivery' ? 'Where should it go?' : 'How can the seller reach you?'}</h2>
            {user && (
              <p className="small muted" data-testid="ordering-as">
                Ordering as <strong>{user.full_name}</strong> ({user.email})
              </p>
            )}
            {method === 'delivery' && savedAddresses.length > 0 && (
              <div className="field" style={{ marginBottom: 12 }}>
                <span className="small muted" style={{ display: 'block', marginBottom: 6 }}>Use a saved address:</span>
                <div className="row-actions" style={{ flexWrap: 'wrap' }}>
                  {savedAddresses.map((sa) => (
                    <button
                      key={sa.id}
                      type="button"
                      className={`btn btn--small ${selectedAddressId === sa.id ? '' : 'btn--ghost'}`}
                      onClick={() => {
                        setSelectedAddressId(sa.id)
                        setPhone(localPhone(sa.phone_number))
                        setCity(sa.city)
                        setArea(sa.area)
                        setAddress(sa.address_line)
                      }}
                    >
                      {sa.label} ({sa.area}, {sa.city}){sa.is_default ? ' ★' : ''}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="form-grid">
              <div className="field">
                <label htmlFor="co-phone">Mobile number</label>
                <input id="co-phone" className="input" inputMode="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="0300 1234567" />
                <span className="hint">The seller calls this number about your order.</span>
              </div>
              {method === 'delivery' && (
                <>
                  <div className="field">
                    <label htmlFor="co-city">City</label>
                    <select id="co-city" className="input" value={city} onChange={(e) => { setCity(e.target.value); setArea('') }}>
                      <option value="">{cities.length ? 'Choose a city' : 'No common delivery city'}</option>
                      {cities.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="co-area">Area</label>
                    <select id="co-area" className="input" value={area} onChange={(e) => setArea(e.target.value)} disabled={!city}>
                      <option value="">{city ? 'Choose an area' : 'Choose a city first'}</option>
                      {areas.map((a) => (
                        <option key={a} value={a}>{a}</option>
                      ))}
                    </select>
                  </div>
                  <div className="field form-grid__wide">
                    <label htmlFor="co-address">Full address</label>
                    <textarea id="co-address" className="input" autoComplete="street-address" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="House, street, nearby landmark" />
                  </div>
                </>
              )}
            </div>
            {method === 'delivery' && cities.length === 0 && Object.keys(stores).length > 0 && (
              <Notice tone="warning">The sellers in your cart do not share a delivery city. Order from them separately, or choose pickup if offered.</Notice>
            )}
            {method === 'pickup' &&
              groups.map((g) => {
                const s = stores[g.slug ?? '']
                return s?.pickup_address ? (
                  <p key={g.sellerId} className="small">
                    <strong>{g.name}:</strong> {s.pickup_address}
                    {s.pickup_instructions ? ` (${s.pickup_instructions})` : ''}
                  </p>
                ) : null
              })}
          </section>

          <section className="checkout-step glass" aria-labelledby="co-pay">
            <h2 id="co-pay">3. Payment</h2>
            <label className="choice is-on">
              <input type="radio" checked readOnly />
              <span>
                <strong>Cash on delivery</strong>
                <span className="small muted">Pay the seller in cash when you receive the order. When it arrives, show the seller the delivery code from your account.</span>
              </span>
            </label>
            {gateways.filter((g) => g.gateway !== 'cod').length > 0 ? (
              <p className="small muted">
                Digital wallets ({gateways.filter((g) => g.gateway !== 'cod').map((g) => `${g.gateway.toUpperCase()}: ${g.configured ? g.mode : 'requires merchant credentials'}`).join(' · ')}).
              </p>
            ) : (
              <p className="small muted">Card and mobile wallet payments are not available until merchant credentials are configured.</p>
            )}
          </section>
        </div>

        <aside className="summary glass" aria-label="Order summary">
          <h2>Your orders</h2>
          <ul className="summary__orders">
            {quotes.map((q) => (
              <li key={q.g.sellerId}>
                <span className="summary__seller">{q.g.name}</span>
                <span className="small muted">{q.g.lines.reduce((n, l) => n + l.quantity, 0)} item(s) · {formatPKR(q.g.subtotal)}</span>
                <span className="small">
                  {q.problem ? (
                    <span className="cart-line__warn">{q.problem}</span>
                  ) : q.fee === null ? (
                    <span className="muted">{method === 'delivery' ? 'Delivery fee after you choose an area' : ''}</span>
                  ) : method === 'pickup' ? (
                    'Pickup: free'
                  ) : (
                    `Delivery ${formatPKR(q.fee)}${q.days ? ` · about ${q.days} day${q.days === 1 ? '' : 's'}` : ''}`
                  )}
                </span>
              </li>
            ))}
          </ul>
          <dl>
            <div><dt>Items</dt><dd>{formatPKR(cart.total_amount_paisa)}</dd></div>
            <div><dt>Delivery</dt><dd>{formatPKR(delivery)}</dd></div>
            <div className="summary__total"><dt>Total to pay on delivery</dt><dd>{formatPKR(cart.total_amount_paisa + delivery)}</dd></div>
          </dl>
          {error && <Notice tone="error">{error}</Notice>}
          <button type="submit" className="btn btn--large summary__go" disabled={busy || cartLoading || problems.length > 0}>
            <CartIcon size={18} /> {busy ? 'Placing order…' : 'Place order'}
          </button>
          <p className="small muted">The seller confirms stock when you place the order. If something has sold out, nothing is ordered and you can adjust your cart.</p>
        </aside>
      </form>
    </div>
  )
}

/* ================= Order placed ================= */

export function OrderPlacedPage() {
  const [params] = useSearchParams()
  const ids = (params.get('ids') ?? '').split(',').filter(Boolean)
  const [orders, setOrders] = useState<Order[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [retrying, setRetrying] = useState<string | null>(null)

  const load = () => {
    setError(null)
    Promise.all(ids.map((id) => api<Order>(`/orders/${id}`)))
      .then(setOrders)
      .catch((e) => setError(errorMessage(e)))
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(load, [params])
  useEffect(() => {
    document.title = 'Order placed · PakFind'
  }, [])

  const confirmCod = async (id: string) => {
    setRetrying(id)
    try {
      await api('/payments/initiate', { method: 'POST', body: { order_id: id, payment_gateway: 'cod' } })
      load()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setRetrying(null)
    }
  }

  if (!ids.length) return <Navigate to="/account" replace />
  if (error && !orders) return <div className="page shop"><ErrorState message={error} onRetry={load} /></div>
  if (!orders) return <div className="page shop"><Loading label="Loading your order" /></div>

  return (
    <div className="page shop placed">
      <CheckoutSteps current={3} />
      <div className="placed__hero glass">
        <span className="placed__check" aria-hidden="true">✓</span>
        <h1>Thank you, your order is placed</h1>
        <p>{orders.length > 1 ? `${orders.length} sellers` : 'The seller'} will prepare it and contact you on your mobile number. You pay in cash when it arrives.</p>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="placed__list">
        {orders.map((o) => (
          <li key={o.id} className="glass">
            <div className="placed__row">
              <strong>Order {o.order_number}</strong>
              <span className={`badge ${o.status === 'confirmed' ? 'badge--green' : 'badge--amber'}`}>{o.status === 'confirmed' ? 'Confirmed' : 'Waiting for payment choice'}</span>
            </div>
            <p className="small muted">
              {o.items.map((i) => `${i.quantity} × ${i.product_title ?? 'item'}`).join(', ')} · {o.fulfilment_method === 'pickup' ? 'Pickup' : `Delivery to ${o.shipping_area}, ${o.shipping_city}`}
            </p>
            <p>Total {formatPKR(o.total_amount_paisa)} (cash on delivery)</p>
            {o.status === 'pending_payment' && (
              <button type="button" className="btn btn--small" onClick={() => confirmCod(o.id)} disabled={retrying === o.id}>
                {retrying === o.id ? 'Confirming…' : 'Confirm cash on delivery'}
              </button>
            )}
          </li>
        ))}
      </ul>
      <div className="placed__next">
        <h2>What happens next</h2>
        <ol>
          <li>The seller prepares your order. You get a notification at each step.</li>
          <li>When it is out for delivery, open <Link to="/account">My account</Link> → My orders and show the seller your delivery code.</li>
          <li>Pay the seller in cash. After delivery you can review the product.</li>
        </ol>
        <div className="row-actions">
          <Link to="/account" className="btn">See my orders</Link>
          <Link to="/products" className="btn btn--ghost">Continue shopping</Link>
        </div>
      </div>
    </div>
  )
}

/** Cart → Details → Order placed. Purely a progress indicator; navigation stays with the page buttons. */
export function CheckoutSteps({ current }: { current: 1 | 2 | 3 }) {
  const steps = ['Cart', 'Delivery & payment', 'Order placed']
  return (
    <ol className="co-steps" aria-label="Checkout progress">
      {steps.map((label, i) => {
        const n = i + 1
        const state = n < current ? 'done' : n === current ? 'current' : 'next'
        return (
          <li key={label} className={`co-steps__item is-${state}`} aria-current={state === 'current' ? 'step' : undefined}>
            <span className="co-steps__dot" aria-hidden="true">
              {state === 'done' ? '✓' : n}
            </span>
            <span className="co-steps__label">{label}</span>
          </li>
        )
      })}
    </ol>
  )
}
