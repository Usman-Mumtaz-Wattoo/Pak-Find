import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { Logo } from '../components/Logo'
import { ThemeToggle } from '../theme/ThemeContext'
import '../styles/admin.css'

const GROUPS = [
  { label: null, items: [{ to: '/admin', label: 'Overview', end: true }] },
  {
    label: 'People',
    items: [
      { to: '/admin/users', label: 'Users' },
      { to: '/admin/sellers', label: 'Sellers and verification' },
    ],
  },
  {
    label: 'Catalogue',
    items: [
      { to: '/admin/products', label: 'Products' },
      { to: '/admin/categories', label: 'Categories' },
      { to: '/admin/brands', label: 'Brands and listings' },
    ],
  },
  {
    label: 'Orders and money',
    items: [
      { to: '/admin/orders', label: 'Orders' },
      { to: '/admin/disputes', label: 'Disputes' },
      { to: '/admin/reports', label: 'Reports' },
      { to: '/admin/refunds', label: 'Refunds' },
      { to: '/admin/commission', label: 'Commission' },
    ],
  },
  { label: 'Records', items: [{ to: '/admin/audit', label: 'Audit log' }] },
]

export default function AdminLayout() {
  const { user, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const location = useLocation()
  useEffect(() => setOpen(false), [location.pathname])

  return (
    <div className="admin admin--botanical">
      <a href="#admin-main" className="skip-link">
        Skip to content
      </a>
      <aside className={`admin__side${open ? ' is-open' : ''}`} id="admin-nav">
        <div className="admin__brand">
          <Link to="/" aria-label="PakFind home">
            <Logo size={30} />
          </Link>
          <span className="admin__tag">Admin</span>
        </div>
        <nav aria-label="Admin">
          {GROUPS.map((g) => (
            <div key={g.label ?? 'top'} className="admin__group">
              {g.label && <p className="admin__group-label">{g.label}</p>}
              <ul>
                {g.items.map((item) => (
                  <li key={item.to}>
                    <NavLink to={item.to} end={'end' in item ? item.end : false}>
                      {item.label}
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
          <button type="button" className="btn btn--ghost btn--small admin__menu" aria-expanded={open} aria-controls="admin-nav" onClick={() => setOpen((v) => !v)}>
            Menu
          </button>
          <Link to="/" className="small">
            View site
          </Link>
          <ThemeToggle />
        </div>
        <main id="admin-main" tabIndex={-1} key={location.pathname} className="page-enter">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
