import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { ComparedProduct } from '../api/types'
import { useCompareOptional } from '../compare/CompareContext'
import { AddToCartButton } from '../components/AddToCartButton'
import { CategoryArt } from '../components/CategoryArt'
import { ProductPhoto } from '../components/ProductPhoto'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatDate, formatPKR } from '../lib/format'
import { useApi } from '../lib/useApi'
import '../styles/discover.css'

export default function Compare() {
  const [params, setParams] = useSearchParams()
  const compare = useCompareOptional()
  const [city, setCity] = useState(params.get('city') ?? '')
  const [area, setArea] = useState(params.get('area') ?? '')

  const urlIds = useMemo(() => {
    const raw = params.getAll('ids').flatMap((v) => v.split(',')).map((s) => s.trim()).filter(Boolean)
    return [...new Set(raw)].slice(0, 4)
  }, [params])

  const ids = urlIds.length >= 2 ? urlIds : (compare?.items.map((i) => i.id) ?? []).slice(0, 4)
  const cities = useApi((signal) => api<string[]>('/search/cities', { signal }), [])

  const comparison = useApi(
    (signal) =>
      ids.length >= 2
        ? api<ComparedProduct[]>('/products/compare', {
            signal,
            query: {
              ids,
              city: city.trim() || undefined,
              area: area.trim() || undefined,
            },
          })
        : Promise.resolve([]),
    [ids.join(','), city, area],
  )

  useEffect(() => {
    document.title = 'Compare products · PakFind'
  }, [])

  const removeId = (id: string) => {
    compare?.remove(id)
    if (urlIds.length > 0) {
      const nextIds = urlIds.filter((x) => x !== id)
      const next = new URLSearchParams(params)
      next.delete('ids')
      for (const n of nextIds) next.append('ids', n)
      setParams(next)
    }
  }

  const items = comparison.data ?? []
  const warnings = [...new Set(items.flatMap((i) => i.comparison_warnings ?? []))]

  return (
    <div className="page compare">
      <nav className="crumbs" aria-label="Breadcrumb">
        <Link to="/">Home</Link> <span aria-hidden="true">/</span> <Link to="/products">Products</Link> <span aria-hidden="true">/</span>{' '}
        <span aria-current="page">Compare</span>
      </nav>

      <div className="compare__head">
        <div>
          <h1>Side-by-side comparison</h1>
          <p className="muted">Compare 2 to 4 local-shop products with delivery charges and availability side by side.</p>
        </div>
        {ids.length >= 2 && (
          <div className="compare__location">
            <label>
              <span className="small muted">Estimate delivery in</span>
              <select className="input" value={city} onChange={(e) => setCity(e.target.value)} aria-label="City for delivery estimation">
                <option value="">Any seller city</option>
                {(cities.data ?? []).map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </label>
            <label>
              <span className="small muted">Area (optional)</span>
              <input className="input" placeholder="e.g. Gulberg" value={area} onChange={(e) => setArea(e.target.value)} />
            </label>
          </div>
        )}
      </div>

      {ids.length < 2 ? (
        <EmptyState
          title="Select 2 to 4 products to compare"
          action={<Link className="btn" to="/products">Browse products</Link>}
        >
          Click “+ Compare” on any local product card or product detail page, then return here to inspect prices, stock, and delivery totals together.
        </EmptyState>
      ) : comparison.loading ? (
        <Loading label="Comparing products" />
      ) : comparison.error ? (
        <ErrorState message={comparison.error} onRetry={comparison.reload} />
      ) : items.length < 2 ? (
        <EmptyState title="Not enough available products to compare" action={<Link className="btn" to="/products">Browse products</Link>}>
          One or more selected products could not be loaded.
        </EmptyState>
      ) : (
        <>
          {warnings.length > 0 && (
            <div className="notice notice--warning" role="status" style={{ marginBottom: 16 }}>
              {warnings.map((w) => (
                <div key={w}>{w}</div>
              ))}
            </div>
          )}

          <div className="table-wrap">
            <table className="data compare-table">
              <thead>
                <tr>
                  <th scope="col">Feature</th>
                  {items.map((p) => (
                    <th scope="col" key={p.id}>
                      <span className="compare-table__art">
                        <ProductPhoto
                          url={p.images?.[0]?.image_url ?? null}
                          width={72}
                          height={72}
                          fallback={<CategoryArt size={36} />}
                        />
                      </span>
                      <Link to={`/products/${p.slug}`}>{p.title}</Link>
                      {p.is_cheapest_total === true && (
                        <div style={{ marginTop: 6 }}>
                          <span className="badge badge--green">Cheapest total</span>
                        </div>
                      )}
                      <div style={{ marginTop: 8 }}>
                        <button type="button" className="link-button small" onClick={() => removeId(p.id)}>
                          Remove
                        </button>
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">Product price</th>
                  {items.map((p) => (
                    <td key={p.id}>
                      <strong>
                        {p.min_price_paisa === p.max_price_paisa
                          ? formatPKR(p.min_price_paisa)
                          : `${formatPKR(p.min_price_paisa)} – ${formatPKR(p.max_price_paisa)}`}
                      </strong>
                      {p.price_status && <div className="small muted">{p.price_status.replace(/_/g, ' ')}</div>}
                    </td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Estimated delivery</th>
                  {items.map((p) => (
                    <td key={p.id}>
                      {p.delivery_status === 'known' && p.estimated_delivery_paisa != null
                        ? formatPKR(p.estimated_delivery_paisa)
                        : p.delivery_status === 'pickup_only'
                          ? 'Rs 0 (Pickup only)'
                          : 'Delivery fee unknown'}
                      {p.pickup_available && <div className="small muted">Shop pickup available</div>}
                    </td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Est. total cost</th>
                  {items.map((p) => (
                    <td key={p.id} className={p.is_cheapest_total ? 'best' : undefined}>
                      {p.estimated_total_paisa != null ? formatPKR(p.estimated_total_paisa) : 'Unknown'}
                    </td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Availability</th>
                  {items.map((p) => (
                    <td key={p.id}>
                      <span className={`badge ${p.in_stock ? 'badge--green' : 'badge--red'}`}>
                        {p.availability_status ? p.availability_status.replace(/_/g, ' ') : p.in_stock ? 'In stock' : 'Out of stock'}
                      </span>
                      {p.availability_confirmed_at && (
                        <div className="small muted">Confirmed {formatDate(p.availability_confirmed_at)}</div>
                      )}
                    </td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Seller</th>
                  {items.map((p) => (
                    <td key={p.id}>
                      {p.seller_slug ? <Link to={`/stores/${p.seller_slug}`}>{p.seller_name}</Link> : p.seller_name ?? '—'}
                      {p.seller_city && <div className="small muted">{p.seller_city}</div>}
                    </td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Category &amp; Brand</th>
                  {items.map((p) => (
                    <td key={p.id}>
                      {p.category_name ?? '—'}
                      {p.brand_name && <div className="small muted">Brand: {p.brand_name}</div>}
                    </td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Rating</th>
                  {items.map((p) => (
                    <td key={p.id}>
                      {p.rating_count ? `${p.rating_average?.toFixed(1)} / 5 (${p.rating_count})` : 'No reviews yet'}
                    </td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Bargaining</th>
                  {items.map((p) => (
                    <td key={p.id}>{p.bargaining_enabled ? 'Accepts price offers' : 'Fixed price'}</td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Actions</th>
                  {items.map((p) => (
                    <td key={p.id}>
                      <div className="row-actions">
                        <AddToCartButton productId={p.id} slug={p.slug} soldOut={!p.in_stock} />
                        <Link className="btn btn--ghost btn--small" to={`/products/${p.slug}`}>
                          View details
                        </Link>
                      </div>
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
