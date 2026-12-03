import { useEffect, useId, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ArrowUpRight, BadgeCheck, ChevronDown, Handshake, PackageCheck, Scale, Search, Sparkles, Store, Truck } from 'lucide-react'
import { api } from '../api/client'
import type { Category, ProductSummary, RecentlyViewedItem, SearchPage } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { CategoryArt, CATEGORY_SLUG_BY_NAME } from '../components/CategoryArt'
import { useCategoryPhotos, type CategoryPhoto } from '../components/CategoryPhotoCard'
import { HeroSearch } from '../components/HeroSearch'
import { ProductPhoto } from '../components/ProductPhoto'
import { ShowcaseCarousel, type ShowcaseSlide } from '../components/ShowcaseCarousel'
import { formatPKR } from '../lib/format'
import { mediaSrc } from '../lib/media'
import { guestRecentlyViewed } from '../lib/recentlyViewed'
import { useApi } from '../lib/useApi'
import '../styles/home.css'

const showcase = (name: string) => ({
  src: `/images/showcase/${name}-960.webp`,
  srcSet: `/images/showcase/${name}-560.webp 560w, /images/showcase/${name}-960.webp 960w, /images/showcase/${name}-1600.webp 1600w`,
})

/** Self-hosted campaign photography (public/images/showcase). */
const EDITORIAL = {
  fashion: {
    ...showcase('fashion'),
    alt: 'Embroidered Pakistani kurtas and dupattas on a brass rail in a sunlit boutique',
    label: 'Fashion',
    title: 'Festive wear from Pakistan’s ateliers',
    match: ['fashion', 'clothing'],
    cta: 'Shop fashion',
  },
  electronics: {
    ...showcase('electronics'),
    alt: 'Smartphone, wireless headphones, smartwatch and laptop on a walnut desk',
    label: 'Electronics',
    title: 'Phones, audio and everyday tech',
    match: ['electronic', 'gadget'],
    cta: 'Shop electronics',
  },
  boutique: {
    ...showcase('boutique'),
    alt: 'Wooden shelves with leather bags, ceramics and folded textiles in a local shop',
    label: 'Home & craft',
    title: 'Independent shops, handmade goods',
    match: ['home', 'living'],
    cta: 'Explore home & living',
  },
  lahore: {
    ...showcase('lahore'),
    alt: 'Badshahi Mosque in Lahore at sunset',
    label: 'Local stores',
    title: 'Sellers from Lahore and across Pakistan',
    match: [] as string[],
    cta: 'Browse all products',
  },
} as const

/** Categories that get a campaign slide from a real listing photo when the catalogue has one. */
const LISTING_SLIDES = [
  { match: ['shoe', 'footwear'], label: 'Footwear', title: 'Footwear for every day and every occasion', cta: 'Shop footwear' },
  { match: ['beauty', 'skincare'], label: 'Beauty', title: 'Skincare and beauty from trusted sellers', cta: 'Shop beauty' },
]

const ADVISOR_PROMPTS = ['Find a wedding outfit under PKR 15,000', 'Suggest everyday sneakers', 'Help me find a thoughtful gift'] as const

const DIFFERENCE = [
  { icon: Store, title: 'Discover local sellers', text: 'Shops from city markets to your neighbourhood, each showing its city, area and verification status.' },
  { icon: Scale, title: 'Compare total delivered prices', text: 'Line up to four listings side by side, with each seller’s delivery fee to your area included.' },
  { icon: Handshake, title: 'Bargain directly through PakFind', text: 'Where a seller allows offers, send yours privately. They accept, counter or decline.' },
  { icon: BadgeCheck, title: 'Shop with greater confidence', text: 'Cash on delivery, a code to confirm your parcel arrived, and reviews only from delivered orders.' },
] as const

const STEPS = [
  {
    icon: Search,
    title: 'Search',
    short: 'Type it, paste a product link or upload a photo.',
    detail: 'Search understands English and Roman Urdu (“5 hazar tak black kurta”), budgets, sizes and colours, and narrows by city.',
  },
  {
    icon: Store,
    title: 'Discover',
    short: 'See every seller who has it, and where they are.',
    detail: 'Local shops show their city, area and verification status. Official brand listings are labelled and open the brand’s own site.',
  },
  {
    icon: Handshake,
    title: 'Compare & Bargain',
    short: 'Compare delivered totals, or make an offer.',
    detail: 'Put up to four listings side by side with delivery included. Where the seller allows it, send a private offer.',
  },
  {
    icon: Truck,
    title: 'Buy & Track',
    short: 'One checkout, every order followed to your door.',
    detail: 'Check out across several sellers at once, pay cash on delivery, follow each order and confirm receipt with your delivery code.',
  },
] as const

function categoryFor(categories: Category[], match: readonly string[]): Category | undefined {
  if (!match.length) return undefined
  return categories.find((c) => !c.parent_id && match.some((m) => c.slug.includes(m) || c.name.toLowerCase().includes(m)))
}

const hrefFor = (c?: Category) => (c ? `/products?category=${encodeURIComponent(c.slug)}` : '/products')

/** Adds `is-in` once the element enters the viewport (used for one-time section entrances). */
function useInView<T extends HTMLElement>(): [RefObject<T | null>, boolean] {
  const ref = useRef<T>(null)
  const [inView, setInView] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el) return undefined
    if (typeof IntersectionObserver === 'undefined') {
      setInView(true)
      return undefined
    }
    const obs = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setInView(true)
          obs.disconnect()
        }
      },
      { threshold: 0.2 },
    )
    obs.observe(el)
    return () => obs.disconnect()
  }, [])
  return [ref, inView]
}

/* ------------------------------------------------------------------ Hero */

function FloatingListing({ product }: { product: ProductSummary }) {
  return (
    <Link to={`/products/${product.slug}`} className="hero-listing">
      <span className="hero-listing__media">
        <ProductPhoto url={product.primary_image_url} alt="" width={72} height={72} fallback={<CategoryArt slug={CATEGORY_SLUG_BY_NAME[product.category_name]} size={26} />} />
      </span>
      <span className="hero-listing__body">
        <span className="hero-listing__tag">{product.is_sample ? 'Demo listing' : 'New on PakFind'}</span>
        <span className="hero-listing__title">{product.title}</span>
        <span className="hero-listing__meta">
          {product.base_price_paisa != null && <strong>{formatPKR(product.base_price_paisa)}</strong>}
          <span>
            {product.seller_name}
            {product.seller_city ? `, ${product.seller_city}` : ''}
          </span>
        </span>
      </span>
      <ArrowUpRight size={16} aria-hidden="true" className="hero-listing__go" />
    </Link>
  )
}

function Hero({ categories, catalog }: { categories: Category[]; catalog: SearchPage | null }) {
  const items = useMemo(() => (catalog?.items ?? []).filter((p) => p.listing_type !== 'official_brand'), [catalog])

  const slides = useMemo<ShowcaseSlide[]>(() => {
    const ed = (key: keyof typeof EDITORIAL): ShowcaseSlide => {
      const e = EDITORIAL[key]
      return { id: key, src: e.src, srcSet: e.srcSet, alt: e.alt, label: e.label, title: e.title, cta: e.cta, href: hrefFor(categoryFor(categories, e.match)) }
    }
    const fromListings: ShowcaseSlide[] = []
    for (const spec of LISTING_SLIDES) {
      const cat = categoryFor(categories, spec.match)
      const photo = cat && items.find((p) => p.category_name === cat.name && p.primary_image_url)
      if (cat && photo?.primary_image_url) {
        fromListings.push({ id: `cat-${cat.id}`, src: mediaSrc(photo.primary_image_url) ?? '', alt: `${cat.name} on PakFind`, label: spec.label, title: spec.title, cta: spec.cta, href: hrefFor(cat) })
      }
    }
    return [ed('fashion'), ...fromListings.slice(0, 1), ed('electronics'), ...fromListings.slice(1), ed('boutique'), ed('lahore')]
  }, [categories, items])

  // A real listing for the floating card: prefer an in-stock seller listing, else a labelled demo one.
  const featured = useMemo(
    () => items.find((p) => p.primary_image_url && p.in_stock !== false && !p.is_sample) ?? items.find((p) => p.primary_image_url && p.in_stock !== false),
    [items],
  )

  return (
    <section className="hx" aria-labelledby="hx-title">
      <div className="page hx__grid">
        <div className="hx__copy">
          <p className="hx__eyebrow hx-in" style={{ ['--d' as string]: '0ms' }}>
            <span className="hx__dot" aria-hidden="true" /> Pakistan’s shopping discovery platform
          </p>
          <h1 id="hx-title" className="hx__title">
            <span className="visually-hidden">Everything You Want. Every Seller Worth Finding.</span>
            <span aria-hidden="true">
              {['Everything', 'You Want.', 'Every Seller'].map((line, i) => (
                <span className="hx__line" key={line}>
                  <span className="hx-rise" style={{ ['--d' as string]: `${60 + i * 90}ms` }}>
                    {line}
                  </span>
                </span>
              ))}
              <span className="hx__line">
                <span className="hx-rise hx__accent" style={{ ['--d' as string]: '330ms' }}>
                  <em>Worth Finding.</em>
                </span>
              </span>
            </span>
          </h1>
          <p className="hx__lede hx-in" style={{ ['--d' as string]: '280ms' }}>
            Discover products from Pakistan’s brands, boutiques, and local stores. Compare offers, find better prices, and shop with confidence.
          </p>
          <div className="hx-in" style={{ ['--d' as string]: '380ms' }}>
            <HeroSearch categories={categories} />
          </div>
          <div className="hx__actions hx-in" style={{ ['--d' as string]: '460ms' }}>
            <Link to="/products" className="btn btn--large hx__primary">
              Explore Products <ArrowRight size={17} aria-hidden="true" />
            </Link>
            <a href="#how-it-works" className="hx__secondary">
              How It Works <ChevronDown size={16} aria-hidden="true" />
            </a>
          </div>
          <p className="hx__intro hx-in" style={{ ['--d' as string]: '540ms' }}>
            Discover local sellers, compare delivered prices, bargain with sellers, shop with clarity.
          </p>
        </div>
        <div className="hx__visual hx-in" style={{ ['--d' as string]: '200ms' }}>
          <ShowcaseCarousel slides={slides} label="What you can find on PakFind" />
          {featured && <FloatingListing product={featured} />}
        </div>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------ Sections */

function SectionHead({ id, eyebrow, title, intro, action, align = 'split' }: { id: string; eyebrow: string; title: ReactNode; intro?: string; action?: ReactNode; align?: 'split' | 'stack' }) {
  return (
    <div className={`hs-head hs-head--${align}`}>
      <div>
        <span className="home-eyebrow">{eyebrow}</span>
        <h2 id={id}>{title}</h2>
        {intro && <p className="hs-head__intro">{intro}</p>}
      </div>
      {action}
    </div>
  )
}

function CategoryTile({ category, photo, index }: { category: Category; photo?: CategoryPhoto; index: number }) {
  const art = <CategoryArt slug={CATEGORY_SLUG_BY_NAME[category.name] ?? category.slug} size={index === 0 ? 72 : 48} />
  return (
    <Link className={`cx-tile cx-tile--${index}`} to={hrefFor(category)}>
      <span className="cx-tile__media">
        <ProductPhoto
          url={photo?.primary}
          alt=""
          width={index === 0 ? 720 : 420}
          height={index === 0 ? 720 : 420}
          fallback={<ProductPhoto url={photo?.backup} alt="" width={420} height={420} fallback={art} />}
        />
      </span>
      <span className="cx-tile__label">
        <span className="cx-tile__num">{String(index + 1).padStart(2, '0')}</span>
        <span className="cx-tile__name">{category.name}</span>
        <ArrowUpRight size={18} aria-hidden="true" className="cx-tile__go" />
      </span>
    </Link>
  )
}

function CategoriesSection({ categories, photos, loading }: { categories: Category[]; photos: Record<string, CategoryPhoto>; loading: boolean }) {
  const top = categories.filter((c) => c.is_active && !c.parent_id)
  // Lead with categories that have a photograph, keep the database order otherwise.
  const ordered = [...top].sort((a, b) => Number(Boolean(photos[b.id]?.primary)) - Number(Boolean(photos[a.id]?.primary))).slice(0, 6)
  if (!loading && !ordered.length) return null
  return (
    <section className="hs" aria-labelledby="cx-title">
      <div className="page">
        <SectionHead
          id="cx-title"
          eyebrow="Categories"
          title={
            <>
              Find Your Next <em>Favourite</em>
            </>
          }
          intro="Explore the things you love, all in one place."
          action={
            <Link to="/categories" className="home-link">
              Explore All <ArrowRight size={16} aria-hidden="true" />
            </Link>
          }
        />
        <div className="cx-grid" aria-busy={loading}>
          {loading
            ? Array.from({ length: 6 }, (_, i) => <div key={i} className={`cx-tile cx-tile--${i} skeleton`} />)
            : ordered.map((cat, i) => <CategoryTile key={cat.id} category={cat} photo={photos[cat.id]} index={i} />)}
        </div>
      </div>
    </section>
  )
}

function DifferenceSection() {
  const [ref, inView] = useInView<HTMLDivElement>()
  return (
    <section className="hs dx" aria-labelledby="dx-title">
      <div className={`page dx__grid${inView ? ' is-in' : ''}`} ref={ref}>
        <div className="dx__intro">
          <span className="home-eyebrow">The PakFind difference</span>
          <h2 id="dx-title">
            Shopping, <em>Without</em> the Guesswork.
          </h2>
          <p>Prices, sellers and delivery in plain view, before you decide.</p>
          <figure className="dx__photo">
            <img src="/images/showcase/lahore-960.webp" srcSet="/images/showcase/lahore-560.webp 560w, /images/showcase/lahore-960.webp 960w" sizes="(max-width: 960px) 100vw, 40vw" alt="Badshahi Mosque in Lahore at sunset" width={960} height={540} loading="lazy" decoding="async" />
          </figure>
        </div>
        <ol className="dx__list">
          {DIFFERENCE.map((d, i) => {
            const DIcon = d.icon
            return (
              <li key={d.title} className="dx__item" style={{ ['--i' as string]: i }}>
                <span className="dx__num">0{i + 1}</span>
                <span className="dx__icon" aria-hidden="true">
                  <DIcon size={20} />
                </span>
                <div>
                  <h3>{d.title}</h3>
                  <p>{d.text}</p>
                </div>
              </li>
            )
          })}
        </ol>
      </div>
    </section>
  )
}

function AdvisorSection({ listings }: { listings: ProductSummary[] }) {
  const previews = listings.filter((p) => p.primary_image_url).slice(0, 3)
  return (
    <section className="hs ax" aria-labelledby="ax-title">
      <div className="page ax__grid">
        <div className="ax__visual">
          <img src="/images/showcase/fashion-960.webp" srcSet="/images/showcase/fashion-560.webp 560w, /images/showcase/fashion-960.webp 960w" sizes="(max-width: 960px) 100vw, 46vw" alt="A rail of embroidered outfits in a boutique" width={960} height={536} loading="lazy" decoding="async" />
          {previews.length > 0 && (
            <div className="ax__previews">
              <span className="ax__previews-label">In the catalogue now</span>
              <ul>
                {previews.map((p) => (
                  <li key={p.id}>
                    <Link to={`/products/${p.slug}`}>
                      <span className="ax__pmedia">
                        <ProductPhoto url={p.primary_image_url} alt="" width={48} height={48} fallback={<CategoryArt slug={CATEGORY_SLUG_BY_NAME[p.category_name]} size={20} />} />
                      </span>
                      <span className="ax__ptext">
                        <span>{p.title}</span>
                        {p.base_price_paisa != null && <strong>{formatPKR(p.base_price_paisa)}</strong>}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        <div className="ax__copy">
          <span className="ax__badge">
            <Sparkles size={14} aria-hidden="true" /> AI Shopping Advisor
          </span>
          <h2 id="ax-title">
            Your Next Great Find Starts With a <em>Conversation.</em>
          </h2>
          <p>Tell PakFind what you’re looking for. Discover recommendations that match your style, needs, and budget.</p>
          <ul className="ax__prompts" aria-label="Start with an example">
            {ADVISOR_PROMPTS.map((q) => (
              <li key={q}>
                <Link to={`/advisor?q=${encodeURIComponent(q)}`}>
                  <span>“{q}”</span>
                  <ArrowUpRight size={15} aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
          <div className="ax__cta">
            <Link to="/advisor" className="btn btn--large">
              Open the Advisor <ArrowRight size={17} aria-hidden="true" />
            </Link>
            <span className="ax__note">No account needed. Suggestions come only from real listings.</span>
          </div>
        </div>
      </div>
    </section>
  )
}

function HowItWorks() {
  const [expanded, setExpanded] = useState(false)
  const detailsId = useId()
  const [ref, inView] = useInView<HTMLOListElement>()
  return (
    <section className="hs hw" id="how-it-works" aria-labelledby="hw-title">
      <div className="page">
        <SectionHead
          id="hw-title"
          eyebrow="How PakFind works"
          title={
            <>
              From Discovery to <em>Doorstep.</em>
            </>
          }
          action={
            <button type="button" className="home-link home-link--button" aria-expanded={expanded} aria-controls={detailsId} onClick={() => setExpanded((v) => !v)}>
              {expanded ? 'Show less' : 'Show details'}
              <ChevronDown size={16} aria-hidden="true" className={expanded ? 'is-flipped' : undefined} />
            </button>
          }
        />
        <ol className={`hw-steps${inView ? ' is-in' : ''}${expanded ? ' is-expanded' : ''}`} id={detailsId} ref={ref}>
          {STEPS.map((s, i) => {
            const SIcon = s.icon
            return (
              <li key={s.title} className="hw-step" style={{ ['--i' as string]: i }}>
                <span className="hw-step__node" aria-hidden="true">
                  <SIcon size={18} />
                </span>
                <span className="hw-step__num">0{i + 1}</span>
                <h3>{s.title}</h3>
                <p>{s.short}</p>
                <div className="hw-step__detail" hidden={!expanded}>
                  <p>{s.detail}</p>
                </div>
              </li>
            )
          })}
        </ol>
        {expanded && (
          <p className="hw__more">
            <Link to="/how-it-works" className="home-link">
              Read the full buyer guide <ArrowRight size={16} aria-hidden="true" />
            </Link>
          </p>
        )}
      </div>
    </section>
  )
}

function RecentlyViewed({ items, guest }: { items: RecentlyViewedItem[]; guest: boolean }) {
  if (!items.length) return null
  return (
    <section className="hs hs--tight" aria-labelledby="rv-title">
      <div className="page">
        <SectionHead
          id="rv-title"
          eyebrow="Recently viewed"
          title={
            <>
              Pick Up Where You <em>Left Off.</em>
            </>
          }
          action={
            guest ? undefined : (
              <Link to="/account#activity-title" className="home-link">
                View history <ArrowRight size={16} aria-hidden="true" />
              </Link>
            )
          }
        />
        <ul className="rv" aria-label="Recently viewed products">
          {items.map((item) => (
            <li key={item.id}>
              <Link to={`/products/${item.product_slug}`} className="rv__card">
                <span className="rv__media">
                  <ProductPhoto url={item.primary_image_url} alt="" width={240} height={240} fallback={<CategoryArt size={36} />} />
                </span>
                <span className="rv__title">{item.product_title}</span>
                <span className="rv__price">
                  {formatPKR(item.base_price_paisa)}
                  {guest && <small> when viewed</small>}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

function SellerSection() {
  return (
    <section className="hs sx" aria-labelledby="sx-title">
      <div className="page">
        <div className="sx__card">
          <div className="sx__media">
            <img src="/images/showcase/boutique-960.webp" srcSet="/images/showcase/boutique-560.webp 560w, /images/showcase/boutique-960.webp 960w, /images/showcase/boutique-1600.webp 1600w" sizes="(max-width: 960px) 100vw, 50vw" alt="Shelves of leather goods, ceramics and folded textiles in a shop" width={960} height={536} loading="lazy" decoding="async" />
          </div>
          <div className="sx__copy">
            <span className="home-eyebrow sx__eyebrow">For Pakistani businesses</span>
            <h2 id="sx-title">
              Your Store Deserves to Be <em>Discovered.</em>
            </h2>
            <p>Bring your products to a marketplace where customers are looking for their next great find.</p>
            <ul className="sx__points">
              <li>
                <PackageCheck size={16} aria-hidden="true" /> A verified storefront with sizes, colours and stock
              </li>
              <li>
                <Truck size={16} aria-hidden="true" /> Your own delivery areas and fees, plus shop pickup
              </li>
              <li>
                <Handshake size={16} aria-hidden="true" /> Customer questions and offers kept inside PakFind
              </li>
            </ul>
            <div className="sx__actions">
              <Link to="/sell/register" className="btn btn--large sx__cta">
                Start Selling With PakFind <ArrowRight size={17} aria-hidden="true" />
              </Link>
              <Link to="/sell" className="sx__more">
                How selling works
              </Link>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

export default function Landing() {
  const { user } = useAuth()
  const categories = useApi((signal) => api<Category[]>('/categories', { signal }), [])
  // One catalogue read feeds the hero slides, the floating listing, category photos and the Advisor previews.
  const catalog = useApi((signal) => api<SearchPage>('/search/products', { query: { sort_by: 'newest', page_size: 60, listing_type: 'local_shop' }, signal }), [])
  const recent = useApi(
    (signal) => (user ? api<RecentlyViewedItem[]>('/products/recently-viewed', { signal, query: { limit: 10 } }) : Promise.resolve(guestRecentlyViewed(10))),
    [user?.id],
  )
  const photos = useCategoryPhotos(categories.data ?? [], catalog.data)

  useEffect(() => {
    document.title = 'PakFind — Everything You Want. Every Seller Worth Finding.'
  }, [])

  return (
    <div className="home">
      <Hero categories={categories.data ?? []} catalog={catalog.data} />
      <CategoriesSection categories={categories.data ?? []} photos={photos} loading={categories.loading} />
      <DifferenceSection />
      <AdvisorSection listings={catalog.data?.items ?? []} />
      <HowItWorks />
      <RecentlyViewed items={recent.data ?? []} guest={!user} />
      <SellerSection />
    </div>
  )
}
