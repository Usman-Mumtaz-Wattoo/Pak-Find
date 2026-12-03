import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Banknote, ChevronLeft, ChevronRight, KeyRound, ShieldCheck } from 'lucide-react'
import { api } from '../api/client'
import type { Category, Product, SearchPage, SellerPublic } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { ActionDialog, Toast } from '../admin/common'
import { ProductPhoto } from '../components/ProductPhoto'
import { CategoryArt } from '../components/CategoryArt'
import { ProductActions } from '../components/ProductActions'
import { ProductCard } from '../components/ProductCard'
import { BuyBox } from '../components/BuyBox'
import { CompareButton } from '../components/CompareButton'
import { WishlistButton } from '../components/WishlistButton'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatDate, formatPKR } from '../lib/format'
import { useApi } from '../lib/useApi'
import { recordGuestView } from '../lib/recentlyViewed'
import '../styles/discover.css'

interface Review {
  id: string
  rating: number
  body?: string | null
  created_at: string
  verified_purchase: boolean
  seller_reply?: string | null
}

export default function ProductDetail() {
  const { slug = '' } = useParams()
  const { user } = useAuth()
  const product = useApi((signal) => api<Product>(`/products/public/${encodeURIComponent(slug)}`, { signal }), [slug])
  const p = product.data
  const seller = useApi(
    (signal) => (p?.seller ? api<SellerPublic>(`/sellers/${p.seller.slug}`, { signal }) : Promise.resolve(null)),
    [p?.seller?.slug],
  )
  const reviews = useApi((signal) => (p ? api<Review[]>(`/reviews/product/${p.id}`, { signal, query: { limit: 10 } }) : Promise.resolve([])), [p?.id])
  const [imageIndex, setImageIndex] = useState(0)
  const [reportingReview, setReportingReview] = useState<Review | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const categories = useApi((signal) => api<Category[]>('/categories', { signal }), [])
  const relatedSlug = categories.data?.find((c) => c.id === p?.category_id)?.slug
  const related = useApi(
    (signal) =>
      relatedSlug ? api<SearchPage>('/search/products', { signal, query: { category_slug: relatedSlug, page_size: 5, listing_type: 'local_shop' } }) : Promise.resolve(null),
    [relatedSlug],
  )

  useEffect(() => {
    if (p) document.title = `${p.title} · PakFind`
  }, [p])

  useEffect(() => {
    if (!p?.id) return
    if (user) {
      void api(`/products/${p.id}/view`, { method: 'POST' }).catch(() => undefined)
      return
    }
    // Guests: keep a private, browser-only history so "Recently viewed" works without an account.
    const primary = [...p.images].sort((a, b) => Number(b.is_primary) - Number(a.is_primary) || a.display_order - b.display_order)[0]
    recordGuestView({
      product_id: p.id,
      product_slug: p.slug,
      product_title: p.title,
      base_price_paisa: p.base_price_paisa,
      primary_image_url: primary?.image_url ?? null,
      in_stock: p.variants.some((v) => v.is_active && v.stock_quantity > 0),
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, p?.id])

  if (product.loading) return <div className="page"><Loading label="Loading product" /></div>
  if (product.error) {
    const notFound = product.error.includes('not found')
    return (
      <div className="page detail">
        {notFound ? (
          <EmptyState title="This product is not available" action={<Link className="btn btn--small" to="/products">Browse products</Link>}>
            It may have been removed by the seller or taken down by PakFind.
          </EmptyState>
        ) : (
          <ErrorState message={product.error} onRetry={product.reload} />
        )}
      </div>
    )
  }
  if (!p) return null

  const active = p.variants.filter((v) => v.is_active)
  const prices = active.length ? active.map((v) => v.price_paisa) : [p.base_price_paisa]
  const min = Math.min(...prices)
  const max = Math.max(...prices)
  const stock = active.reduce((sum, v) => sum + v.stock_quantity, 0)
  const images = [...p.images].sort((a, b) => Number(b.is_primary) - Number(a.is_primary) || a.display_order - b.display_order)
  const sample = p.description.startsWith('Sample listing')
  const category = categories.data?.find((c) => c.id === p.category_id)
  const categorySlug = category?.slug
  const categoryName = category?.name ?? 'Product'
  const relatedItems = (related.data?.items ?? []).filter((item) => item.id !== p.id && item.listing_type !== 'official_brand').slice(0, 4)

  return (
    <div className="page detail">
      <nav className="crumbs" aria-label="Breadcrumb">
        <Link to="/">Home</Link> <span aria-hidden="true">/</span> <Link to="/products">Products</Link> <span aria-hidden="true">/</span>{' '}
        <span aria-current="page">{p.title}</span>
      </nav>
      {sample && <div className="notice notice--warning">This is development sample data, not a real offer.</div>}
      <div className="detail__grid">
        <div className="detail__media">
          {images.length ? (
            <>
              <div className="detail__stage">
                <ProductPhoto
                  url={images[imageIndex]?.image_url}
                  alt={images[imageIndex]?.alt_text ?? p.title}
                  lazy={false}
                  fallback={
                    <div className="detail__placeholder">
                      <CategoryArt slug={categorySlug} size={120} />
                      <span className="detail__placeholder-note glass">Photo could not load</span>
                    </div>
                  }
                />
                {images.length > 1 && (
                  <>
                    <button type="button" className="detail__nav detail__nav--prev" aria-label="Previous photo" onClick={() => setImageIndex((i) => (i - 1 + images.length) % images.length)}>
                      <ChevronLeft size={18} aria-hidden="true" />
                    </button>
                    <button type="button" className="detail__nav detail__nav--next" aria-label="Next photo" onClick={() => setImageIndex((i) => (i + 1) % images.length)}>
                      <ChevronRight size={18} aria-hidden="true" />
                    </button>
                    <span className="detail__counter">
                      {imageIndex + 1} / {images.length}
                    </span>
                  </>
                )}
              </div>
              {images.length > 1 && (
                <div className="detail__thumbs">
                  {images.map((img, i) => (
                    <button key={img.id} type="button" aria-label={`Show image ${i + 1}`} aria-pressed={i === imageIndex} onClick={() => setImageIndex(i)}>
                      <ProductPhoto url={img.image_url} fallback={<CategoryArt slug={categorySlug} size={22} />} />
                    </button>
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="detail__placeholder">
              <CategoryArt slug={categorySlug} size={120} />
              <span className="detail__placeholder-note glass">No photos yet</span>
            </div>
          )}
        </div>

        <div className="detail__info">
          <p className="detail__eyebrow">
            {categoryName}
            {p.brand_tag ? ` · ${p.brand_tag.brand_name}` : ''}
          </p>
          <h1>{p.title}</h1>
          <div className="detail__pricebar">
            <p className="detail__price">{min === max ? formatPKR(min) : `${formatPKR(min)} – ${formatPKR(max)}`}</p>
            <p className="detail__meta">
              {stock > 0 ? <span className="badge badge--green">In stock</span> : <span className="badge badge--red">Out of stock</span>}
              {p.rating_count ? (
                <span className="badge badge--amber">
                  {p.rating_average?.toFixed(1)} / 5 from {p.rating_count} review{p.rating_count === 1 ? '' : 's'}
                </span>
              ) : (
                <span className="badge badge--grey">No reviews yet</span>
              )}
              {p.bargaining_enabled && <span className="badge badge--glaze">Seller accepts offers</span>}
            </p>
          </div>
          <div className="row-actions detail__save">
            <WishlistButton productId={p.id} productTitle={p.title} />
            <CompareButton productId={p.id} productTitle={p.title} productSlug={p.slug} />
          </div>

          <BuyBox product={p} />

          <ul className="detail__trust" aria-label="Buying on PakFind">
            <li>
              <Banknote size={17} aria-hidden="true" />
              <span>
                <strong>Cash on delivery</strong>
                <small>Pay the seller when the parcel arrives</small>
              </span>
            </li>
            <li>
              <ShieldCheck size={17} aria-hidden="true" />
              <span>
                <strong>{p.seller?.verification_status === 'verified' ? 'Verified seller' : 'Seller not yet verified'}</strong>
                <small>{p.seller?.verification_status === 'verified' ? 'Business checked by PakFind' : 'Check the store before ordering'}</small>
              </span>
            </li>
            <li>
              <KeyRound size={17} aria-hidden="true" />
              <span>
                <strong>Delivery code</strong>
                <small>Confirm receipt with your 6-digit code</small>
              </span>
            </li>
          </ul>

          {p.brand_tag && <div className="notice">{p.brand_tag.disclaimer}</div>}

          <section className="detail__section" aria-labelledby="desc-title">
            <h2 id="desc-title">Description</h2>
            <div className="detail__description">
              {p.description.split(/\n+/).map((line, i) => (
                <p key={i}>{line}</p>
              ))}
            </div>
          </section>

          {seller.data && (seller.data.delivery_zones?.length || seller.data.pickup_enabled) ? (
            <section className="detail__section" aria-labelledby="delivery-title">
              <h2 id="delivery-title">Delivery and pickup</h2>
              <ul className="detail__zones">
                {(seller.data.delivery_zones ?? []).slice(0, 6).map((z) => (
                  <li key={z.id}>
                    <span>
                      {z.area_name}, {z.city}
                    </span>
                    <span>
                      {formatPKR(z.delivery_fee_paisa)}
                      {z.estimated_delivery_days ? ` · ${z.estimated_delivery_days} day${z.estimated_delivery_days === 1 ? '' : 's'}` : ''}
                    </span>
                  </li>
                ))}
                {seller.data.pickup_enabled && (
                  <li>
                    <span>Pickup from the shop</span>
                    <span>Free</span>
                  </li>
                )}
              </ul>
              <p className="small muted">Fees as set by the seller. The final delivery charge is confirmed at checkout for your address.</p>
            </section>
          ) : null}

          <ProductActions productId={p.id} productTitle={p.title} isOwnProduct={false} />

          {p.seller && (
            <section className="seller-card" aria-labelledby="seller-title">
              <span className="seller-card__avatar" aria-hidden="true">
                {p.seller.business_name.slice(0, 1)}
              </span>
              <div className="seller-card__body">
                <h2 id="seller-title">Sold by {p.seller.business_name}</h2>
                <p className="seller-card__meta">
                  {seller.data ? `${seller.data.primary_area}, ` : ''}
                  {p.seller.city}
                  {p.seller.verification_status === 'verified' && <span className="badge badge--green">Verified seller</span>}
                </p>
                {seller.data?.description && <p>{seller.data.description}</p>}
                {seller.data?.rating_count ? (
                  <p className="small">
                    Store rating {seller.data.rating_average?.toFixed(1)} / 5 from {seller.data.rating_count} reviews
                  </p>
                ) : null}
                <div className="seller-card__actions">
                  <Link className="btn btn--ghost btn--small" to={`/stores/${p.seller.slug}`}>
                    Visit the store
                  </Link>
                  {seller.data?.whatsapp_url && (
                    <a className="btn btn--ghost btn--small" href={seller.data.whatsapp_url} target="_blank" rel="noopener noreferrer">
                      WhatsApp the seller
                    </a>
                  )}
                </div>
              </div>
            </section>
          )}
        </div>
      </div>

      {relatedItems.length > 0 && (
        <section className="detail__related" aria-labelledby="related-title">
          <div className="detail__related-head">
            <h2 id="related-title">You may also like</h2>
            {categorySlug && (
              <Link to={`/products?category=${encodeURIComponent(categorySlug)}`} className="home-link">
                More in {categoryName}
              </Link>
            )}
          </div>
          <div className="product-grid">
            {relatedItems.map((item) => (
              <ProductCard key={item.id} product={item} />
            ))}
          </div>
        </section>
      )}

      <section className="detail__reviews" aria-labelledby="reviews-title">
        <h2 id="reviews-title">Reviews</h2>
        {reviews.error ? (
          <ErrorState message={reviews.error} onRetry={reviews.reload} />
        ) : reviews.loading ? (
          <Loading label="Loading reviews" />
        ) : reviews.data && reviews.data.length ? (
          <ul className="review-list">
            {reviews.data.map((r) => (
              <li key={r.id}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  <div>
                    <strong>{r.rating} / 5</strong> {r.verified_purchase && <span className="badge badge--green">Delivered order</span>}{' '}
                    <span className="muted small">{formatDate(r.created_at)}</span>
                  </div>
                  {user && (
                    <button type="button" className="link-button small" onClick={() => setReportingReview(r)}>
                      Report review
                    </button>
                  )}
                </div>
                {r.body && <p>{r.body}</p>}
                {r.seller_reply && <p className="review-list__reply">Seller reply: {r.seller_reply}</p>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No reviews yet. Reviews can only be written after a delivered order.</p>
        )}
      </section>
      <ActionDialog
        open={Boolean(reportingReview)}
        title="Report this review"
        description="Tell PakFind moderators why this review violates guidelines."
        fields={[
          {
            name: 'reason',
            label: 'Reason',
            type: 'select',
            options: [
              { value: 'abusive', label: 'Abusive or offensive' },
              { value: 'fake', label: 'Suspected fake review' },
              { value: 'contact_details', label: 'Contains private contact details' },
              { value: 'irrelevant', label: 'Irrelevant to this product' },
              { value: 'other', label: 'Other' },
            ],
          },
          { name: 'details', label: 'Details (optional)', type: 'textarea', required: false },
        ]}
        submitLabel="Send report"
        onClose={() => setReportingReview(null)}
        onSubmit={async (v) => {
          if (!reportingReview) return
          await api(`/reviews/${reportingReview.id}/reports`, {
            method: 'POST',
            body: { reason: v.reason, details: String(v.details || '').trim() || null },
          })
          setToast('Review reported for moderation.')
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </div>
  )
}
