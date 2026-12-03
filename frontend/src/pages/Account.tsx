import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { User } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PasswordField, TextField } from '../components/Fields'
import { Notice } from '../components/States'
import { formatDate, humanize } from '../lib/format'
import { validateName, validatePassword } from '../lib/validation'
import { AccountActivity } from './AccountActivity'
import '../styles/account.css'

export default function Account() {
  const { user, setUser, logout, supabaseAuthEnabled, setSupabasePassword } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [name, setName] = useState(user?.full_name ?? '')
  const [nameError, setNameError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  // Local auth verifies the current password; Supabase uses the active recovery/session token.
  const [curPw, setCurPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [confirmPw, setConfirmPw] = useState('')
  const [pwError, setPwError] = useState<string | null>(null)
  const [pwSaved, setPwSaved] = useState(false)
  const [pwBusy, setPwBusy] = useState(false)

  if (!user) return null

  const savePassword = async (e: FormEvent) => {
    e.preventDefault()
    setPwError(null)
    setPwSaved(false)
    if (!supabaseAuthEnabled && !curPw) return setPwError('Enter your current password.')
    const pwCheck = validatePassword(newPw)
    if (pwCheck) return setPwError(pwCheck)
    if (newPw !== confirmPw) return setPwError('The new passwords do not match.')
    if (newPw === curPw) return setPwError('The new password must be different from your current password.')
    setPwBusy(true)
    try {
      if (supabaseAuthEnabled) {
        await setSupabasePassword(newPw)
        navigate('/login?reason=reset', { replace: true })
        return
      }
      const updated = await api<User>('/auth/change-password', {
        method: 'POST',
        body: { current_password: curPw, new_password: newPw },
      })
      setUser(updated)
      setCurPw('')
      setNewPw('')
      setConfirmPw('')
      setPwSaved(true)
    } catch (err) {
      setPwError(errorMessage(err))
    } finally {
      setPwBusy(false)
    }
  }

  const save = async (e: FormEvent) => {
    e.preventDefault()
    const problem = validateName(name)
    setNameError(problem)
    setSaved(false)
    if (problem) return
    setBusy(true)
    setError(null)
    try {
      const updated = await api<User>('/auth/me', { method: 'PATCH', body: { full_name: name.trim() } })
      setUser(updated)
      setSaved(true)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const signOut = async () => {
    await logout()
    navigate('/', { replace: true })
  }

  return (
    <div className="page account">
      <header className="account__hero">
        <span className="account__avatar" aria-hidden="true">
          {(user.full_name || user.email).trim().slice(0, 1).toUpperCase()}
        </span>
        <div className="account__who">
          <h1>{user.full_name ? `Salaam, ${user.full_name.split(' ')[0]}` : 'My account'}</h1>
          <p>
            {user.email}
            {user.roles.map((r) => (
              <span key={r} className="badge badge--grey">
                {r}
              </span>
            ))}
          </p>
        </div>
        <nav className="account__jump" aria-label="Account sections">
          <a href="#activity-title">Orders &amp; activity</a>
          <a href="#security-title">Security</a>
        </nav>
      </header>
      {params.get('denied') === 'seller' ? (
        <Notice tone="warning">
          The seller dashboard is for accounts with a store. <Link to="/seller/setup">Open a store with this account</Link> or read <Link to="/sell">how selling works</Link>.
        </Notice>
      ) : params.get('denied') ? (
        <Notice tone="warning">That area is only available to PakFind administrators.</Notice>
      ) : null}
      {params.get('phone') === 'verified' && <Notice tone="success">Your mobile number is verified.</Notice>}

      <div className="account__grid">
        <section className="account__panel glass" aria-labelledby="verify-title">
          <h2 id="verify-title">Verification</h2>
          <ul className="account__checks">
            <li>
              <span className={`badge ${user.is_email_verified ? 'badge--green' : 'badge--amber'}`}>
                {user.is_email_verified ? 'Verified' : 'Not verified'}
              </span>
              <div>
                <strong>E-mail</strong>
                <span>{user.email}</span>
              </div>
              {!user.is_email_verified && (
                <Link className="btn btn--small" to={`/verify-email?email=${encodeURIComponent(user.email)}`}>
                  Verify
                </Link>
              )}
            </li>
            <li>
              <span className={`badge ${user.is_phone_verified ? 'badge--green' : 'badge--amber'}`}>
                {user.is_phone_verified ? 'Verified' : user.phone_number ? 'Not verified' : 'Missing'}
              </span>
              <div>
                <strong>Mobile number</strong>
                <span>{user.phone_number ?? 'No number added'}</span>
              </div>
              {!user.is_phone_verified && (
                <Link className="btn btn--small" to="/verify-phone">
                  {user.phone_number ? 'Verify' : 'Add number'}
                </Link>
              )}
            </li>
          </ul>
        </section>

        <section className="account__panel glass" aria-labelledby="profile-title">
          <h2 id="profile-title">Profile</h2>
          {error && <Notice tone="error">{error}</Notice>}
          {saved && <Notice tone="success">Your name was saved.</Notice>}
          <form onSubmit={save} noValidate>
            <TextField label="Full name" value={name} onChange={setName} error={nameError} autoComplete="name" />
            <button type="submit" className="btn btn--small" disabled={busy || name.trim() === user.full_name}>
              {busy ? 'Saving…' : 'Save name'}
            </button>
          </form>
          <dl className="account__facts">
            <div>
              <dt>Account type</dt>
              <dd>{user.roles.map(humanize).join(', ')}</dd>
            </div>
            <div>
              <dt>Member since</dt>
              <dd>{formatDate(user.created_at)}</dd>
            </div>
          </dl>
        </section>

        <section className="account__panel glass" aria-labelledby="next-title">
          <h2 id="next-title">Shortcuts</h2>
          <ul className="account__links">
            <li><Link to="/products">Discover products <span aria-hidden="true">→</span></Link></li>
            <li><Link to="/advisor">Shopping Advisor <span aria-hidden="true">→</span></Link></li>
            <li><Link to="/compare">Compare products <span aria-hidden="true">→</span></Link></li>
            <li><Link to="/cart">My cart <span aria-hidden="true">→</span></Link></li>
            {user.roles.includes('admin') && <li><Link to="/admin">Admin dashboard <span aria-hidden="true">→</span></Link></li>}
            {user.roles.includes('seller') ? (
              <li><Link to="/seller">Seller dashboard <span aria-hidden="true">→</span></Link></li>
            ) : (
              <li><Link to="/sell">Sell on PakFind <span aria-hidden="true">→</span></Link></li>
            )}
          </ul>
          <button type="button" className="btn btn--ghost" onClick={signOut}>
            Sign out
          </button>
        </section>

        <section className="account__panel glass" aria-labelledby="security-title">
          <h2 id="security-title">Security &amp; password</h2>
          {pwError && <Notice tone="error">{pwError}</Notice>}
          {pwSaved && <Notice tone="success">Password changed. All other active sessions were signed out.</Notice>}
          <form onSubmit={savePassword} noValidate>
            {!supabaseAuthEnabled && <PasswordField label="Current password" value={curPw} onChange={setCurPw} autoComplete="current-password" />}
            <PasswordField label="New password" value={newPw} onChange={setNewPw} autoComplete="new-password" hint="At least 8 characters." />
            <PasswordField label="Confirm new password" value={confirmPw} onChange={setConfirmPw} autoComplete="new-password" />
            <div className="row-actions">
              <button type="submit" className="btn btn--small" disabled={pwBusy}>
                {pwBusy ? 'Updating…' : 'Change password'}
              </button>
              <Link className="small" to="/forgot-password">Forgot current password?</Link>
            </div>
          </form>
        </section>
      </div>

      <AccountActivity />
    </div>
  )
}
