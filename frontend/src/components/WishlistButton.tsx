import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { useWishlistOptional } from '../wishlist/WishlistContext'

interface WishlistButtonProps {
  productId: string
  productTitle?: string
  compact?: boolean
}

export function WishlistButton({ productId, productTitle, compact = false }: WishlistButtonProps) {
  const { user } = useAuth()
  const wishlist = useWishlistOptional()
  const navigate = useNavigate()
  const location = useLocation()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const saved = Boolean(user && wishlist?.isSaved(productId))

  const handleClick = async () => {
    if (!user) {
      const next = encodeURIComponent(location.pathname + location.search)
      navigate(`/login?next=${next}`)
      return
    }
    if (!wishlist || busy) return
    setBusy(true)
    setError(null)
    try {
      await wishlist.toggle(productId)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const label = saved
    ? `Remove ${productTitle ?? 'product'} from wishlist`
    : `Save ${productTitle ?? 'product'} to wishlist`

  return (
    <span className="wishlist-action">
      <button
        type="button"
        className={`btn btn--ghost btn--small${saved ? ' is-saved' : ''}`}
        aria-pressed={saved}
        aria-label={label}
        title={label}
        disabled={busy}
        onClick={handleClick}
      >
        {busy ? '…' : saved ? (compact ? '♥ Saved' : '♥ Saved to wishlist') : compact ? '♡ Save' : '♡ Save to wishlist'}
      </button>
      {error && (
        <span className="small" role="alert" style={{ color: 'var(--red)', marginLeft: 6 }}>
          {error}
        </span>
      )}
    </span>
  )
}
