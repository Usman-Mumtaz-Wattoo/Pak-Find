import { useEffect } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { Reveal } from '../components/Reveal'
import { SellerSteps } from '../seller/SellerSteps'
import { AccountForm } from './auth/Register'
import { AuthShell } from './auth/AuthShell'
import '../styles/info.css'

const STEPS = [
  { title: 'Create a seller account', text: 'Your name, e-mail, mobile number and a password. Confirm your e-mail before signing in.' },
  { title: 'Describe your store', text: 'Shop name, city, area and how customers reach you. This is what shoppers see next to your products.' },
  { title: 'Upload documents', text: 'Your CNIC, and an NTN certificate or business licence if you have one. Files stay private to the PakFind review team.' },
  { title: 'Get verified', text: 'PakFind checks the documents. Until your store is verified, your products stay hidden from shoppers.' },
  { title: 'List products and sell', text: 'Add prices, stock and photos. Answer enquiries, reply to offers and deliver orders with the buyer’s delivery code.' },
]

/** /sell — the separate entry point for businesses. */
export function SellLanding() {
  const { user } = useAuth()
  useEffect(() => {
    document.title = 'Sell on PakFind'
  }, [])
  return (
    <div className="info">
      <header className="info-hero info-hero--butter">
        <span className="blob blob--butter info-hero__blob1" aria-hidden="true" />
        <span className="blob blob--peach info-hero__blob2" aria-hidden="true" />
        <div className="page info-hero__inner">
          <p className="info-hero__kicker">For shops and brands</p>
          <h1>Sell to shoppers who are already searching</h1>
          <p className="info-hero__lede">
            PakFind shows your products in search and comparisons next to your verified store name, city and delivery options. Customers order from you and pay cash on delivery.
          </p>
          <div className="info-hero__actions">
            {user?.roles.includes('seller') ? (
              <Link to="/seller" className="btn btn--large">Open my seller dashboard</Link>
            ) : user ? (
              <Link to="/seller/setup" className="btn btn--large">Open a store with this account</Link>
            ) : (
              <>
                <Link to="/sell/register" className="btn btn--large">Register your business</Link>
                <Link to="/login?next=%2Fseller" className="btn btn--ghost btn--large">Seller log in</Link>
              </>
            )}
          </div>
        </div>
      </header>

      <section className="page info-section" aria-labelledby="sell-steps">
        <h2 id="sell-steps">From sign-up to first order</h2>
        <ol className="step-rail">
          {STEPS.map((s, i) => (
            <Reveal as="li" key={s.title} delay={i * 70} className="step-rail__item glass">
              <span className="step-rail__n" aria-hidden="true">{i + 1}</span>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </Reveal>
          ))}
        </ol>
      </section>

      <section className="page info-section info-cols" aria-labelledby="sell-tools">
        <div>
          <h2 id="sell-tools">What your dashboard gives you</h2>
          <p className="muted">Everything runs on your real store data. Nothing is shown to shoppers until you publish it and your store is verified.</p>
        </div>
        <ul className="tick-list">
          <li>Products with options, prices, photos and stock counts</li>
          <li>Orders with status updates and delivery confirmation by code</li>
          <li>Customer questions and price offers in one place</li>
          <li>Delivery areas, fees and shop pickup</li>
          <li>Your sales, and the commission you owe, from PakFind’s ledger</li>
        </ul>
      </section>

      <section className="page info-section" aria-labelledby="sell-money">
        <div className="info-card glass">
          <h2 id="sell-money">How money works</h2>
          <p>
            Customers pay you directly with cash on delivery. PakFind does not hold customer money. For each delivered order you owe PakFind a commission, currently 5% of the order
            value, which your dashboard calculates and lists. Online payments are not available yet.
          </p>
          <p className="small muted">Read the <Link to="/terms">terms</Link> before you register. They are a draft and may change before launch.</p>
        </div>
      </section>
    </div>
  )
}

/** /sell/register — seller account creation, separate from shopper sign-up. */
export function SellerRegister() {
  const { user } = useAuth()
  if (user?.roles.includes('seller')) return <Navigate to="/seller" replace />
  if (user) return <Navigate to="/seller/setup" replace />
  return (
    <AuthShell
      title="Register your business"
      intro={
        <>
          <SellerSteps current={0} />
          <p>Start with the account you will use to run the store. Next you confirm your e-mail, describe the store and upload documents for verification.</p>
        </>
      }
      aside={<p>Verified stores appear in PakFind search with their city, area and delivery options.</p>}
    >
      <AccountForm role="seller" submitLabel="Create seller account" nameLabel="Your full name (store owner)" />
      <p className="auth__switch">
        Already have a seller account? <Link to="/login?next=%2Fseller">Log in</Link>
      </p>
      <p className="auth__switch auth__switch--seller">
        Only shopping? <Link to="/register">Create a shopper account</Link>
      </p>
    </AuthShell>
  )
}
