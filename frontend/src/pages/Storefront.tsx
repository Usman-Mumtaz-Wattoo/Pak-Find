import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { SearchPage } from '../api/types'
import { ProductCard, ProductCardSkeleton } from '../components/ProductCard'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatPKR } from '../lib/format'
import { useApi } from '../lib/useApi'
import '../styles/discover.css'
import '../styles/shop.css'

interface Store {
  id: string
  slug: string
  business_name: string
  description?: string | null
  city: string
  primary_area: string
  pickup_enabled: boolean
  pickup_address?: string | null
  rating_average?: number | null
  rating_count: number
  whatsapp_url?: string | null
  delivery_zones: { city: string; area_name: string; delivery_fee_paisa: number }[]
}

/** /stores/:slug — a verified seller's public storefront. */
export default function Storefront() {
  const { slug = '' } = useParams()
  const [page, setPage] = useState(1)
  const store = useApi((signal) => api<Store>(`/sellers/${encodeURIComponent(slug)}`, { signal }), [slug])
  const products = useApi((signal) => api<SearchPage>('/search/products', { signal, query: { seller_slug: slug, page, page_size: 12, sort_by: 'newest' } }), [slug, page])

  useEffect(() => {
    if (store.data) document.title = `${store.data.business_name} · PakFind`
  }, [store.data])

  if (store.loading) return <div className="page"><Loading label="Loading store" /></div>
  if (store.error || !store.data)
    return (
      <div className="page shop">
        <EmptyState title="This store is not available" action={<Link className="btn btn--small" to="/products">Browse products</Link>}>
          It may not be verified yet, or it is no longer active.
        </EmptyState>
      </div>
    )
  const s = store.data
  const fees = s.delivery_zones.map((z) => z.delivery_fee_paisa)
  return (
    <div className="page shop">
      <nav className="crumbs" aria-label="Breadcrumb">
        <Link to="/">Home</Link> <span aria-hidden="true">/</span> <span aria-current="page">{s.business_name}</span>
      </nav>
      <header className="store-hero">
        <h1>{s.business_name}</h1>
        <p className="store-hero__meta">
          <span>{s.primary_area}, {s.city}</span>
          <span className="badge badge--green">Verified seller</span>
          {s.rating_count ? <span className="badge badge--amber">{s.rating_average?.toFixed(1)} / 5 · {s.rating_count} reviews</span> : <span className="badge badge--grey">No reviews yet</span>}
        </p>
        {s.description && <p>{s.description}</p>}
        <div className="store-hero__facts">
          <span>
            <strong>{s.delivery_zones.length ? `${s.delivery_zones.length} area${s.delivery_zones.length === 1 ? '' : 's'}` : 'No delivery'}</strong>
            {fees.length ? `Delivery from ${formatPKR(Math.min(...fees))}` : 'Pickup only'}
          </span>
          <span>
            <strong>{s.pickup_enabled ? 'Pickup available' : 'No pickup'}</strong>
            {s.pickup_enabled && s.pickup_address ? s.pickup_address : 'Delivery only'}
          </span>
          <span>
            <strong>Cash on delivery</strong>
            Pay when it arrives
          </span>
        </div>
        {s.whatsapp_url && (
          <a className="btn btn--ghost btn--small" href={s.whatsapp_url} target="_blank" rel="noopener noreferrer" style={{ marginTop: 16 }}>
            WhatsApp the seller
          </a>
        )}
      </header>
      <h2>Products from {s.business_name}</h2>
      {products.error ? (
        <ErrorState message={products.error} onRetry={products.reload} />
      ) : products.loading ? (
        <div className="product-grid">{Array.from({ length: 4 }, (_, i) => <ProductCardSkeleton key={i} />)}</div>
      ) : products.data && products.data.items.length ? (
        <>
          <div className="product-grid">
            {products.data.items.map((p) => (
              <ProductCard key={p.id} product={p} />
            ))}
          </div>
          {products.data.total_pages > 1 && (
            <div className="pager">
              <button type="button" className="btn btn--ghost btn--small" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <span className="small">Page {page} of {products.data.total_pages}</span>
              <button type="button" className="btn btn--ghost btn--small" disabled={page >= products.data.total_pages} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          )}
        </>
      ) : (
        <EmptyState title="No products yet">This store has not published products yet.</EmptyState>
      )}
    </div>
  )
}
