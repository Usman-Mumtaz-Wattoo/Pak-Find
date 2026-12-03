import { useState } from 'react'
import { useCompareOptional } from '../compare/CompareContext'

interface CompareButtonProps {
  productId: string
  productTitle: string
  productSlug: string
  compact?: boolean
}

export function CompareButton({ productId, productTitle, productSlug, compact = false }: CompareButtonProps) {
  const compare = useCompareOptional()
  const [limitNotice, setLimitNotice] = useState(false)

  if (!compare) return null

  const selected = compare.isSelected(productId)
  const atLimit = !selected && compare.items.length >= compare.maxItems

  const onClick = () => {
    if (atLimit) {
      setLimitNotice(true)
      return
    }
    setLimitNotice(false)
    compare.toggle({ id: productId, title: productTitle, slug: productSlug })
  }

  return (
    <span className="compare-action">
      <button
        type="button"
        className={`btn btn--ghost btn--small${selected ? ' is-compared' : ''}`}
        aria-pressed={selected}
        aria-label={selected ? `Remove ${productTitle} from comparison` : `Add ${productTitle} to comparison`}
        onClick={onClick}
      >
        {selected ? (compact ? '✓ Compare' : '✓ Selected for comparison') : compact ? '+ Compare' : '+ Compare product'}
      </button>
      {limitNotice && (
        <span className="small" role="status" style={{ color: 'var(--danger)', marginLeft: 6 }}>
          Max {compare.maxItems} items
        </span>
      )}
    </span>
  )
}
