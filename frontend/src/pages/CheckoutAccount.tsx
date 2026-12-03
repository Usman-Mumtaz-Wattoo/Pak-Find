import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError, errorMessage } from '../api/client'
import type { User } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import type { Cart } from '../cart/CartContext'
import { Notice } from '../components/States'
import { formatPKR } from '../lib/format'
import { normalizePkMobile, validateEmail, validateName, validatePassword, validatePhone } from '../lib/validation'

interface CodeSent {
  delivery?: 'sent' | 'logged' | 'not_sent' | string
  message?: string
  resend_after_seconds: number
}

type Tab = 'new' | 'login'
type Errors = Partial<Record<'name' | 'email' | 'phone' | 'password' | 'confirm' | 'terms' | 'code', string | null>>

const DEV_NOTE = import.meta.env.DEV ? ' (Local development: the code is printed in the backend terminal.)' : ''

/**
 * Checkout for a visitor who is not signed in. The cart is already built (it lives in this
 * browser); here we collect who is ordering. A new customer gives name, e-mail, mobile and a
 * password; the e-mail is confirmed before they sign in.
 * Signing in moves the browser cart into the account, without doubling anything.
 */
export function CheckoutAccount({ cart }: { cart: Cart }) {
  const { login, register, supabaseAuthEnabled, resendEmailConfirmation } = useAuth()
  const [tab, setTab] = useState<Tab>('new')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [terms, setTerms] = useState(false)
  const [errors, setErrors] = useState<Errors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [codeFor, setCodeFor] = useState<string | null>(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)

  const signIn = async () => {
    try {
      await login(email.trim().toLowerCase(), password)
      // The cart provider merges the browser cart once the user is set; the page re-renders.
    } catch (err) {
      if (err instanceof ApiError && err.code === 'email_not_verified') {
        if (supabaseAuthEnabled) {
          await resendEmailConfirmation(email.trim().toLowerCase())
          setInfo('Confirm the link in your e-mail, then log in here to continue. You can resend it from the e-mail confirmation page.')
          return
        }
        await sendCode('Confirm your e-mail address first: we sent a six-digit code.')
        return
      }
      if (err instanceof ApiError && err.status === 401 && codeFor) {
        // Verified, but the password typed here is not this account's password.
        setCodeFor(null)
        setTab('login')
        setFormError('Your e-mail address is confirmed. Log in with the password of that account.')
        return
      }
      throw err
    }
  }

  const sendCode = async (message: string) => {
    const addr = email.trim().toLowerCase()
    try {
      const sent = await api<CodeSent>('/auth/email/send-code', { method: 'POST', body: { email: addr }, noRefresh: true })
      setInfo(sent.delivery === 'not_sent' && sent.message ? sent.message : message + DEV_NOTE)
    } catch (err) {
      // A code sent moments ago is still valid; show why a new one was not sent.
      setInfo(`${message} ${errorMessage(err)}`)
    }
    setCodeFor(addr)
    setCode('')
  }

  const submitNew = async (e: FormEvent) => {
    e.preventDefault()
    const next: Errors = {
      name: validateName(name),
      email: validateEmail(email),
      phone: validatePhone(phone),
      password: validatePassword(password),
      confirm: password === confirm ? null : 'The passwords do not match.',
      terms: terms ? null : 'Accept the terms to create your account.',
    }
    setErrors(next)
    setFormError(null)
    if (Object.values(next).some(Boolean)) return
    setBusy(true)
    try {
      const registeredEmail = await register({
        full_name: name.trim(),
        email: email.trim().toLowerCase(),
        phone_number: normalizePkMobile(phone),
        password,
        role_name: 'buyer',
      })
      if (supabaseAuthEnabled) {
        setEmail(registeredEmail)
        setTab('login')
        setInfo(`We requested a confirmation link for ${registeredEmail}. Confirm your e-mail, then log in here; your cart will be kept.`)
        return
      }
      setCodeFor(email.trim().toLowerCase())
      setCode('')
      setInfo(`We sent a six-digit code to ${email.trim().toLowerCase()}. Check your spam folder too.${DEV_NOTE}`)
    } catch (err) {
      if (err instanceof ApiError && err.code === 'email_unverified') {
        await sendCode('This e-mail address already has an account that is not confirmed yet. We sent a new code.')
      } else if (err instanceof ApiError && err.code === 'email_taken') {
        setTab('login')
        setPassword('')
        setFormError('This e-mail address already has an account. Log in to continue; your cart comes with you.')
      } else {
        setFormError(errorMessage(err))
      }
    } finally {
      setBusy(false)
    }
  }

  const submitLogin = async (e: FormEvent) => {
    e.preventDefault()
    const next: Errors = { email: validateEmail(email), password: password ? null : 'Enter your password.' }
    setErrors(next)
    setFormError(null)
    if (Object.values(next).some(Boolean)) return
    setBusy(true)
    try {
      await signIn()
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const submitCode = async (e: FormEvent) => {
    e.preventDefault()
    if (!/^\d{6}$/.test(code)) return setErrors({ code: 'Enter all six digits of the code.' })
    setErrors({})
    setFormError(null)
    setBusy(true)
    try {
      try {
        await api<User>('/auth/email/verify-code', { method: 'POST', body: { email: codeFor, code }, noRefresh: true })
      } catch (err) {
        if (!(err instanceof ApiError && err.code === 'already_verified')) throw err
      }
      await signIn()
    } catch (err) {
      setFormError(errorMessage(err))
      setCode('')
    } finally {
      setBusy(false)
    }
  }

  const field = (id: keyof Errors) => (errors[id] ? { 'aria-invalid': true as const, 'aria-describedby': `ca-${id}-error` } : {})
  const fieldError = (id: keyof Errors) => (errors[id] ? <span className="error" id={`ca-${id}-error`}>{errors[id]}</span> : null)

  return (
    <div className="shop__grid">
      <div className="shop__main">
        <section className="checkout-step glass" aria-labelledby="ca-title" data-testid="checkout-account">
          <h2 id="ca-title">1. Your details</h2>
          {codeFor ? (
            <form onSubmit={submitCode} noValidate>
              {info && <Notice tone="info">{info}</Notice>}
              {formError && <Notice tone="error">{formError}</Notice>}
              <div className="field">
                <label htmlFor="ca-code">Six-digit code sent to {codeFor}</label>
                <input
                  id="ca-code"
                  className="input input--code"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                  {...field('code')}
                />
                {fieldError('code')}
              </div>
              <div className="row-actions">
                <button type="submit" className="btn" disabled={busy}>
                  {busy ? 'Checking…' : 'Confirm and continue'}
                </button>
                <button type="button" className="link-button" disabled={busy} onClick={() => sendCode('We sent a new code.')}>
                  Send a new code
                </button>
                <button type="button" className="link-button" disabled={busy} onClick={() => { setCodeFor(null); setInfo(null); setFormError(null) }}>
                  Use a different e-mail
                </button>
              </div>
            </form>
          ) : (
            <>
              <div className="view-switch checkout-tabs" role="tablist" aria-label="Who is ordering">
                <button type="button" role="tab" aria-selected={tab === 'new'} className={tab === 'new' ? 'is-active' : ''} onClick={() => { setTab('new'); setErrors({}); setFormError(null) }}>
                  New customer
                </button>
                <button type="button" role="tab" aria-selected={tab === 'login'} className={tab === 'login' ? 'is-active' : ''} onClick={() => { setTab('login'); setErrors({}); setFormError(null) }}>
                  I have an account
                </button>
              </div>
              {formError && <Notice tone="error">{formError}</Notice>}
              {info && (
                <Notice>
                  {info}
                  {supabaseAuthEnabled && email && (
                    <> <Link to={`/verify-email?email=${encodeURIComponent(email.trim().toLowerCase())}`}>Resend the confirmation link</Link>.</>
                  )}
                </Notice>
              )}
              {tab === 'new' ? (
                <form onSubmit={submitNew} noValidate className="checkout-account__form">
                  <p className="small muted">
                    We create your PakFind account with these details, so you can follow your order, get your delivery code and see it again later.
                    {supabaseAuthEnabled ? ' Confirm your e-mail from the link we send before signing in.' : ''}
                  </p>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor="ca-name">Full name</label>
                      <input id="ca-name" className="input" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} {...field('name')} />
                      {fieldError('name')}
                    </div>
                    <div className="field">
                      <label htmlFor="ca-phone">Mobile number</label>
                      <input id="ca-phone" className="input" type="tel" autoComplete="tel" placeholder="0300 1234567" value={phone} onChange={(e) => setPhone(e.target.value)} {...field('phone')} />
                      {fieldError('phone')}
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor="ca-email">E-mail address</label>
                    <input id="ca-email" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} {...field('email')} />
                    {fieldError('email')}
                  </div>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor="ca-password">Create a password</label>
                      <input id="ca-password" className="input" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} {...field('password')} />
                      {fieldError('password') ?? <span className="hint">At least 8 characters, with letters and a number.</span>}
                    </div>
                    <div className="field">
                      <label htmlFor="ca-confirm">Confirm password</label>
                      <input id="ca-confirm" className="input" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} {...field('confirm')} />
                      {fieldError('confirm')}
                    </div>
                  </div>
                  <label className="check">
                    <input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} {...field('terms')} />
                    <span>
                      I accept the <Link to="/terms" target="_blank">terms and conditions</Link> and the <Link to="/privacy" target="_blank">privacy policy</Link>.
                    </span>
                  </label>
                  {fieldError('terms')}
                  <button type="submit" className="btn btn--large" disabled={busy}>
                    {busy ? 'Creating your account…' : 'Continue to delivery'}
                  </button>
                </form>
              ) : (
                <form onSubmit={submitLogin} noValidate className="checkout-account__form">
                  <div className="field">
                    <label htmlFor="ca-login-email">E-mail address</label>
                    <input id="ca-login-email" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} {...field('email')} />
                    {fieldError('email')}
                  </div>
                  <div className="field">
                    <label htmlFor="ca-login-password">Password</label>
                    <input id="ca-login-password" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} {...field('password')} />
                    {fieldError('password')}
                  </div>
                  <div className="row-actions">
                    <button type="submit" className="btn btn--large" disabled={busy}>
                      {busy ? 'Logging in…' : 'Log in and continue'}
                    </button>
                    <Link to="/forgot-password" className="small">Forgot your password?</Link>
                  </div>
                  <p className="small muted">Your cart comes with you. Items already in your account cart are not added twice.</p>
                </form>
              )}
            </>
          )}
        </section>
        <section className="checkout-step glass checkout-step--next" aria-hidden="true">
          <h2>2. Delivery or pickup, and your address</h2>
          <p className="small muted">Next, after your details.</p>
        </section>
      </div>
      <aside className="summary glass" aria-label="Order summary">
        <h2>Summary</h2>
        <dl>
          <div>
            <dt>Items ({cart.total_items})</dt>
            <dd>{formatPKR(cart.total_amount_paisa)}</dd>
          </div>
          <div>
            <dt>Delivery</dt>
            <dd className="muted">Next step</dd>
          </div>
        </dl>
        <p className="small muted">Payment: cash on delivery. You pay the seller when the parcel arrives.</p>
        <Link to="/cart" className="small">Back to cart</Link>
      </aside>
    </div>
  )
}
