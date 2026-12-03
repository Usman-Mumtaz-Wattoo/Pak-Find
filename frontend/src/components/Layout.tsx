import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { ThemeToggle } from '../theme/ThemeContext'
import { Icon } from './LineIcon'
import { Logo } from './Logo'
import { CartIcon } from './AddToCartButton'
import { useCart } from '../cart/CartContext'

// Shop is reached through the search icon (and every search box); it is not a top-level tab.
const NAV = [
  { to: '/', label: 'Home', end: true },
  { to: '/categories', label: 'Categories' },
  { to: '/reels', label: 'Reels' },
  { to: '/advisor', label: 'Advisor' },
  { to: '/about', label: 'About' },
]

function useScrollToHash() {
  const { pathname, hash } = useLocation()
  useEffect(() => {
    if (hash) {
      const el = document.getElementById(hash.slice(1))
      if (el) {
        el.scrollIntoView()
        return
      }
    }
    window.scrollTo(0, 0)
  }, [pathname, hash])
}

export function Header() {
  const { user, logout } = useAuth()
  const { count } = useCart()
  const [open, setOpen] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const menuRef = useRef<HTMLDivElement>(null)
  const [scrolled, setScrolled] = useState(false)
  const [unreadCount, setUnreadCount] = useState<number>(0)

  useEffect(() => {
    if (!user) {
      setUnreadCount(0)
      return
    }
    let active = true
    const loadUnread = () => {
      api<{ unread_count: number }>('/notifications/unread-count')
        .then((res) => {
          if (active) setUnreadCount(res?.unread_count ?? 0)
        })
        .catch(() => {
          if (active) setUnreadCount(0)
        })
    }
    loadUnread()
    window.addEventListener('pakfind:notifications-updated', loadUnread)
    return () => {
      active = false
      window.removeEventListener('pakfind:notifications-updated', loadUnread)
    }
  }, [user, location.pathname])

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  useEffect(() => setOpen(false), [location.pathname, location.hash])
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  const signOut = async () => {
    await logout()
    navigate('/')
  }

  return (
    // On the home page the header sits transparently on the hero and turns solid once the page scrolls.
    <header className={`site-header${scrolled ? ' is-scrolled' : ''}${location.pathname === '/' && !scrolled && !open ? ' is-overlay' : ''}`}>
      <div className="page site-header__bar">
        <Link to="/" className="site-header__brand" aria-label="PakFind home">
          <Logo size={34} />
        </Link>
        <div id="site-menu" ref={menuRef} className={`site-header__menu${open ? ' is-open' : ''}`}>
          <nav aria-label="Main">
            <ul className="site-nav">
              {NAV.map((item) => (
                <li key={item.label}>
                  <NavLink to={item.to} end={item.end}>
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <div className="site-header__actions">
            <span className="site-header__divider" aria-hidden="true" />
            {user ? (
              <>
                {user.roles.includes('admin') && (
                  <Link to="/admin" className="site-header__link">
                    Admin dashboard
                  </Link>
                )}
                {user.roles.includes('seller') && (
                  <Link to="/seller" className="site-header__link">
                    Seller dashboard
                  </Link>
                )}
                <Link to="/account" className="site-header__link cart-link">
                  My account
                  {unreadCount > 0 && (
                    <span className="cart-link__count" title={`${unreadCount} unread notifications`} data-testid="nav-unread-count">
                      {unreadCount > 99 ? '99+' : unreadCount}
                    </span>
                  )}
                </Link>
                <button type="button" className="btn btn--ghost btn--small" onClick={signOut}>
                  Sign out
                </button>
              </>
            ) : (
              <>
                <Link to="/login" className="site-header__link">
                  Log in
                </Link>
                <Link to="/register" className="btn btn--small">
                  Sign up
                </Link>
              </>
            )}
          </div>
        </div>
        <div className="site-header__tools">
          <Link to="/products" className="hdr-icon" aria-label="Search products" title="Search products">
            <Icon name="search" size={20} />
          </Link>
          <ThemeToggle />
          <Link to="/cart" className="cart-link" aria-label={count ? `Cart, ${count} item${count === 1 ? '' : 's'}` : 'Cart'} data-testid="cart-link">
            <CartIcon size={20} />
            {count > 0 && <span className="cart-link__count">{count > 99 ? '99+' : count}</span>}
          </Link>
        </div>
        <button
          type="button"
          className="site-header__toggle"
          aria-expanded={open}
          aria-controls="site-menu"
          onClick={() => setOpen((v) => !v)}
        >
          <span className="site-header__toggle-lines" aria-hidden="true" />
          <span className="visually-hidden">{open ? 'Close menu' : 'Open menu'}</span>
        </button>
      </div>
    </header>
  )
}

const env = import.meta.env

export function Footer() {
  const socials = [
    { href: env.VITE_SOCIAL_FACEBOOK, label: 'Facebook' },
    { href: env.VITE_SOCIAL_INSTAGRAM, label: 'Instagram' },
    { href: env.VITE_SOCIAL_X, label: 'X' },
  ].filter((s) => s.href)
  // Contact details are shown only when the owner configures them (frontend .env); none are invented.
  const email = env.VITE_SUPPORT_EMAIL
  const phone = env.VITE_SUPPORT_PHONE
  return (
    <footer className="site-footer">
      <div className="page site-footer__grid">
        <div className="site-footer__brand">
          <Logo inverted size={34} />
          <p>Discover Pakistani sellers and brands, compare delivered prices, bargain where sellers allow it and shop with clarity.</p>
          <p className="urdu site-footer__urdu" lang="ur">
            ڈھونڈیں، موازنہ کریں، سمجھداری سے خریدیں
          </p>
          {(email || phone) && (
            <ul className="site-footer__contact">
              {email && (
                <li>
                  <a href={`mailto:${email}`}>{email}</a>
                </li>
              )}
              {phone && (
                <li>
                  <a href={`tel:${phone.replace(/[^+\d]/g, '')}`}>{phone}</a>
                </li>
              )}
            </ul>
          )}
        </div>
        <nav aria-label="Explore">
          <h2 className="site-footer__heading">Explore</h2>
          <ul>
            <li><Link to="/">Home</Link></li>
            <li><Link to="/products">Shop & search</Link></li>
            <li><Link to="/categories">Categories</Link></li>
            <li><Link to="/reels">Reels</Link></li>
            <li><Link to="/advisor">Shopping Advisor</Link></li>
          </ul>
        </nav>
        <nav aria-label="PakFind">
          <h2 className="site-footer__heading">Company</h2>
          <ul>
            <li><Link to="/about">About PakFind</Link></li>
            <li><Link to="/how-it-works">How it works</Link></li>
            <li><Link to="/contact">Contact</Link></li>
            <li><Link to="/help">Help and support</Link></li>
          </ul>
        </nav>
        <nav aria-label="Sellers">
          <h2 className="site-footer__heading">For sellers</h2>
          <ul>
            <li><Link to="/sell">Sell on PakFind</Link></li>
            <li><Link to="/sell/register">Register your business</Link></li>
            <li><Link to="/seller">Seller dashboard</Link></li>
          </ul>
        </nav>
        <nav aria-label="Policies">
          <h2 className="site-footer__heading">Policies</h2>
          <ul>
            <li><Link to="/privacy">Privacy policy</Link></li>
            <li><Link to="/terms">Terms and conditions</Link></li>
            <li><Link to="/faq">FAQ</Link></li>
          </ul>
          {socials.length > 0 && (
            <ul className="site-footer__social">
              {socials.map((s) => (
                <li key={s.label}>
                  <a href={s.href} rel="noopener noreferrer" target="_blank">
                    {s.label}
                  </a>
                </li>
              ))}
            </ul>
          )}
        </nav>
      </div>
      <div className="page site-footer__base">
        <span>© {new Date().getFullYear()} PakFind</span>
        <span>Built in Pakistan, for Pakistani shoppers and sellers</span>
      </div>
    </footer>
  )
}

export function SiteLayout() {
  useScrollToHash()
  const { pathname } = useLocation()
  return (
    <>
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <Header />
      <main id="main" tabIndex={-1} key={pathname} className="page-enter">
        <Outlet />
      </main>
      <Footer />
    </>
  )
}
