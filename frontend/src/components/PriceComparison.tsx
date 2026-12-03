import { Link } from 'react-router-dom'
import type { DeliveryArea, ProductSummary } from '../api/types'
import { formatPKR } from '../lib/format'
import { AddToCartButton } from './AddToCartButton'
import { CATEGORY_SLUG_BY_NAME, CategoryArt } from './CategoryArt'
import { CompareButton } from './CompareButton'
import { ProductPhoto } from './ProductPhoto'

const PRICE_STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  verified_price: { label: 'Verified price', cls: 'badge--green' },
  seller_reported: { label: 'Seller price', cls: 'badge--grey' },
  external_price: { label: 'External price', cls: 'badge--amber' },
  unavailable: { label: 'Price unavailable', cls: 'badge--red' },
}

/** "Delivers in Lahore (3 areas) from Rs 150" — built only from the seller's own delivery settings. */
function availabilityLabel(p: ProductSummary): string {
  switch (p.availability_status) {
    case 'recently_confirmed':
      return 'Recently confirmed'
    case 'confirmed_unavailable':
      return 'Confirmed unavailable'
    case 'outdated':
      return 'Outdated listing'
    case 'unconfirmed':
      return p.in_stock === false ? 'Out of stock' : 'In stock (unconfirmed)'
    default:
      return p.in_stock === false ? 'Out of stock' : 'In stock'
  }
}

function deliveryText(areas: DeliveryArea[] = [], pickup = false, status?: string): string {
  if (status === 'external_brand') return 'See brand website'
  const parts: string[] = []
  if (areas.length) {
    const cities = [...new Set(areas.map((a) => a.city))]
    const fee = Math.min(...areas.map((a) => a.fee_paisa))
    const where = cities.length === 1 ? `${cities[0]} (${areas.length} area${areas.length === 1 ? '' : 's'})` : cities.slice(0, 3).join(', ') + (cities.length > 3 ? ` +${cities.length - 3}` : '')
    parts.push(`Delivers in ${where}, from ${formatPKR(fee)}`)
  }
  if (pickup) parts.push('Pickup from the shop')
  return parts.length ? parts.join(' · ') : 'Delivery fee unknown'
}

/**
 * Search-based price comparison: every matching PakFind listing as its own row, cheapest
 * first, with the shop, its price, stock and delivery. Listings are never merged — two
 * shops' "white kurta" may differ in fabric, size or quality — and official Pakistani brand
 * listings are clearly labelled with external website links.
 */
export function PriceComparison({ items, total, query }: { items: ProductSummary[]; total: number; query: string }) {
  const shops = new Set(items.map((p) => p.seller_slug ?? p.seller_name)).size
  const inStockPriced = items.filter((p) => p.in_stock !== false && p.base_price_paisa !== null)
  const lowest = inStockPriced.length ? Math.min(...inStockPriced.map((p) => p.base_price_paisa!)) : null
  return (
    <div className="price-compare" data-testid="price-comparison">
      <p className="price-compare__summary">
        <strong>
          {items.length} offer{items.length === 1 ? '' : 's'} from {shops} shop{shops === 1 ? '' : 's'}
        </strong>
        {query ? <> for “{query}”</> : null}
        {lowest !== null && (
          <>
            {' '}· lowest in stock <strong>{formatPKR(lowest)}</strong>
          </>
        )}
        {total > items.length && <span className="muted"> (showing {items.length} of {total}; see the next page for more)</span>}
      </p>
      <div className="price-compare__table" role="table" aria-label="Offers from different shops">
        <div className="price-compare__row price-compare__row--head" role="row">
          <span role="columnheader">Product</span>
          <span role="columnheader">Shop</span>
          <span role="columnheader">Price</span>
          <span role="columnheader">Availability</span>
          <span role="columnheader">Delivery</span>
          <span role="columnheader">
            <span className="visually-hidden">Add to cart</span>
          </span>
        </div>
        {items.map((p) => {
          const isBrand = p.purchase_mode === 'external_brand_site' || p.listing_type === 'official_brand'
          const isLowest = lowest !== null && p.base_price_paisa !== null && p.base_price_paisa === lowest && p.in_stock !== false
          const variantsText = [
            p.available_sizes?.length ? `Sizes: ${p.available_sizes.join(', ')}` : null,
            p.available_colors?.length ? `Colors: ${p.available_colors.join(', ')}` : null,
          ]
            .filter(Boolean)
            .join(' · ')
          return (
            <div className="price-compare__row" role="row" key={p.id} data-testid="offer-row">
              <span role="cell" className="price-compare__product">
                <span className="price-compare__thumb">
                  <ProductPhoto url={p.primary_image_url} width={64} height={64} fallback={<CategoryArt slug={CATEGORY_SLUG_BY_NAME[p.category_name]} size={26} />} />
                </span>
                <span className="price-compare__name">
                  {isBrand && p.external_url ? (
                    <a href={p.external_url} target="_blank" rel="noopener noreferrer">{p.title}</a>
                  ) : (
                    <Link to={`/products/${p.slug}`}>{p.title}</Link>
                  )}
                  <span className="small muted">
                    {p.category_name}
                    {isBrand && (
                      <>
                        {' '}
                        <span className="badge badge--glaze">Official Brand</span>
                      </>
                    )}
                    {p.is_sample && (
                      <>
                        {' '}
                        <span className="badge badge--amber">Demo</span>
                      </>
                    )}
                  </span>
                  {variantsText && <span className="small muted">{variantsText}</span>}
                </span>
              </span>
              <span role="cell" className="price-compare__shop">
                {p.seller_slug ? <Link to={`/stores/${p.seller_slug}`}>{p.seller_name}</Link> : p.seller_name}
                <span className="small muted">
                  {p.seller_area}, {p.seller_city}
                  {p.seller_verification_status === 'verified' ? ' · verified' : ''}
                </span>
              </span>
              <span role="cell" className="price-compare__price">
                <span className="price-compare__label">Price</span>
                <strong>{p.base_price_paisa !== null ? formatPKR(p.base_price_paisa) : 'See brand site'}</strong>
                {p.estimated_total_paisa !== null && p.estimated_total_paisa !== undefined && (
                  <span className="small muted">Est. total {formatPKR(p.estimated_total_paisa)}</span>
                )}
                {p.price_status && PRICE_STATUS_BADGE[p.price_status] && (
                  <span className={`badge ${PRICE_STATUS_BADGE[p.price_status].cls}`}>{PRICE_STATUS_BADGE[p.price_status].label}</span>
                )}
                {isLowest && shops > 1 && <span className="badge badge--green">Lowest</span>}
              </span>
              <span role="cell" className={`price-compare__stock${p.in_stock === false ? ' is-out' : ''}`}>
                <span className="price-compare__label">Availability</span>
                {availabilityLabel(p)}
              </span>
              <span role="cell" className="price-compare__delivery small">
                <span className="price-compare__label">Delivery</span>
                {deliveryText(p.delivery_areas, p.pickup_available, p.delivery_status)}
              </span>
              <span role="cell" className="price-compare__action">
                {isBrand && p.external_url ? (
                  <a className="btn btn--ghost btn--small" href={p.external_url} target="_blank" rel="noopener noreferrer">
                    Visit brand site ↗
                  </a>
                ) : (
                  <div className="row-actions">
                    <AddToCartButton productId={p.id} slug={p.slug} soldOut={p.in_stock === false} />
                    <CompareButton productId={p.id} productTitle={p.title} productSlug={p.slug} compact />
                  </div>
                )}
              </span>
            </div>
          )
        })}
      </div>
      <p className="small muted price-compare__note">
        Prices, stock and delivery are what each seller entered on PakFind; cash on delivery. Listings that look alike can still differ in fabric, size or
        quality, so open each one before you choose. Only PakFind sellers are compared: PakFind does not show prices from other websites.
      </p>
    </div>
  )
}
