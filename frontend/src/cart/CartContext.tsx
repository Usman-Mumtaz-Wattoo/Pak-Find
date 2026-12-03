import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'

export interface CartLine {
  id: string
  product_id: string
  product_title: string
  product_slug?: string | null
  variant_id?: string | null
  variant_title?: string | null
  quantity: number
  unit_price_paisa: number
  list_price_paisa?: number | null
  total_price_paisa: number
  image_url?: string | null
  seller_id: string
  seller_name: string
  seller_slug?: string | null
  seller_city?: string | null
  available_stock?: number | null
  bargain_applied?: boolean
}

export interface Cart {
  items: CartLine[]
  total_items: number
  total_amount_paisa: number
}

/** What the browser keeps for a guest: ids and quantities only. Prices always come from the server. */
interface GuestLine {
  product_id: string
  variant_id: string | null
  quantity: number
}

interface GuestCartItem {
  product_id: string
  variant_id: string
  quantity: number
  product_title: string
  product_slug: string
  variant_title?: string | null
  seller_id: string
  seller_name: string
  seller_slug?: string | null
  seller_city?: string | null
  unit_price_paisa: number
  list_price_paisa: number
  total_price_paisa: number
  image_url?: string | null
  available_stock: number
}

interface CartIssue {
  product_id: string
  variant_id?: string | null
  reason: 'unavailable' | 'choose_variant' | 'out_of_stock' | 'quantity_reduced' | string
  detail: string
}

interface GuestCart {
  items: GuestCartItem[]
  total_items: number
  total_amount_paisa: number
  issues: CartIssue[]
}

interface CartState {
  cart: Cart | null
  count: number
  loading: boolean
  /** True while nobody is signed in: the cart lives in this browser until checkout. */
  isGuest: boolean
  /** Messages about lines the server dropped or reduced (sold out, no longer available, ...). */
  notices: string[]
  clearNotices: () => void
  /** Reload from the server (the server is the only source of truth for prices and stock). */
  refresh: () => Promise<void>
  add: (productId: string, variantId?: string | null, quantity?: number) => Promise<void>
  setQuantity: (lineId: string, quantity: number) => Promise<void>
  remove: (lineId: string) => Promise<void>
}

const CartContext = createContext<CartState | null>(null)
const GUEST_KEY = 'pakfind.guestCart'
const MAX_LINES = 50
const MAX_QTY = 100

function readGuest(): GuestLine[] {
  try {
    const raw = JSON.parse(localStorage.getItem(GUEST_KEY) ?? '[]') as unknown
    if (!Array.isArray(raw)) return []
    return raw
      .filter((l): l is GuestLine => typeof l?.product_id === 'string' && Number.isInteger(l?.quantity) && l.quantity > 0)
      .map((l) => ({ product_id: l.product_id, variant_id: typeof l.variant_id === 'string' ? l.variant_id : null, quantity: Math.min(MAX_QTY, l.quantity) }))
      .slice(0, MAX_LINES)
  } catch {
    return []
  }
}

function writeGuest(lines: GuestLine[]) {
  try {
    if (lines.length) localStorage.setItem(GUEST_KEY, JSON.stringify(lines))
    else localStorage.removeItem(GUEST_KEY)
  } catch {
    /* storage blocked (private mode): the cart lasts for this page view only */
  }
}

/** Guest line ids are "<product>:<variant>" so the cart page can address them like server lines. */
const guestId = (productId: string, variantId: string | null | undefined) => `${productId}:${variantId ?? ''}`

function fromGuest(g: GuestCart): Cart {
  return {
    items: g.items.map((i) => ({ ...i, id: guestId(i.product_id, i.variant_id), bargain_applied: false })),
    total_items: g.total_items,
    total_amount_paisa: g.total_amount_paisa,
  }
}

export function CartProvider({ children }: { children: ReactNode }) {
  const { user, loading: authLoading } = useAuth()
  const [cart, setCart] = useState<Cart | null>(null)
  const [loading, setLoading] = useState(false)
  const [notices, setNotices] = useState<string[]>([])
  // In-memory copy, so the cart still works for this page view if storage is blocked.
  const guestLines = useRef<GuestLine[]>(readGuest())

  const saveGuest = (lines: GuestLine[]) => {
    guestLines.current = lines
    writeGuest(lines)
  }

  /** Ask the server to price the guest lines; keep only what it accepted, as it returned it. */
  const priceGuest = useCallback(async (lines: GuestLine[]) => {
    if (!lines.length) {
      setCart({ items: [], total_items: 0, total_amount_paisa: 0 })
      return
    }
    const priced = await api<GuestCart>('/cart/guest/preview', { method: 'POST', body: { items: lines }, noRefresh: true })
    saveGuest(priced.items.map((i) => ({ product_id: i.product_id, variant_id: i.variant_id, quantity: i.quantity })))
    if (priced.issues.length) setNotices((n) => [...n, ...priced.issues.map((i) => i.detail)])
    setCart(fromGuest(priced))
  }, [])

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      if (user) setCart(await api<Cart>('/cart'))
      else await priceGuest(guestLines.current)
    } catch {
      // The cart page shows its own error; the header simply shows no count.
    } finally {
      setLoading(false)
    }
  }, [user, priceGuest])

  // After login or sign-up, move the guest cart into the account (server keeps the larger
  // quantity for lines already there, so nothing is doubled), then forget the browser copy.
  useEffect(() => {
    if (authLoading) return
    let cancelled = false
    void (async () => {
      if (user && guestLines.current.length) {
        setLoading(true)
        try {
          const merged = await api<{ cart: Cart; issues: CartIssue[] }>('/cart/merge', { method: 'POST', body: { items: guestLines.current } })
          saveGuest([])
          if (!cancelled) {
            setCart(merged.cart)
            if (merged.issues.length) setNotices((n) => [...n, ...merged.issues.map((i) => i.detail)])
          }
        } catch {
          if (!cancelled) await refresh()
        } finally {
          if (!cancelled) setLoading(false)
        }
        return
      }
      if (!cancelled) await refresh()
    })()
    return () => {
      cancelled = true
    }
  }, [user, authLoading, refresh])

  const add = useCallback(
    async (productId: string, variantId?: string | null, quantity = 1) => {
      if (user) {
        await api('/cart', { method: 'POST', body: { product_id: productId, variant_id: variantId ?? null, quantity } })
        await refresh()
        return
      }
      // Check the single line first so the shopper gets the same answers as a signed-in cart.
      const check = await api<GuestCart>('/cart/guest/preview', {
        method: 'POST',
        body: { items: [{ product_id: productId, variant_id: variantId ?? null, quantity }] },
        noRefresh: true,
      })
      const issue = check.issues[0]
      if (!check.items.length) {
        throw new ApiError(400, issue?.reason === 'choose_variant' ? 'Please choose a variant (size, colour) first.' : issue?.detail ?? 'This product cannot be added.', issue?.reason)
      }
      const item = check.items[0]
      const lines = [...guestLines.current]
      const at = lines.findIndex((l) => l.product_id === item.product_id && (l.variant_id === item.variant_id || l.variant_id === null))
      const already = at >= 0 ? lines[at].quantity : 0
      if (already + quantity > item.available_stock) {
        throw new ApiError(400, `Insufficient stock (available: ${item.available_stock}).`, 'out_of_stock')
      }
      if (at >= 0) lines[at] = { product_id: item.product_id, variant_id: item.variant_id, quantity: already + quantity }
      else {
        if (lines.length >= MAX_LINES) throw new ApiError(400, `A cart can hold up to ${MAX_LINES} different items.`, 'cart_full')
        lines.push({ product_id: item.product_id, variant_id: item.variant_id, quantity })
      }
      saveGuest(lines)
      await refresh()
    },
    [user, refresh],
  )

  const setQuantity = useCallback(
    async (lineId: string, quantity: number) => {
      if (user) {
        setCart(await api<Cart>(`/cart/${lineId}`, { method: 'PATCH', body: { quantity } }))
        return
      }
      saveGuest(guestLines.current.map((l) => (guestId(l.product_id, l.variant_id) === lineId ? { ...l, quantity } : l)))
      await refresh()
    },
    [user, refresh],
  )

  const remove = useCallback(
    async (lineId: string) => {
      if (user) await api(`/cart/${lineId}`, { method: 'DELETE' })
      else saveGuest(guestLines.current.filter((l) => guestId(l.product_id, l.variant_id) !== lineId))
      await refresh()
    },
    [user, refresh],
  )

  const clearNotices = useCallback(() => setNotices([]), [])

  const value = useMemo<CartState>(
    () => ({ cart, count: cart?.total_items ?? 0, loading, isGuest: !user, notices, clearNotices, refresh, add, setQuantity, remove }),
    [cart, user, loading, notices, clearNotices, refresh, add, setQuantity, remove],
  )
  return <CartContext.Provider value={value}>{children}</CartContext.Provider>
}

export function useCart(): CartState {
  const ctx = useContext(CartContext)
  if (!ctx) throw new Error('useCart must be used inside CartProvider')
  return ctx
}
