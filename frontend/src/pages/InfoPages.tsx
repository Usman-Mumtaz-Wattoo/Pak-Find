import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { api, apiHref } from '../api/client'
import type { Brand, Category, SearchPage } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { Icon } from '../components/LineIcon'
import { Reveal } from '../components/Reveal'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatPKR } from '../lib/format'
import { useApi } from '../lib/useApi'
import { CategoryPhotoCard, useCategoryPhotos } from '../components/CategoryPhotoCard'
import '../styles/info.css'

function useTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · PakFind`
  }, [title])
}

function InfoHero({ kicker, title, lede, tone = 'mint', children }: { kicker: string; title: string; lede: ReactNode; tone?: 'mint' | 'peach' | 'lavender' | 'butter'; children?: ReactNode }) {
  return (
    <header className={`info-hero info-hero--${tone}`}>
      <span className="blob blob--sage info-hero__blob1" aria-hidden="true" />
      <span className={`blob blob--${tone === 'mint' ? 'butter' : tone} info-hero__blob2`} aria-hidden="true" />
      <span className="info-hero__float info-hero__float--1" aria-hidden="true" />
      <span className="info-hero__float info-hero__float--2" aria-hidden="true" />
      <div className="page info-hero__inner">
        <p className="info-hero__kicker">{kicker}</p>
        <h1>{title}</h1>
        <p className="info-hero__lede">{lede}</p>
        {children}
      </div>
    </header>
  )
}

/* ================= How it works ================= */

const SHOPPER_STEPS = [
  {
    title: 'Search',
    text: 'Type what you need in the search bar, or open a category. Search matches product names, descriptions, brands and categories, including the start of a word: “char” finds “charger”.',
    tip: 'Add a city to see shops near you.',
  },
  {
    title: 'Filter and sort',
    text: 'Narrow results by category, city, price range and stock. Sort by newest, lowest price or highest price.',
    tip: 'Tick “In stock only” to hide sold-out items.',
  },
  {
    title: 'Compare',
    text: 'Search opens as a price comparison: every matching listing from every shop, cheapest first, with the shop, its city, stock and delivery.',
    tip: 'Similar listings can differ in size or quality: open each one before you choose.',
  },
  {
    title: 'Check the seller',
    text: 'Every product shows the store, its city and area, its verification status and its reviews. Reviews can only be written after a delivered order.',
    tip: 'Open “More from this seller” to see their whole range.',
  },
  {
    title: 'Choose where to buy',
    text: 'For a local seller, add the product to your cart and order with cash on delivery. For an official brand listing, PakFind sends you to the brand’s own website.',
    tip: 'Brand-tagged products from resellers show a note that they are not the official store.',
  },
]

export function HowItWorksPage() {
  useTitle('How PakFind works')
  return (
    <div className="info">
      <InfoHero
        kicker="Guide for shoppers"
        title="How PakFind works"
        lede="PakFind is a product search and comparison site for Pakistan. It does not make or stock products: it shows you what verified shops and brands offer, so you can decide where to buy."
      >
        <nav className="info-toc" aria-label="On this page">
          <a href="#search">Searching</a>
          <a href="#comparing">Comparing</a>
          <a href="#brands">Brands and shops</a>
          <a href="#verification">Verification</a>
          <a href="#buying">Buying</a>
        </nav>
      </InfoHero>

      <section className="page info-section" id="search" aria-labelledby="hiw-steps">
        <h2 id="hiw-steps">From search to choosing a seller</h2>
        <ol className="step-rail">
          {SHOPPER_STEPS.map((s, i) => (
            <Reveal as="li" key={s.title} delay={i * 70} className="step-rail__item glass" id={i === 2 ? 'comparing' : undefined}>
              <span className="step-rail__n" aria-hidden="true">{i + 1}</span>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
              <p className="step-rail__tip">{s.tip}</p>
            </Reveal>
          ))}
        </ol>
      </section>

      <section className="page info-section info-cols" id="brands" aria-labelledby="hiw-brands">
        <div>
          <h2 id="hiw-brands">Pakistani brands and local shops</h2>
          <p className="muted">PakFind shows two kinds of listings and labels each one so you always know who you would buy from.</p>
        </div>
        <div className="info-pair">
          <Reveal className="info-card glass">
            <h3>Local shop products</h3>
            <p>Listed by an independent shop that PakFind verified. The shop sets the price and stock, delivers the order and answers your questions.</p>
            <Link to="/products">Browse shop products</Link>
          </Reveal>
          <Reveal className="info-card glass" delay={100}>
            <h3>Official brand listings</h3>
            <p>Products from a verified brand’s own website. PakFind links you there and shows the price the brand published when we last checked. You buy on the brand’s site.</p>
          </Reveal>
        </div>
      </section>

      <section className="page info-section info-cols" id="verification" aria-labelledby="hiw-ver">
        <div>
          <h2 id="hiw-ver">Seller verification</h2>
          <p className="muted">What happens before a store can appear in search.</p>
        </div>
        <ol className="timeline">
          <li><strong>The seller registers</strong> with their name, e-mail, mobile number and store details: business name, city and area.</li>
          <li><strong>Documents are uploaded</strong>: CNIC, and an NTN certificate, business licence or utility bill where available. They are stored privately and only PakFind administrators can open them.</li>
          <li><strong>An administrator reviews</strong> the store and approves or rejects it with a reason. Every decision is recorded in an audit log.</li>
          <li><strong>The store goes live.</strong> Its published products appear in search with a “Verified seller” badge.</li>
          <li><strong>It can be suspended</strong> if shoppers report problems that PakFind confirms.</li>
        </ol>
      </section>
      <section className="page info-section">
        <p className="info-callout glass">
          Verification confirms who the seller is and where they operate. It does not guarantee product quality. Read reviews and the full listing before you buy.
        </p>
      </section>

      <section className="page info-section info-cols" id="buying" aria-labelledby="hiw-buy">
        <div>
          <h2 id="hiw-buy">How purchasing works</h2>
          <p className="muted">What is available today, and what is not offered.</p>
        </div>
        <div className="status-table glass">
          <div className="status-table__row">
            <span className="badge badge--green">Available</span>
            <p>Search, filters, comparison, product and seller details, reviews, asking the seller a question, and WhatsApp where the seller provides it. Official brand listings open the brand’s website.</p>
          </div>
          <div className="status-table__row">
            <span className="badge badge--green">Available</span>
            <p>Ordering from verified local sellers: add to cart, choose delivery or pickup, and pay the seller cash on delivery. Your account shows a six-digit delivery code; give it to the seller only when you have the parcel in hand. You can cancel before the seller starts preparing, report a problem, and review what you received.</p>
          </div>
          <div className="status-table__row">
            <span className="badge badge--grey">Not offered</span>
            <p>Card or mobile-wallet payment, and PakFind holding your money. We will say clearly if this changes.</p>
          </div>
        </div>
      </section>

      <section className="page info-section info-next">
        <Link to="/products" className="btn btn--large">Start searching</Link>
        <Link to="/faq" className="btn btn--ghost btn--large">Read the FAQ</Link>
      </section>
    </div>
  )
}

/* ================= Discover PakFind (details moved off the homepage) ================= */

interface StoreEntry {
  business_name: string
  slug: string
  city: string
  primary_area: string
  pickup_enabled: boolean
}

interface PublicListing {
  id: string
  title: string
  brand_name: string
  price_paisa?: number | null
  visit_url: string
}

const TRUST = [
  'Identity documents checked privately by PakFind',
  'Stores stay hidden from search until approved',
  'Reviews only from delivered orders',
  'Cash on delivery, confirmed with your own delivery code',
]

const ORDER_STEPS = [
  { title: 'Search', text: 'One search shows every verified seller’s listing with price, city and stock.' },
  { title: 'Compare', text: 'Search shows every shop’s listing with price, stock and delivery, cheapest first.' },
  { title: 'Add to cart', text: 'Choose home delivery where the seller delivers, or pickup.' },
  { title: 'Pay on delivery', text: 'Pay the seller in cash when the parcel reaches you.' },
  { title: 'Confirm', text: 'Give the seller your delivery code only once the parcel is in your hands.' },
]

export function DiscoverPakFindPage() {
  useTitle('Discover PakFind')
  const [city, setCity] = useState('')
  const cities = useApi((signal) => api<string[]>('/search/cities', { signal }), [])
  const stores = useApi((signal) => api<StoreEntry[]>('/sellers', { signal, query: { limit: 60, city: city || undefined } }), [city])
  const brands = useApi((signal) => api<Brand[]>('/brands', { signal }), [])
  const listings = useApi((signal) => api<{ items: PublicListing[] }>('/brand-listings', { signal, query: { page_size: 4 } }), [])
  const verifiedBrands = (brands.data ?? []).filter((b) => b.is_verified)

  return (
    <div className="info">
      <InfoHero kicker="Discover PakFind" title="What PakFind is, and who sells here" lede="PakFind is one search for products from Pakistani shops and brands. Here is how it works, how sellers are checked and which stores you can buy from.">
        <nav className="info-toc" aria-label="On this page">
          <a href="#ordering">How ordering works</a>
          <a href="#verified">Verified sellers</a>
          <a href="#stores">Stores</a>
          <a href="#brands">Brands</a>
          <a href="#selling">Selling on PakFind</a>
        </nav>
      </InfoHero>

      <section className="page info-section" id="ordering" aria-labelledby="dp-ordering">
        <div className="info-section__head">
          <h2 id="dp-ordering">How ordering works</h2>
          <Link to="/how-it-works">Full guide</Link>
        </div>
        <ol className="mini-steps">
          {ORDER_STEPS.map((s, i) => (
            <Reveal as="li" key={s.title} delay={i * 50} className="mini-steps__item glass">
              <span className="mini-steps__n" aria-hidden="true">{i + 1}</span>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </Reveal>
          ))}
        </ol>
      </section>

      <section className="page info-section info-cols" id="verified" aria-labelledby="dp-verified">
        <div>
          <h2 id="dp-verified">What “verified seller” means</h2>
          <p className="muted">Verification confirms who sells, not product quality. Read reviews before you buy.</p>
          <Link to="/how-it-works#verification">How verification works</Link>
        </div>
        <Reveal className="info-card glass">
          <ul className="tick-mini">
            {TRUST.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </Reveal>
      </section>

      <section className="page info-section" id="stores" aria-labelledby="dp-stores">
        <div className="info-section__head">
          <h2 id="dp-stores">Stores on PakFind</h2>
          {(cities.data ?? []).length > 0 && (
            <div className="field field--inline">
              <label htmlFor="dp-city">City</label>
              <select id="dp-city" className="input" value={city} onChange={(e) => setCity(e.target.value)}>
                <option value="">All cities</option>
                {(cities.data ?? []).map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
          )}
        </div>
        {stores.loading ? (
          <Loading label="Loading stores" />
        ) : stores.error ? (
          <ErrorState message={stores.error} onRetry={stores.reload} />
        ) : stores.data && stores.data.length ? (
          <ul className="store-dir" data-testid="store-directory">
            {stores.data.map((st) => (
              <li key={st.slug}>
                <Link to={`/stores/${st.slug}`} className="store-dir__item">
                  <span className="store-dir__icon"><Icon name="stores" size={20} /></span>
                  <span className="store-dir__text">
                    <strong>{st.business_name}</strong>
                    <span className="small muted">{st.primary_area}, {st.city}{st.pickup_enabled ? ' · pickup' : ''}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{city ? `No verified store in ${city} yet.` : 'Verified stores appear here once PakFind approves them.'}</p>
        )}
      </section>

      <section className="page info-section info-cols" id="brands" aria-labelledby="dp-brands">
        <div>
          <h2 id="dp-brands">Pakistani brands</h2>
          <p className="muted">Verified brand names help you find original products. Official brand listings open the brand’s own website.</p>
        </div>
        <Reveal className="info-card glass">
          {verifiedBrands.length ? (
            <ul className="pill-list">
              {verifiedBrands.map((b) => (
                <li key={b.id}>
                  <Link to={`/products?query=${encodeURIComponent(b.name)}`}>{b.name}</Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted small">{brands.loading ? 'Loading brands…' : 'No brands are verified yet.'}</p>
          )}
          {listings.data && listings.data.items.length > 0 && (
            <ul className="listing-mini">
              {listings.data.items.map((l) => (
                <li key={l.id}>
                  <a href={apiHref(l.visit_url)} target="_blank" rel="noopener noreferrer">
                    <span>{l.brand_name}: {l.title}</span>
                    <span className="listing-mini__go">{l.price_paisa ? formatPKR(l.price_paisa) : 'Official site'} ↗</span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </Reveal>
      </section>

      <section className="page info-section" id="selling" aria-labelledby="dp-selling">
        <div className="discover-sell glass">
          <div>
            <h2 id="dp-selling">Selling on PakFind</h2>
            <p className="muted">Local shops list products, take cash-on-delivery orders and pay a small commission per delivered order.</p>
          </div>
          <div className="info-next">
            <Link to="/sell" className="btn">For sellers</Link>
            <Link to="/about" className="btn btn--ghost">About PakFind</Link>
          </div>
        </div>
      </section>
    </div>
  )
}

/* ================= About ================= */

export function AboutPage() {
  useTitle('About PakFind')
  return (
    <div className="info">
      <InfoHero
        kicker="About PakFind"
        title="One place to find Pakistan’s shops and brands."
        lede="PakFind is a product discovery and shopping platform for Pakistan. It brings local sellers and official brand listings into one search, with clear prices, real seller details and cash on delivery."
      />

      <section className="page info-section about-split" aria-labelledby="about-problem">
        <Reveal className="about-split__media">
          <img src="/images/showcase/fashion-960.webp" alt="Embroidered kurtas on a rail in a Pakistani boutique" width={960} height={536} loading="lazy" decoding="async" />
        </Reveal>
        <Reveal className="about-split__copy" delay={80}>
          <span className="info-eyebrow">The problem</span>
          <h2 id="about-problem">Good shops are hard to find online.</h2>
          <p>
            Many Pakistani sellers trade through social media posts and chat groups. Prices sit behind “DM for price”, stock is unclear, and it is hard to tell who is
            behind a page — so shoppers spend hours asking around, and good shops stay invisible.
          </p>
        </Reveal>
      </section>

      <section className="page info-section" aria-labelledby="about-how">
        <div className="about-duo">
          <Reveal className="about-duo__card">
            <span className="info-eyebrow">For shoppers</span>
            <h2 id="about-how">Find it, compare it, buy it.</h2>
            <ul className="about-list">
              <li>Search by words (English or Roman Urdu), a product link or a photo.</li>
              <li>Compare listings side by side, with delivery to your city included.</li>
              <li>See each seller’s city, area and verification status before you buy.</li>
              <li>Make an offer where the seller allows bargaining, and pay cash on delivery.</li>
            </ul>
            <Link to="/products" className="btn">Start shopping</Link>
          </Reveal>
          <Reveal className="about-duo__card about-duo__card--dark" delay={80}>
            <span className="info-eyebrow">For sellers</span>
            <h2>A storefront without building a website.</h2>
            <ul className="about-list">
              <li>A verified store page with products, sizes, colours and stock.</li>
              <li>Your own delivery areas and fees, plus optional shop pickup.</li>
              <li>Customer questions and price offers kept inside PakFind.</li>
              <li>Orders, delivery codes and earnings in one dashboard.</li>
            </ul>
            <Link to="/sell" className="btn btn--light">Sell on PakFind</Link>
          </Reveal>
        </div>
      </section>

      <section className="page info-section" aria-labelledby="about-values">
        <span className="info-eyebrow">Our principles</span>
        <h2 id="about-values">What you can rely on</h2>
        <ul className="value-grid">
          {[
            { t: 'Real information only', d: 'Prices, stock and products come from sellers and brands. We never invent listings, ratings or numbers.', tone: 'mint' },
            { t: 'Honest about limits', d: 'If something is not offered yet — card payments, for example — the site says so.', tone: 'butter' },
            { t: 'Local first', d: 'Cities, areas and Pakistani brands are at the centre of search.', tone: 'lavender' },
            { t: 'Private by default', d: 'Seller documents stay private, and contact details in messages are hidden until an order needs them.', tone: 'peach' },
          ].map((v, i) => (
            <Reveal as="li" key={v.t} delay={i * 70} className={`value value--${v.tone}`}>
              <h3>{v.t}</h3>
              <p>{v.d}</p>
            </Reveal>
          ))}
        </ul>
        <p className="urdu about__urdu" lang="ur">ڈھونڈیں، موازنہ کریں، سمجھداری سے خریدیں</p>
        <p className="small muted">“Find, compare, buy wisely.”</p>
      </section>

      <section className="page info-section info-next">
        <Link to="/how-it-works" className="btn btn--large">See how it works</Link>
        <Link to="/contact" className="btn btn--ghost btn--large">Contact us</Link>
      </section>
    </div>
  )
}

/* ================= FAQ ================= */

const FAQ_GROUPS: { group: string; items: { q: string; a: ReactNode }[] }[] = [
  {
    group: 'Using PakFind',
    items: [
      { q: 'What is PakFind?', a: 'A product discovery platform for Pakistan. It brings listings from verified local sellers and official brand listings into one search, so you can compare before you buy.' },
      { q: 'Do I need an account to search?', a: 'No. Searching, comparing prices, reading product pages and adding to your cart all work without an account. At checkout you log in or create an account with your name, e-mail and phone, and your cart comes with you.' },
      { q: 'How does search work?', a: 'Search matches words in product names and descriptions, including the start of a word, and also category and brand names. Add a city, a price range or “in stock only” to narrow it down.' },
      { q: 'Can I compare products from different sellers?', a: 'Yes. Search for a product, for example “white kurta”: the results list every matching listing from PakFind sellers, cheapest first, with each shop’s price, stock and delivery. Only PakFind sellers are shown; PakFind does not show prices from other websites.' },
    ],
  },
  {
    group: 'Sellers and trust',
    items: [
      { q: 'Who sells the products?', a: 'Independent local businesses that created a store on PakFind and passed verification. Official brand listings link to the brand’s own website.' },
      { q: 'What does “verified seller” mean?', a: 'A PakFind administrator reviewed the business details and documents the seller submitted. It confirms who the seller is; it is not a guarantee of product quality.' },
      { q: 'Are reviews real?', a: 'Reviews can only be written by a buyer after a delivered order, and are marked “Delivered order”.' },
      { q: 'What if a product looks fake or wrong?', a: 'Log in and choose “Report this listing” on the product page. PakFind reviews every report; listings can be taken down and stores suspended.' },
    ],
  },
  {
    group: 'Orders, payment and delivery',
    items: [
      { q: 'Can I order on PakFind now?', a: 'Yes, from verified local sellers. Add the product to your cart, choose home delivery (where the seller delivers to your area) or pickup, and place the order. Official brand listings open the brand’s own website instead.' },
      { q: 'How do I pay?', a: 'Cash on delivery, paid to the seller when the parcel reaches you (or when you collect it). PakFind does not take card or mobile-wallet payments and does not hold your money.' },
      { q: 'What is the delivery code?', a: 'When an order is out for delivery, your account shows a six-digit code. Give it to the seller only when you have the parcel. It confirms delivery.' },
      { q: 'Can I bargain?', a: 'Where the seller allows it, a product shows “Seller accepts offers”. Offers are sent to the seller, who can accept, reject or counter.' },
    ],
  },
  {
    group: 'Your account',
    items: [
      { q: 'Why do you verify my e-mail and phone?', a: 'To make sure account and order updates reach the right person. E-mail confirmation uses a link; phone verification uses a short-lived code.' },
      { q: 'I forgot my password.', a: <>Use <Link to="/forgot-password">Forgot password</Link> to request password-reset instructions by e-mail.</> },
      { q: 'How do I sell on PakFind?', a: <>Use the separate <Link to="/sell">seller registration</Link>. Shopper and seller accounts are created on different pages.</> },
    ],
  },
]

export function FaqPage() {
  useTitle('Frequently asked questions')
  const [q, setQ] = useState('')
  const term = q.trim().toLowerCase()
  const groups = useMemo(
    () =>
      FAQ_GROUPS.map((g) => ({
        ...g,
        items: g.items.filter((i) => !term || i.q.toLowerCase().includes(term) || (typeof i.a === 'string' && i.a.toLowerCase().includes(term))),
      })).filter((g) => g.items.length),
    [term],
  )
  return (
    <div className="info">
      <InfoHero kicker="Help" tone="lavender" title="Frequently asked questions" lede="Short answers about searching, sellers, orders and your account.">
        <div className="faq-search glass">
          <label htmlFor="faq-q" className="visually-hidden">Search the questions</label>
          <input id="faq-q" className="faq-search__input" type="search" placeholder="Search the questions, e.g. delivery" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </InfoHero>
      <div className="page info-section faq-layout">
        <nav className="faq-groups" aria-label="Question groups">
          {FAQ_GROUPS.map((g) => (
            <a key={g.group} href={`#${g.group.toLowerCase().replace(/[^a-z]+/g, '-')}`}>{g.group}</a>
          ))}
        </nav>
        <div className="faq">
          {groups.length === 0 && (
            <p className="muted">
              No question matches “{q}”. Try another word, or <Link to="/contact">contact us</Link>.
            </p>
          )}
          {groups.map((g) => (
            <section key={g.group} id={g.group.toLowerCase().replace(/[^a-z]+/g, '-')} aria-label={g.group} className="faq__group">
              <h2>{g.group}</h2>
              <div className="faq__list">
                {g.items.map((item) => (
                  <details className="faq__item glass" key={item.q}>
                    <summary>{item.q}</summary>
                    <p>{item.a}</p>
                  </details>
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>
    </div>
  )
}

/* ================= Contact ================= */

const support = import.meta.env.VITE_SUPPORT_EMAIL

export function ContactPage() {
  useTitle('Contact and support')
  const { user } = useAuth()
  const phone = import.meta.env.VITE_SUPPORT_PHONE
  return (
    <div className="info">
      <InfoHero kicker="Contact" title="How can we help?" lede="Most questions are answered fastest by the right page below. For anything else, reach the PakFind team directly." />
      <section className="page info-section contact-layout" aria-labelledby="contact-routes">
        <div>
          <h2 id="contact-routes">Quick answers</h2>
          <ul className="route-grid">
            <Reveal as="li" className="route glass">
              <h3>A product or an order</h3>
              <p>Sellers know their products best. Open the product and choose “Ask the seller a question”; order updates and replies appear in your account.</p>
              {user ? <Link to="/account">Open my account</Link> : <Link to="/products">Find the product</Link>}
            </Reveal>
            <Reveal as="li" className="route glass" delay={60}>
              <h3>Account and password</h3>
              <p>Reset your password with an e-mail code, or verify your e-mail and phone number.</p>
              {user ? <Link to="/account">Account settings</Link> : <Link to="/forgot-password">Reset my password</Link>}
            </Reveal>
            <Reveal as="li" className="route glass" delay={120}>
              <h3>Selling on PakFind</h3>
              <p>Registration, documents, verification, delivery areas and commission.</p>
              <Link to="/sell">Seller information</Link>
            </Reveal>
            <Reveal as="li" className="route glass" delay={180}>
              <h3>A problem with a delivered order</h3>
              <p>Within 7 days of delivery you can report a problem from the order in your account.</p>
              <Link to="/faq">How disputes work</Link>
            </Reveal>
          </ul>
        </div>
        <aside className="info-card glass contact-card" id="contact" aria-labelledby="contact-direct">
          <h2 id="contact-direct">Contact the PakFind team</h2>
          {support || phone ? (
            <>
              <ul className="contact-card__list">
                {support && (
                  <li>
                    <span>E-mail</span>
                    <a href={`mailto:${support}`}>{support}</a>
                  </li>
                )}
                {phone && (
                  <li>
                    <span>Phone</span>
                    <a href={`tel:${phone.replace(/[^+\d]/g, '')}`}>{phone}</a>
                  </li>
                )}
              </ul>
              <p className="small muted">Include the product or order link, and any reference shown in an error message, so we can help quickly.</p>
              {support && (
                <a className="btn btn--block" href={`mailto:${support}`}>
                  Write an e-mail
                </a>
              )}
            </>
          ) : (
            <p>
              Official contact details have not been published yet. Until then, use the routes on this page; when you report a problem, include the reference shown in the error
              message.
            </p>
          )}
        </aside>
      </section>
    </div>
  )
}

/* ================= Categories ================= */

export function CategoriesPage() {
  useTitle('Categories')
  const categories = useApi((signal) => api<Category[]>('/categories', { signal }), [])
  // Photos are taken from real listings in each category (newest first).
  const catalog = useApi((signal) => api<SearchPage>('/search/products', { query: { sort_by: 'newest', page_size: 100, listing_type: 'local_shop' }, signal }), [])
  const top = (categories.data ?? []).filter((c) => !c.parent_id && c.is_active)
  const photos = useCategoryPhotos(categories.data ?? [], catalog.data)
  return (
    <div className="info">
      <InfoHero kicker="Browse" title="All categories" lede="Pick a category to see every product in it from PakFind sellers. You can then filter by city, price and stock." />
      <section className="page info-section" aria-label="Categories">
        {categories.loading ? (
          <div className="home-cats" aria-busy="true">
            {Array.from({ length: 8 }, (_, i) => (
              <div key={i} className="home-cat skeleton" />
            ))}
          </div>
        ) : categories.error ? (
          <ErrorState message={categories.error} onRetry={categories.reload} />
        ) : top.length === 0 ? (
          <EmptyState title="No categories yet">Categories appear here once the catalogue is set up.</EmptyState>
        ) : (
          <ul className="home-cats cat-photo-index">
            {top.map((c, i) => {
              const subs = (c.children ?? []).filter((s) => s.is_active)
              return (
                <Reveal as="li" key={c.id} delay={(i % 4) * 50} className="cat-photo-index__item">
                  <CategoryPhotoCard category={c} photo={photos[c.id]} description={c.description} />
                  {subs.length > 0 && (
                    <ul className="cat-index__subs">
                      {subs.map((s) => (
                        <li key={s.id}>
                          <Link to={`/products?category=${s.slug}`}>{s.name}</Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </Reveal>
              )
            })}
          </ul>
        )}
      </section>
    </div>
  )
}
