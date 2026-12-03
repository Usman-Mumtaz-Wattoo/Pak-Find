import { useEffect, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

function ContentPage({ title, children }: { title: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · PakFind`
  }, [title])
  return (
    <article className="page content-page">
      <h1>{title}</h1>
      {children}
    </article>
  )
}

const support = import.meta.env.VITE_SUPPORT_EMAIL

export function Help() {
  return (
    <ContentPage title="Help and support">
      <p className="lede">Answers about searching, sellers, orders and your account.</p>
      <h2>Searching and comparing</h2>
      <p>
        Search matches words in product titles and descriptions, including the start of a word (“char” finds “charger”). Filter by
        category, city, price and stock. Results open as a price comparison: each matching listing from each shop, cheapest first, with stock
        and delivery. Listings are never merged, because two similar products can still differ.
      </p>
      <h2>Sellers</h2>
      <p>
        Only storefronts approved by a PakFind administrator appear in search. Read <Link to="/how-it-works#verification">how sellers are
        verified</Link> to see what the badge does and does not mean.
      </p>
      <h2>Orders and payment</h2>
      <p>
        Orders with local sellers are paid by Cash on Delivery. When your order is out for delivery you can show a six-digit
        delivery code in your account; give it to the seller only when you have the parcel.
      </p>
      <h2>Your account</h2>
      <p>
        Forgot your password? <Link to="/forgot-password">Reset it with an e-mail code</Link>. Codes are valid for 10 minutes and
        stop working after 5 wrong attempts; you can then request a new one.
      </p>
      <h2 id="contact">Contact</h2>
      {support ? (
        <p>
          E-mail <a href={`mailto:${support}`}>{support}</a>. Include the reference shown in any error message so we can find the
          problem quickly.
        </p>
      ) : (
        <p>
          A public support address has not been published yet. When you report a problem, include the reference shown in the error
          message.
        </p>
      )}
    </ContentPage>
  )
}

export function Privacy() {
  return (
    <ContentPage title="Privacy policy">
      <p className="notice notice--warning">Draft for review before PakFind’s public launch. It describes what the software does today.</p>
      <h2>What we store</h2>
      <p>
        Your name, e-mail address, mobile number, hashed password, the orders you place and messages you send through PakFind.
        Sellers also provide business details and verification documents.
      </p>
      <h2>How it is protected</h2>
      <p>
        Authentication and e-mail confirmation are handled by the configured account service. Seller documents and payment evidence are private files
        that only administrators can open, and every such access is logged.
      </p>
      <h2>Who can see your contact details</h2>
      <p>
        A seller sees your phone number and delivery address only while your order needs them, and for 7 days after delivery.
        Phone numbers, e-mail addresses and links typed into messages, offers and reviews are hidden automatically.
      </p>
      <h2>Messages we send</h2>
      <p>E-mail confirmation or verification codes, password reset instructions, and notifications about your own orders inside your account.</p>
    </ContentPage>
  )
}

export function Terms() {
  return (
    <ContentPage title="Terms and conditions">
      <p className="notice notice--warning">Draft for review before PakFind’s public launch.</p>
      <h2>PakFind’s role</h2>
      <p>
        PakFind lists products offered by independent sellers and links to official brand websites. The seller is responsible for
        the product, its description, stock and delivery.
      </p>
      <h2>Verification</h2>
      <p>
        A verified badge means PakFind reviewed the seller’s business details and documents. It is not a guarantee of product
        quality or authenticity.
      </p>
      <h2>Payments</h2>
      <p>Orders are paid by Cash on Delivery. PakFind does not process card or mobile-wallet payments at this time.</p>
      <h2>Your account</h2>
      <p>Keep your password and one-time codes private. PakFind staff will never ask you for a code.</p>
    </ContentPage>
  )
}

export function NotFound() {
  return (
    <ContentPage title="Page not found">
      <p className="lede">This address does not match any page on PakFind.</p>
      <p>
        <Link className="btn" to="/">
          Go to the home page
        </Link>
      </p>
    </ContentPage>
  )
}
