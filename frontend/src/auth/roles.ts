import type { User } from '../api/types'

/** Only same-site paths are accepted as a "next" target (no open redirects). */
export function safeNext(next: string | null): string | null {
  return next && next.startsWith('/') && !next.startsWith('//') ? next : null
}

/**
 * Where to send someone after signing in, decided by the roles the backend returned for
 * this session (never by anything the browser chose). The dashboards are also protected
 * by the backend on every request, so this only decides the first screen.
 */
export function landingFor(user: User, next: string | null): string {
  const target = safeNext(next)
  const isAdmin = user.roles.includes('admin')
  const isSeller = user.roles.includes('seller')
  // A "next" link into a dashboard the account cannot use is ignored.
  if (target && !(target.startsWith('/admin') && !isAdmin) && !(target.startsWith('/seller') && !isSeller)) return target
  if (isAdmin) return '/admin'
  if (!user.is_email_verified) return `/verify-email?email=${encodeURIComponent(user.email)}`
  if (isSeller) return '/seller'
  if (user.phone_number && !user.is_phone_verified) return '/verify-phone'
  return '/'
}

export function dashboardFor(user: User | null): { to: string; label: string } | null {
  if (!user) return null
  if (user.roles.includes('admin')) return { to: '/admin', label: 'Admin dashboard' }
  if (user.roles.includes('seller')) return { to: '/seller', label: 'Seller dashboard' }
  return null
}
