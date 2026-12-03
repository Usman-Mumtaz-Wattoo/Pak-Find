import { Link } from 'react-router-dom'
import type { ProductSummary } from '../api/types'
import { formatPKR } from '../lib/format'
import { AddToCartButton } from './AddToCartButton'
import { CATEGORY_SLUG_BY_NAME, CategoryArt } from './CategoryArt'
import { CompareButton } from './CompareButton'
import { ProductPhoto } from './ProductPhoto'
import { WishlistButton } from './WishlistButton'

const PRICE_STATUS_LABEL: Record<string, { label: string; cls: string }> = {
  verified_price: { label: 'Verified price', cls: 'is-verified' },
  seller_reported: { label: 'Seller price', cls: '' },
  external_price: { label: 'Brand-site price', cls: 'is-external' },
  unavailable: { label: 'Price unavailable', cls: 'is-out' },
}

function variantLine(sizes?: string[], colors?: string[]): string | null {
  const parts: string[] = []
  if (sizes?.length) parts.push(sizes.length > 4 ? `${sizes.slice(0, 4).join(' · ')} +${sizes.length - 4}` : sizes.join(' · '))
  if (colors?.length) parts.push(colors.length > 1 ? `${colors.length} colours` : colors[0])
  return parts.length ? parts.join('  |  ') : null
}

function deliveryLine(p: ProductSummary): string | null {
  if (p.estimated_total_paisa != null) {
    return p.estimated_delivery_paisa ? `${formatPKR(p.estimated_total_paisa)} delivered` : `${formatPKR(p.estimated_total_paisa)} incl. free delivery`
  }
  if (p.delivery_status === 'pickup_only') return 'Store pickup only'
  if (p.pickup_available) return 'Delivery or store pickup'
  return null
}

export function ProductCard({ product }: { product: ProductSummary }) {
  const verified = product.seller_verification_status === 'verified'
  const isBrand = product.purchase_mode === 'external_brand_site' || product.listing_type === 'official_brand'
  const priceMeta = product.price_status ? PRICE_STATUS_LABEL[product.price_status] : undefined
  const stockLabel =
    product.availability_status === 'recently_confirmed'
      ? 'Recently confirmed'
      : product.availability_status === 'confirmed_unavailable'
        ? 'Unavailable'
        : product.availability_status === 'outdated'
          ? 'Outdated'
          : product.in_stock
            ? 'In stock'
            : 'Out of stock'
  const variants = variantLine(product.available_sizes, product.available_colors)
  const delivery = isBrand ? null : deliveryLine(product)
  return (
    <article className="product-card">
      <div className="product-card__media">
        <ProductPhoto
          url={product.primary_image_url}
          width={400}
          height={400}
          fallback={<CategoryArt slug={CATEGORY_SLUG_BY_NAME[product.category_name]} size={52} />}
        />
      </div>
      {(verified || product.is_sample || isBrand) && (
        <div className="product-card__badges">
          {product.is_sample && <span className="badge badge--amber" title="Development sample data, not a real offer">Demo</span>}
          {isBrand ? (
            <span className="badge badge--glaze">Official Brand</span>
          ) : (
            verified && <span className="badge badge--green">Verified seller</span>
          )}
        </div>
      )}
      <div className="product-card__body">
        <span className="product-card__category">
          {product.category_name}
          {!isBrand && product.brand_name ? ` · ${product.brand_name}` : ''}
        </span>
        <h3 className="product-card__title">
          {isBrand && product.external_url ? (
            <a href={product.external_url} target="_blank" rel="noopener noreferrer">{product.title}</a>
          ) : (
            <Link to={`/products/${product.slug}`}>{product.title}</Link>
          )}
        </h3>
        <div className="product-card__buyline">
          <p className="product-card__price">
            {product.base_price_paisa !== null ? formatPKR(product.base_price_paisa) : 'See brand site'}
            {priceMeta && <small className={`product-card__price-status ${priceMeta.cls}`}>{priceMeta.label}</small>}
          </p>
          {product.in_stock !== undefined && (
            <span className={`product-card__stock${product.in_stock ? '' : ' is-out'}`}>{stockLabel}</span>
          )}
        </div>
        {variants && <p className="product-card__variants">{variants}</p>}
        <p className="product-card__seller">
          <span className="product-card__seller-name">
            {isBrand ? 'Official store: ' : 'Sold by '}
            {product.seller_slug ? <Link to={`/stores/${product.seller_slug}`}>{product.seller_name}</Link> : product.seller_name}
          </span>
          <span className="product-card__place">
            {[product.seller_area, product.seller_city].filter(Boolean).join(', ')}
            {delivery ? ` · ${delivery}` : ''}
          </span>
        </p>
        <div className="product-card__foot">
          {isBrand && product.external_url ? (
            <a className="btn btn--ghost btn--small" href={product.external_url} target="_blank" rel="noopener noreferrer">
              Visit brand site ↗
            </a>
          ) : (
            <>
              <AddToCartButton productId={product.id} slug={product.slug} soldOut={product.in_stock === false} />
              <WishlistButton productId={product.id} productTitle={product.title} compact />
              <CompareButton productId={product.id} productTitle={product.title} productSlug={product.slug} compact />
            </>
          )}
        </div>
      </div>
    </article>
  )
}

export function ProductCardSkeleton() {
  return (
    <div className="product-card product-card--skeleton" aria-hidden="true">
      <div className="skeleton" style={{ aspectRatio: '4 / 3', borderRadius: 0 }} />
      <div className="product-card__body">
        <div className="skeleton" style={{ height: 14, width: '40%' }} />
        <div className="skeleton" style={{ height: 18, width: '85%', marginTop: 10 }} />
        <div className="skeleton" style={{ height: 22, width: '35%', marginTop: 10 }} />
      </div>
    </div>
  )
}
