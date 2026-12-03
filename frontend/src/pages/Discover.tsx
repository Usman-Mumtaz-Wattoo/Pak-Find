import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Category, ImageSearchResponse, RecentSearch, SearchPage, UrlSearchResponse } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { useCompareOptional } from '../compare/CompareContext'
import { PriceComparison } from '../components/PriceComparison'
import { ProductCard, ProductCardSkeleton } from '../components/ProductCard'
import { EmptyState, ErrorState, Notice } from '../components/States'
import { formatPKR, rupeesToPaisa } from '../lib/format'
import { useApi } from '../lib/useApi'
import '../styles/discover.css'

const SORTS = [
  { value: 'relevance', label: 'Best match' },
  { value: 'newest', label: 'Newest' },
  { value: 'price_asc', label: 'Price: low to high' },
  { value: 'price_desc', label: 'Price: high to low' },
]
const PAGE_SIZE = 12
const MAX_IMAGE_BYTES = 5 * 1024 * 1024
const IMAGE_MIME_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])

type DiscoveryMode = 'text' | 'url' | 'image'

export default function Discover() {
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const navState = (location.state as { imageFile?: File; fallbackQuery?: string; city?: string } | null) ?? null
  const { user } = useAuth()
  const compare = useCompareOptional()
  const query = params.get('query') ?? ''
  const category = params.get('category') ?? ''
  const city = params.get('city') ?? ''
  const seller = params.get('seller') ?? ''
  const listingType = params.get('listing_type') ?? 'all'
  const size = params.get('size') ?? ''
  const color = params.get('color') ?? ''
  const gender = params.get('gender') ?? ''
  const material = params.get('material') ?? ''
  const minRating = params.get('min_rating') ?? ''
  const availabilityStatus = params.get('availability_status') ?? ''
  const bargainingOnly = params.get('bargaining') === '1'
  const modeParam = params.get('mode')
  const mode: DiscoveryMode = modeParam === 'url' || modeParam === 'image' ? modeParam : 'text'

  // A text search opens as a price comparison across shops (cheapest first); browsing opens as a grid.
  const view = params.get('view') === 'grid' || params.get('view') === 'compare' ? params.get('view')! : query ? 'compare' : 'grid'
  const sort = params.get('sort') ?? (view === 'compare' ? 'price_asc' : query ? 'relevance' : 'newest')
  const inStock = params.get('in_stock') === '1'
  const minPrice = params.get('min') ?? ''
  const maxPrice = params.get('max') ?? ''
  const page = Math.max(1, Number(params.get('page') ?? '1') || 1)

  const [filtersOpen, setFiltersOpen] = useState(false)
  const [draftQuery, setDraftQuery] = useState(query)
  const [draftMin, setDraftMin] = useState(minPrice)
  const [draftMax, setDraftMax] = useState(maxPrice)
  const [priceError, setPriceError] = useState<string | null>(null)

  // URL search state
  const [urlInput, setUrlInput] = useState(params.get('url') ?? '')
  const [urlCity, setUrlCity] = useState(city)
  const [urlBusy, setUrlBusy] = useState(false)
  const [urlError, setUrlError] = useState<string | null>(null)
  const [urlResult, setUrlResult] = useState<UrlSearchResponse | null>(null)

  // Image search state
  const [imageFile, setImageFile] = useState<File | null>(navState?.imageFile ?? null)
  const [imageFallback, setImageFallback] = useState(navState?.fallbackQuery ?? '')
  const [imageCity, setImageCity] = useState(navState?.city ?? city)
  const [imageBusy, setImageBusy] = useState(false)
  const [imageError, setImageError] = useState<string | null>(null)
  const [imageResult, setImageResult] = useState<ImageSearchResponse | null>(null)

  useEffect(() => setDraftQuery(query), [query])
  useEffect(() => {
    document.title = query ? `“${query}” · PakFind` : 'Discover products · PakFind'
  }, [query])

  const categories = useApi((signal) => api<Category[]>('/categories', { signal }), [])
  const cities = useApi((signal) => api<string[]>('/search/cities', { signal }), [])
  const recentSearches = useApi(
    (signal) => (user ? api<RecentSearch[]>('/search/recent', { signal, query: { limit: 8 } }) : Promise.resolve([])),
    [user?.id, query],
  )
  const removeRecentSearch = async (id: string) => {
    await api(`/search/recent/${id}`, { method: 'DELETE' }).catch(() => undefined)
    recentSearches.reload()
  }
  const clearAllRecentSearches = async () => {
    await api('/search/recent', { method: 'DELETE' }).catch(() => undefined)
    recentSearches.reload()
  }
  const results = useApi(
    (signal) =>
      api<SearchPage>('/search/products', {
        signal,
        query: {
          query: query || undefined,
          category_slug: category || undefined,
          city: city || undefined,
          seller_slug: seller || undefined,
          listing_type: listingType !== 'all' ? listingType : undefined,
          size: size || undefined,
          color: color || undefined,
          gender: gender || undefined,
          material: material || undefined,
          min_rating: minRating ? Number(minRating) : undefined,
          availability_status: availabilityStatus || undefined,
          bargaining_only: bargainingOnly || undefined,
          in_stock_only: inStock || undefined,
          min_price_paisa: minPrice ? rupeesToPaisa(minPrice) : undefined,
          max_price_paisa: maxPrice ? rupeesToPaisa(maxPrice) : undefined,
          sort_by: sort === 'relevance' && !query ? 'newest' : sort,
          page,
          page_size: PAGE_SIZE,
        },
      }),
    [query, category, city, seller, listingType, size, color, gender, material, minRating, availabilityStatus, bargainingOnly, inStock, minPrice, maxPrice, sort, page],
  )

  const update = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v)
      else next.delete(k)
    }
    if (!('page' in changes)) next.delete('page')
    setParams(next)
  }

  const submitSearch = (e: FormEvent) => {
    e.preventDefault()
    update({ query: draftQuery.trim() || null, mode: null })
  }

  const applyPrice = (e: FormEvent) => {
    e.preventDefault()
    const min = draftMin ? rupeesToPaisa(draftMin) : null
    const max = draftMax ? rupeesToPaisa(draftMax) : null
    if ((draftMin && min === null) || (draftMax && max === null)) {
      setPriceError('Enter prices in rupees, for example 1500.')
      return
    }
    if (min !== null && max !== null && min > max) {
      setPriceError('The minimum price is higher than the maximum.')
      return
    }
    setPriceError(null)
    update({ min: draftMin || null, max: draftMax || null })
  }

  const submitUrlSearch = async (e: FormEvent) => {
    e.preventDefault()
    const raw = urlInput.trim()
    if (!raw) {
      setUrlError('Paste a public https:// or http:// product link first.')
      return
    }
    try {
      const parsed = new URL(raw)
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
        setUrlError('Only public http:// or https:// URLs are supported.')
        return
      }
    } catch {
      setUrlError('Enter a valid URL starting with https:// or http://.')
      return
    }
    setUrlBusy(true)
    setUrlError(null)
    try {
      const res = await api<UrlSearchResponse>('/search/url', {
        method: 'POST',
        body: {
          url: raw,
          city: urlCity.trim() || undefined,
          page_size: 12,
        },
      })
      setUrlResult(res)
    } catch (err) {
      setUrlError(errorMessage(err))
    } finally {
      setUrlBusy(false)
    }
  }

  const onImagePicked = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0] ?? null
    setImageError(null)
    if (!f) {
      setImageFile(null)
      return
    }
    if (!IMAGE_MIME_TYPES.has(f.type.toLowerCase())) {
      setImageFile(null)
      setImageError('Only JPEG, PNG, or WEBP images are accepted.')
      return
    }
    if (f.size > MAX_IMAGE_BYTES) {
      setImageFile(null)
      setImageError('Image exceeds the 5 MB limit.')
      return
    }
    setImageFile(f)
  }

  const submitImageSearch = async (e: FormEvent) => {
    e.preventDefault()
    if (!imageFile) {
      setImageError('Choose a JPEG, PNG, or WEBP product photo first.')
      return
    }
    setImageBusy(true)
    setImageError(null)
    try {
      const form = new FormData()
      form.append('file', imageFile)
      if (imageFallback.trim()) form.append('fallback_query', imageFallback.trim())
      if (imageCity.trim()) form.append('city', imageCity.trim())
      const res = await api<ImageSearchResponse>('/search/image', {
        method: 'POST',
        form,
      })
      setImageResult(res)
    } catch (err) {
      setImageError(errorMessage(err))
    } finally {
      setImageBusy(false)
    }
  }

  const activeCategory = categories.data?.find((c) => c.slug === category)
  const data = results.data
  const hasActiveFilters = Boolean(
    category || city || seller || listingType !== 'all' || size || color || gender || material || minRating || availabilityStatus || bargainingOnly || inStock || minPrice || maxPrice || query,
  )

  return (
    <div className="page discover">
      <div className="discover__head">
        <div>
          <h1>{activeCategory ? activeCategory.name : query ? `Results for “${query}”` : seller && results.data?.items[0] ? results.data.items[0].seller_name : 'Discover products'}</h1>
          <div className="discover__modes" role="tablist" aria-label="Discovery mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'text'}
              className={`discover__mode-btn${mode === 'text' ? ' is-active' : ''}`}
              onClick={() => update({ mode: null })}
            >
              Smart search
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'url'}
              className={`discover__mode-btn${mode === 'url' ? ' is-active' : ''}`}
              onClick={() => update({ mode: 'url' })}
            >
              Search by URL
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'image'}
              className={`discover__mode-btn${mode === 'image' ? ' is-active' : ''}`}
              onClick={() => update({ mode: 'image' })}
            >
              Search by image
            </button>
          </div>
        </div>
        {mode === 'text' && (
          <form className="discover__search glass" role="search" onSubmit={submitSearch}>
            <label htmlFor="discover-query" className="visually-hidden">
              Search products
            </label>
            <input
              id="discover-query"
              className="input"
              type="search"
              value={draftQuery}
              placeholder="Try 'Black kurta under 5000' or '5 hazar tak shoes'"
              maxLength={200}
              onChange={(e) => setDraftQuery(e.target.value)}
            />
            <button className="btn" type="submit">
              Search
            </button>
          </form>
        )}
      </div>

      {user && mode === 'text' && recentSearches.data && recentSearches.data.length > 0 && (
        <div className="filter-chips" role="region" aria-label="Recent searches" style={{ marginBottom: 12 }}>
          <span className="filter-chips__label">Recent searches</span>
          {recentSearches.data.map((rs) => (
            <span key={rs.id} className="filter-chip" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <button
                type="button"
                className="link-button small"
                onClick={() => update({ query: rs.query_text, city: rs.city ?? null, category: rs.category_slug ?? null })}
              >
                {rs.query_text}
              </button>
              <button
                type="button"
                className="link-button small"
                aria-label={`Remove recent search ${rs.query_text}`}
                onClick={() => void removeRecentSearch(rs.id)}
              >
                ×
              </button>
            </span>
          ))}
          <button type="button" className="link-button small" onClick={() => void clearAllRecentSearches()}>
            Clear history
          </button>
        </div>
      )}

      {compare && compare.items.length > 0 && (
        <div className="compare-bar glass" role="region" aria-label="Selected products for comparison">
          <div className="compare-bar__info">
            <strong>{compare.items.length} of {compare.maxItems} selected for comparison:</strong>{' '}
            <span className="small muted">{compare.items.map((i) => i.title).join(' · ')}</span>
          </div>
          <div className="row-actions">
            {compare.items.length >= 2 ? (
              <Link
                className="btn btn--small"
                to={`/compare?${compare.items.map((i) => `ids=${encodeURIComponent(i.id)}`).join('&')}`}
              >
                Compare {compare.items.length} products →
              </Link>
            ) : (
              <span className="small muted">Select at least 1 more product to compare</span>
            )}
            <button type="button" className="btn btn--ghost btn--small" onClick={compare.clear}>
              Clear
            </button>
          </div>
        </div>
      )}

      {mode === 'url' && (
        <section className="discover__panel glass" aria-labelledby="url-search-title">
          <h2 id="url-search-title">Find matching PakFind listings from a product URL</h2>
          <p className="small muted">
            Paste a public product link from a brand or store. PakFind extracts the title safely and searches verified local shops and official brands. External prices are never marked as verified.
          </p>
          <form className="discover__tool-form" onSubmit={submitUrlSearch} noValidate>
            <div className="field" style={{ flex: 2, minWidth: 240 }}>
              <label htmlFor="url-search-input">Product page URL</label>
              <input
                id="url-search-input"
                type="url"
                className="input"
                placeholder="https://example.pk/products/black-kurta"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
              />
            </div>
            <div className="field" style={{ minWidth: 160 }}>
              <label htmlFor="url-search-city">Preferred city (optional)</label>
              <select id="url-search-city" className="input" value={urlCity} onChange={(e) => setUrlCity(e.target.value)}>
                <option value="">All cities</option>
                {(cities.data ?? []).map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <button type="submit" className="btn" disabled={urlBusy}>
              {urlBusy ? 'Searching…' : 'Find on PakFind'}
            </button>
          </form>
          {urlError && <Notice tone="error">{urlError}</Notice>}
          {urlResult && (
            <div className="discover__tool-results">
              <div className="notice">
                <strong>Extracted from {urlResult.metadata.domain}:</strong>{' '}
                {urlResult.metadata.title ?? urlResult.search_query_used}
                {urlResult.metadata.brand ? ` · Brand: ${urlResult.metadata.brand}` : ''}
                {urlResult.metadata.extracted_price_text ? ` · Page price: ${urlResult.metadata.extracted_currency ?? ''} ${urlResult.metadata.extracted_price_text}` : ''}
                <p className="small" style={{ marginTop: 6, marginBottom: 0 }}>
                  {urlResult.disclaimer} (Matched query: “{urlResult.search_query_used}”)
                </p>
              </div>
              {urlResult.items.length > 0 ? (
                <div className="product-grid" style={{ marginTop: 16 }}>
                  {urlResult.items.map((p) => (
                    <ProductCard key={p.id} product={p} />
                  ))}
                </div>
              ) : (
                <EmptyState title="No matching PakFind listings found">
                  Try searching with shorter keywords in Smart search.
                </EmptyState>
              )}
            </div>
          )}
        </section>
      )}

      {mode === 'image' && (
        <section className="discover__panel glass" aria-labelledby="img-search-title">
          <h2 id="img-search-title">Search by product photo</h2>
          <p className="small muted">
            Upload a JPEG, PNG, or WEBP photo (up to 5 MB). True visual similarity search is currently blocked pending a vision embedding pipeline; add an optional text description hint to run a verified keyword fallback search.
          </p>
          <form className="discover__tool-form" onSubmit={submitImageSearch} noValidate>
            <div className="field">
              <label htmlFor="img-search-file">Product image (JPEG, PNG, WEBP)</label>
              <input
                id="img-search-file"
                type="file"
                className="input input--file"
                accept="image/jpeg,image/png,image/webp"
                onChange={onImagePicked}
              />
            </div>
            <div className="field" style={{ flex: 1, minWidth: 200 }}>
              <label htmlFor="img-search-hint">Keyword fallback hint (optional)</label>
              <input
                id="img-search-hint"
                type="text"
                className="input"
                maxLength={200}
                placeholder="e.g. Black cotton kurta"
                value={imageFallback}
                onChange={(e) => setImageFallback(e.target.value)}
              />
            </div>
            <div className="field" style={{ minWidth: 160 }}>
              <label htmlFor="img-search-city">City (optional)</label>
              <select id="img-search-city" className="input" value={imageCity} onChange={(e) => setImageCity(e.target.value)}>
                <option value="">All cities</option>
                {(cities.data ?? []).map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <button type="submit" className="btn" disabled={imageBusy}>
              {imageBusy ? 'Checking image…' : 'Search with image'}
            </button>
          </form>
          {imageError && <Notice tone="error">{imageError}</Notice>}
          {imageResult && (
            <div className="discover__tool-results">
              <div className={`notice${imageResult.capability_status === 'BLOCKED' ? ' notice--warning' : ''}`}>
                <strong>
                  {imageResult.capability_status === 'BLOCKED'
                    ? 'Visual similarity unavailable (BLOCKED): '
                    : imageResult.capability_status === 'visual_similarity_local'
                      ? 'Visual similarity (local feature vectors): '
                      : 'Image search: '}
                </strong>
                {imageResult.message}
                <p className="small muted" style={{ marginTop: 6, marginBottom: 0 }}>
                  Validated {imageResult.content_type} ({Math.round(imageResult.size_bytes / 1024)} KB
                  {imageResult.width && imageResult.height ? `, ${imageResult.width}×${imageResult.height}px` : ''})
                  {imageResult.required_infrastructure.length > 0 && ` · Requires: ${imageResult.required_infrastructure.join(' + ')}`}
                </p>
              </div>
              {imageResult.items.length > 0 && (
                <div className="product-grid" style={{ marginTop: 16 }}>
                  {imageResult.items.map((p) => (
                    <ProductCard key={p.id} product={p} />
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {mode === 'text' && (
        <div className="discover__layout">
          <button
            type="button"
            className="filters-toggle btn btn--ghost"
            aria-expanded={filtersOpen}
            aria-controls="discover-filters"
            onClick={() => setFiltersOpen((v) => !v)}
          >
            {filtersOpen ? 'Hide filters' : 'Show filters'}
          </button>
          <aside id="discover-filters" className={`filters glass${filtersOpen ? ' is-open' : ''}`} aria-label="Filters">
            <div className="filters__group">
              <label htmlFor="f-category">Category</label>
              <select id="f-category" className="input" value={category} onChange={(e) => update({ category: e.target.value || null })}>
                <option value="">All categories</option>
                {(categories.data ?? [])
                  .filter((c) => !c.parent_id)
                  .map((c) => (
                    <option key={c.id} value={c.slug}>
                      {c.name}
                    </option>
                  ))}
              </select>
            </div>
            <div className="filters__group">
              <label htmlFor="f-city">City</label>
              <select id="f-city" className="input" value={city} onChange={(e) => update({ city: e.target.value || null })}>
                <option value="">All cities</option>
                {(cities.data ?? []).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <form className="filters__group" onSubmit={applyPrice} noValidate>
              <span className="filters__label" id="price-label">
                Price (Rs)
              </span>
              <div className="filters__price" role="group" aria-labelledby="price-label">
                <input className="input" inputMode="decimal" placeholder="Min" aria-label="Minimum price in rupees" value={draftMin} onChange={(e) => setDraftMin(e.target.value)} />
                <input className="input" inputMode="decimal" placeholder="Max" aria-label="Maximum price in rupees" value={draftMax} onChange={(e) => setDraftMax(e.target.value)} />
              </div>
              {priceError && <span className="error small">{priceError}</span>}
              <button type="submit" className="btn btn--ghost btn--small">
                Apply price
              </button>
            </form>
            <div className="filters__group">
              <label htmlFor="f-source">Source</label>
              <select id="f-source" className="input" value={listingType} onChange={(e) => update({ listing_type: e.target.value === 'all' ? null : e.target.value })}>
                <option value="all">Local shops &amp; brands</option>
                <option value="local_shop">Local shops only</option>
                <option value="official_brand">Official brands only</option>
              </select>
            </div>
            <div className="filters__group">
              <label htmlFor="f-gender">For / Gender</label>
              <select id="f-gender" className="input" value={gender} onChange={(e) => update({ gender: e.target.value || null })}>
                <option value="">Any</option>
                <option value="women">Women</option>
                <option value="men">Men</option>
                <option value="unisex">Unisex</option>
                <option value="kids">Kids</option>
              </select>
            </div>
            <div className="filters__group">
              <label htmlFor="f-material">Material / Fabric</label>
              <input id="f-material" className="input" placeholder="e.g. Cotton, Lawn, Leather" value={material} onChange={(e) => update({ material: e.target.value.trim() || null })} />
            </div>
            <div className="filters__group">
              <label htmlFor="f-size">Size</label>
              <input id="f-size" className="input" placeholder="e.g. M, L, 39" value={size} onChange={(e) => update({ size: e.target.value.trim() || null })} />
            </div>
            <div className="filters__group">
              <label htmlFor="f-color">Color</label>
              <input id="f-color" className="input" placeholder="e.g. Black, Maroon" value={color} onChange={(e) => update({ color: e.target.value.trim() || null })} />
            </div>
            <div className="filters__group">
              <label htmlFor="f-rating">Minimum rating</label>
              <select id="f-rating" className="input" value={minRating} onChange={(e) => update({ min_rating: e.target.value || null })}>
                <option value="">Any rating</option>
                <option value="4">4★ and above</option>
                <option value="3">3★ and above</option>
                <option value="2">2★ and above</option>
              </select>
            </div>
            <div className="filters__group">
              <label htmlFor="f-avail">Availability status</label>
              <select id="f-avail" className="input" value={availabilityStatus} onChange={(e) => update({ availability_status: e.target.value || null })}>
                <option value="">Any confirmation status</option>
                <option value="recently_confirmed">Recently confirmed</option>
                <option value="unconfirmed">In stock (unconfirmed)</option>
                <option value="outdated">Outdated listing</option>
                <option value="confirmed_unavailable">Confirmed unavailable</option>
              </select>
            </div>
            <label className="check">
              <input type="checkbox" checked={inStock} onChange={(e) => update({ in_stock: e.target.checked ? '1' : null })} />
              <span>In stock only</span>
            </label>
            <label className="check">
              <input type="checkbox" checked={bargainingOnly} onChange={(e) => update({ bargaining: e.target.checked ? '1' : null })} />
              <span>Accepts bargaining offers</span>
            </label>
            {hasActiveFilters && (
              <button type="button" className="link-button" onClick={() => setParams(new URLSearchParams())}>
                Clear all filters
              </button>
            )}
          </aside>

          <section aria-labelledby="results-title" className="discover__results">
            <div className="discover__bar">
              <h2 id="results-title" className="discover__count" aria-live="polite">
                {results.loading ? 'Searching…' : data ? `${data.total} product${data.total === 1 ? '' : 's'}` : ''}
              </h2>
              <div className="view-switch" role="group" aria-label="Show results as">
                <button type="button" className={view === 'compare' ? 'is-active' : ''} aria-pressed={view === 'compare'} onClick={() => update({ view: 'compare', sort: null })}>
                  Compare prices
                </button>
                <button type="button" className={view === 'grid' ? 'is-active' : ''} aria-pressed={view === 'grid'} onClick={() => update({ view: 'grid', sort: null })}>
                  Grid
                </button>
              </div>
              <label className="discover__sort">
                <span>Sort by</span>
                <select className="input" value={sort} onChange={(e) => update({ sort: e.target.value })}>
                  {SORTS.filter((s) => s.value !== 'relevance' || query).map((s) => (
                    <option key={s.value} value={s.value}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {data?.applied_filters && (() => {
              const af = data.applied_filters
              const chips: string[] = []
              if (af.product_type) chips.push(`Type: ${af.product_type}`)
              if (af.category_hint) chips.push(`Category: ${af.category_hint}`)
              if (af.brand_hint) chips.push(`Brand: ${af.brand_hint}`)
              if (af.gender) chips.push(`For: ${af.gender}`)
              if (af.material) chips.push(`Material: ${af.material}`)
              if (af.color) chips.push(`Color: ${af.color}`)
              if (af.size) chips.push(`Size: ${af.size}`)
              if (af.max_price_paisa != null) chips.push(`Max ${formatPKR(af.max_price_paisa)}`)
              if (af.min_price_paisa != null) chips.push(`Min ${formatPKR(af.min_price_paisa)}`)
              if (af.city) chips.push(`City: ${af.city}`)
              if (af.occasion) chips.push(`Occasion: ${af.occasion}`)
              if (af.style) chips.push(`Style: ${af.style}`)
              if (af.recipient) chips.push(`For: ${af.recipient}`)
              if (af.use_case) chips.push(`Use: ${af.use_case}`)
              if (af.availability_intent) chips.push(`Stock: ${af.availability_intent}`)
              if (af.seller_type_hint) chips.push(`Seller: ${af.seller_type_hint}`)
              if (af.budget_preference === 'affordable') chips.push('Budget-friendly')
              return chips.length ? (
                <div className="filter-chips" aria-label="Understood search filters">
                  <span className="filter-chips__label">Understood</span>
                  {chips.map((c) => (
                    <span key={c} className="filter-chip">{c}</span>
                  ))}
                </div>
              ) : null
            })()}

            {results.error ? (
              <ErrorState message={results.error} onRetry={results.reload} />
            ) : results.loading ? (
              <div className="product-grid">
                {Array.from({ length: 6 }, (_, i) => (
                  <ProductCardSkeleton key={i} />
                ))}
              </div>
            ) : data && data.items.length ? (
              <>
                {view === 'compare' ? (
                  <PriceComparison items={data.items} total={data.total} query={query} />
                ) : (
                  <div className="product-grid">
                    {data.items.map((p) => (
                      <ProductCard key={p.id} product={p} />
                    ))}
                  </div>
                )}
                {data.total_pages > 1 && (
                  <nav className="pager" aria-label="Pages">
                    <button type="button" className="btn btn--ghost btn--small" disabled={page <= 1} onClick={() => update({ page: String(page - 1) })}>
                      Previous
                    </button>
                    <span>
                      Page {data.page} of {data.total_pages}
                    </span>
                    <button
                      type="button"
                      className="btn btn--ghost btn--small"
                      disabled={page >= data.total_pages}
                      onClick={() => update({ page: String(page + 1) })}
                    >
                      Next
                    </button>
                  </nav>
                )}
              </>
            ) : (
              <EmptyState
                title="No products match"
                action={
                  <button type="button" className="btn btn--ghost btn--small" onClick={() => setParams(new URLSearchParams())}>
                    Clear filters
                  </button>
                }
              >
                Try fewer words, another city or a wider price range.
              </EmptyState>
            )}
          </section>
        </div>
      )}

      <p className="small muted discover__note">
        Product listings come from verified local sellers. Official brand products are listed on the brand’s own website. <Link to="/help">How search works</Link>
      </p>
    </div>
  )
}
