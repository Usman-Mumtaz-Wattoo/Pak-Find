import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError, errorMessage } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { PasswordField, TextField } from '../../components/Fields'
import { Notice } from '../../components/States'
import { normalizePkMobile, validateEmail, validateName, validatePassword, validatePhone } from '../../lib/validation'
import { AuthShell } from './AuthShell'

type Errors = Partial<Record<'full_name' | 'email' | 'phone' | 'password' | 'confirm' | 'terms', string | null>>

/**
 * The account form shared by shopper sign-up (/register) and seller registration (/sell/register).
 * The role sent to the backend is fixed by the page, never chosen in this form; the backend
 * accepts only "buyer" or "seller" here, so nobody can register as an administrator.
 */
export function AccountForm({ role, submitLabel, nameLabel = 'Full name' }: { role: 'buyer' | 'seller'; submitLabel: string; nameLabel?: string }) {
  const navigate = useNavigate()
  const { register, supabaseAuthEnabled } = useAuth()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [terms, setTerms] = useState(false)
  const [errors, setErrors] = useState<Errors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [existing, setExisting] = useState<'email_unverified' | 'email_taken' | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const next: Errors = {
      full_name: validateName(fullName),
      email: validateEmail(email),
      phone: validatePhone(phone),
      password: validatePassword(password),
      confirm: confirm === password ? null : 'The passwords do not match.',
      terms: terms ? null : 'Accept the terms to create an account.',
    }
    setErrors(next)
    setFormError(null)
    setExisting(null)
    if (Object.values(next).some(Boolean)) return
    setBusy(true)
    try {
      const registeredEmail = await register({
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        phone_number: normalizePkMobile(phone),
        password,
        role_name: role,
      })
      navigate(`/verify-email?email=${encodeURIComponent(registeredEmail)}&sent=1${role === 'seller' ? '&seller=1' : ''}`, { replace: true })
    } catch (error) {
      if (error instanceof ApiError && (error.code === 'email_unverified' || error.code === 'email_taken')) {
        setExisting(error.code)
        return
      }
      if (error instanceof ApiError && Object.keys(error.fieldErrors).length) {
        setErrors({
          full_name: error.fieldErrors.full_name,
          email: error.fieldErrors.email,
          phone: error.fieldErrors.phone_number,
          password: error.fieldErrors.password,
        })
      }
      setFormError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      {formError && <Notice tone="error">{formError}</Notice>}
      {existing === 'email_unverified' && (
        <Notice tone="warning">
          This e-mail address is already registered but not verified yet. Nothing was changed.{' '}
          <Link to={`/verify-email?email=${encodeURIComponent(email.trim().toLowerCase())}&unverified=1`}>
            {supabaseAuthEnabled ? 'Resend the confirmation link' : 'Enter or request a verification code'}
          </Link>.
        </Notice>
      )}
      {existing === 'email_taken' && (
        <Notice tone="warning">
          An account with this e-mail address already exists. <Link to={`/login?email=${encodeURIComponent(email.trim().toLowerCase())}`}>Log in</Link> or{' '}
          <Link to={`/forgot-password?email=${encodeURIComponent(email.trim().toLowerCase())}`}>reset your password</Link>.
        </Notice>
      )}
      <form onSubmit={submit} noValidate>
        <TextField label={nameLabel} autoComplete="name" value={fullName} onChange={setFullName} error={errors.full_name} maxLength={100} />
        <TextField label="E-mail address" type="email" autoComplete="email" value={email} onChange={setEmail} error={errors.email} />
        <TextField
          label="Mobile number"
          type="tel"
          autoComplete="tel"
          inputMode="tel"
          placeholder="0300 1234567"
          value={phone}
          onChange={setPhone}
          error={errors.phone}
          hint="Pakistani mobile number. You can verify it by SMS after logging in."
        />
        <PasswordField
          label="Password"
          autoComplete="new-password"
          value={password}
          onChange={setPassword}
          error={errors.password}
          hint="At least 8 characters, with letters and a number."
        />
        <PasswordField label="Confirm password" autoComplete="new-password" value={confirm} onChange={setConfirm} error={errors.confirm} />
        <div className="field">
          <label className="check">
            <input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} aria-invalid={errors.terms ? true : undefined} />
            <span>
              I accept the <Link to="/terms" target="_blank">terms and conditions</Link> and the{' '}
              <Link to="/privacy" target="_blank">privacy policy</Link>.
            </span>
          </label>
          {errors.terms && <span className="error">{errors.terms}</span>}
        </div>
        <button type="submit" className="btn btn--block" disabled={busy}>
          {busy ? 'Creating account…' : submitLabel}
        </button>
      </form>
    </>
  )
}

export default function Register() {
  const { supabaseAuthEnabled } = useAuth()
  const [params] = useSearchParams()
  // Old links such as /register?role=seller go to the separate seller registration.
  if (params.get('role') === 'seller') return <Navigate to="/sell/register" replace />
  return (
    <AuthShell
      title="Create your shopper account"
      intro={<p>Save products, compare options and order from verified sellers. {supabaseAuthEnabled ? 'We send a confirmation link to your e-mail address.' : 'We send a six-digit code to confirm your e-mail address.'}</p>}
      aside={<p>Find it locally. Compare prices, check who sells it, and buy with cash on delivery.</p>}
    >
      <AccountForm role="buyer" submitLabel="Create shopper account" />
      <p className="auth__switch">
        Already registered? <Link to="/login">Log in</Link>
      </p>
      <Link to="/sell/register" className="seller-callout" data-testid="seller-register-link">
        <span className="seller-callout__icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <path d="M3 9.5 4.6 4h14.8L21 9.5M3 9.5h18M3 9.5a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0M5 12.3V20h14v-7.7M10 20v-5h4v5" />
          </svg>
        </span>
        <span>
          <strong>Are you a seller? Register your business here.</strong>
          <span>A separate sign-up for shops and brands, with store details and verification documents.</span>
        </span>
      </Link>
    </AuthShell>
  )
}
