import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation, useOutletContext } from 'react-router-dom'
import { ApiError, api, errorMessage } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Logo } from '../components/Logo'
import { ErrorState, Loading } from '../components/States'
import { ThemeToggle } from '../theme/ThemeContext'
import type { SellerProfile } from './types'
import '../styles/admin.css'
import '../styles/seller.css'

const GROUPS = [
  { label: null, items: [{ to: '/seller', label: 'Overview', end: true }] },
  {
    label: 'Store',
    items: [
      { to: '/seller/store', label: 'Store profile' },
      { to: '/seller/settings', label: 'Delivery and pickup' },
    ],
  },
  {
    label: 'Catalogue',
    items: [
      { to: '/seller/products', label: 'Products and stock' },
      { to: '/seller/products/new', label: 'Add a product' },
    ],
  },
  {
    label: 'Customers',
    items: [
      { to: '/seller/orders', label: 'Orders' },
      { to: '/seller/enquiries', label: 'Enquiries' },
      { to: '/seller/bargains', label: 'Bargaining requests' },
      { to: '/seller/reviews', label: 'Reviews' },
      { to: '/seller/disputes', label: 'Order problems' },
    ],
  },
  {
    label: 'Money and updates',
    items: [
      { to: '/seller/earnings', label: 'Sales and commission' },
      { to: '/seller/notifications', label: 'Notifications' },
    ],
  },
]

export interface SellerContext {
  profile: SellerProfile
  setProfile: (p: SellerProfile) => void
  reloadProfile: () => void
}

/** The signed-in seller's storefront, loaded once by the layout. */
export function useSeller(): SellerContext {
  return useOutletContext<SellerContext>()
}

export default function SellerLayout() {
  const { user, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const location = useLocation()
  const [profile, setProfile] = useState<SellerProfile | null>(null)
  const [missing, setMissing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [unread, setUnread] = useState<number | null>(null)

  useEffect(() => setOpen(false), [location.pathname])

  const load = useCallback(() => {
    setLoading(true)
    setError(null)
    api<SellerProfile>('/sellers/me')
      .then((p) => {
        setProfile(p)
        setMissing(false)
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 404) setMissing(true)
        else setError(errorMessage(err))
      })
      .finally(() => setLoading(false))
  }, [])

  useEffect(load, [load])

  useEffect(() => {
    api<{ unread_count: number }>('/notifications/unread-count')
      .then((r) => setUnread(r.unread_count))
      .catch(() => setUnread(null))
  }, [location.pathname])

  // No storefront yet: the set-up page is the only useful screen.
  if (!loading && missing) return <Navigate to="/seller/setup" replace />

  return (
    <div className="admin seller">
      <a href="#seller-main" className="skip-link">
        Skip to content
      </a>
      <aside className={`admin__side${open ? ' is-open' : ''}`} id="seller-nav">
        <div className="admin__brand">
          <Link to="/" aria-label="PakFind home">
            <Logo size={30} />
          </Link>
          <span className="admin__tag seller__tag">Seller</span>
        </div>
        {profile && (
          <div className="seller__store">
            <strong>{profile.business_name}</strong>
            <span>
              {profile.primary_area}, {profile.city}
            </span>
          </div>
        )}
        <nav aria-label="Seller">
          {GROUPS.map((g) => (
            <div key={g.label ?? 'top'} className="admin__group">
              {g.label && <p className="admin__group-label">{g.label}</p>}
              <ul>
                {g.items.map((item) => (
                  <li key={item.to}>
                    <NavLink to={item.to} end={'end' in item ? item.end : item.to === '/seller/products'}>
                      {item.label}
                      {item.to === '/seller/notifications' && unread ? <span className="nav-count">{unread}</span> : null}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
        <div className="admin__me">
          <span>{user?.full_name}</span>
          <span className="admin__me-email">{user?.email}</span>
          <button type="button" className="link-button" onClick={() => logout()}>
            Sign out
          </button>
        </div>
      </aside>
      <div className="admin__main">
        <div className="admin__topbar">
          <button type="button" className="btn btn--ghost btn--small admin__menu" aria-expanded={open} aria-controls="seller-nav" onClick={() => setOpen((v) => !v)}>
            Menu
          </button>
          <Link to="/" className="small">
            View site
          </Link>
          <ThemeToggle />
        </div>
        <main id="seller-main" tabIndex={-1} key={location.pathname} className="page-enter">
          {loading ? (
            <Loading label="Loading your store" />
          ) : error || !profile ? (
            <ErrorState message={error ?? 'Your store could not be loaded.'} onRetry={load} />
          ) : (
            <Outlet context={{ profile, setProfile, reloadProfile: load } satisfies SellerContext} />
          )}
        </main>
      </div>
    </div>
  )
}
