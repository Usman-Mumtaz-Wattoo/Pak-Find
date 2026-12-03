import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, errorMessage } from '../api/client'
import { useCart } from '../cart/CartContext'

export function CartIcon({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M3 4h2.2l2.3 11.2a1.6 1.6 0 0 0 1.6 1.3h8.6a1.6 1.6 0 0 0 1.6-1.2L21 8H6.2" />
      <circle cx="10" cy="20" r="1.3" />
      <circle cx="17.5" cy="20" r="1.3" />
    </svg>
  )
}

/**
 * "Add to cart" for a product card. Works without an account (the cart is kept in this
 * browser until checkout). Products with options (size, colour) send the shopper to the
 * product page to choose one.
 */
export function AddToCartButton({ productId, slug, className = '', soldOut = false }: { productId: string; slug: string; className?: string; soldOut?: boolean }) {
  const { add } = useCart()
  const navigate = useNavigate()
  const [state, setState] = useState<'idle' | 'busy' | 'added' | 'error'>('idle')
  const [message, setMessage] = useState<string | null>(null)

  const click = async () => {
    setState('busy')
    setMessage(null)
    try {
      await add(productId)
      setState('added')
      window.setTimeout(() => setState('idle'), 2200)
    } catch (err) {
      if (err instanceof ApiError && (err.code === 'choose_variant' || /choose a variant/i.test(err.message))) {
        navigate(`/products/${slug}?choose=1`)
        return
      }
      setMessage(errorMessage(err))
      setState('error')
    }
  }

  return (
    <div className={`add-to-cart ${className}`}>
      <button type="button" className={`btn btn--small add-to-cart__btn${state === 'added' ? ' is-added' : ''}`} onClick={click} disabled={state === 'busy' || soldOut} aria-live="polite">
        <CartIcon size={16} />
        {soldOut ? 'Out of stock' : state === 'busy' ? 'Adding…' : state === 'added' ? 'Added to cart' : 'Add to cart'}
      </button>
      {state === 'error' && message && (
        <p className="add-to-cart__error" role="alert">
          {message}
        </p>
      )}
    </div>
  )
}
