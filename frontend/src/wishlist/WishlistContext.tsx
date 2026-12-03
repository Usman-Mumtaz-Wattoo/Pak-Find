import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, errorMessage } from '../api/client'
import type { WishlistItem, WishlistResponse } from '../api/types'
import { useAuth } from '../auth/AuthContext'

interface WishlistState {
  items: WishlistItem[]
  savedIds: Set<string>
  loading: boolean
  error: string | null
  reload: () => Promise<void>
  isSaved: (productId: string) => boolean
  toggle: (productId: string) => Promise<boolean>
  remove: (productId: string) => Promise<void>
}

const WishlistContext = createContext<WishlistState | null>(null)

export function WishlistProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const [items, setItems] = useState<WishlistItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const reload = useCallback(async () => {
    if (!user) {
      setItems([])
      setError(null)
      return
    }
    setLoading(true)
    setError(null)
    try {
      const res = await api<WishlistResponse>('/wishlist', { query: { limit: 100 } })
      setItems(res.items)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [user])

  useEffect(() => {
    void reload()
  }, [reload])

  const savedIds = useMemo(() => new Set(items.map((i) => i.product_id)), [items])

  const isSaved = useCallback((productId: string) => savedIds.has(productId), [savedIds])

  const toggle = useCallback(
    async (productId: string): Promise<boolean> => {
      if (savedIds.has(productId)) {
        await api(`/wishlist/${productId}`, { method: 'DELETE' })
        setItems((prev) => prev.filter((i) => i.product_id !== productId))
        return false
      }
      const created = await api<WishlistItem>('/wishlist', {
        method: 'POST',
        body: { product_id: productId },
      })
      setItems((prev) => (prev.some((i) => i.product_id === productId) ? prev : [created, ...prev]))
      return true
    },
    [savedIds],
  )

  const remove = useCallback(async (productId: string) => {
    await api(`/wishlist/${productId}`, { method: 'DELETE' })
    setItems((prev) => prev.filter((i) => i.product_id !== productId))
  }, [])

  const value = useMemo<WishlistState>(
    () => ({ items, savedIds, loading, error, reload, isSaved, toggle, remove }),
    [items, savedIds, loading, error, reload, isSaved, toggle, remove],
  )

  return <WishlistContext.Provider value={value}>{children}</WishlistContext.Provider>
}

export function useWishlist(): WishlistState {
  const ctx = useContext(WishlistContext)
  if (!ctx) throw new Error('useWishlist must be used inside WishlistProvider')
  return ctx
}

export function useWishlistOptional(): WishlistState | null {
  return useContext(WishlistContext)
}
