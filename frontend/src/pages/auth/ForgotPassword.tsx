import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError, api, errorMessage } from '../../api/client'
import type { CodeSent, Message } from '../../api/types'
import { OtpInput, PasswordField, TextField } from '../../components/Fields'
import { Notice } from '../../components/States'
import { useAuth } from '../../auth/AuthContext'
import { validateEmail, validatePassword } from '../../lib/validation'
import { AuthShell, formatSeconds, useCountdown } from './AuthShell'

type Step = 'email' | 'code' | 'password'

function LocalForgotPassword() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [step, setStep] = useState<Step>('email')
  const [email, setEmail] = useState(params.get('email') ?? '')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [fieldError, setFieldError] = useState<string | null>(null)
  const [confirmError, setConfirmError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [resendAt, setResendAt] = useState(0)
  const [busy, setBusy] = useState(false)
  const wait = useCountdown(resendAt)

  const requestCode = async (e?: FormEvent) => {
    e?.preventDefault()
    const problem = validateEmail(email)
    setFieldError(problem)
    if (problem) return
    setBusy(true)
    setError(null)
    try {
      const sent = await api<CodeSent>('/auth/password/forgot', { method: 'POST', body: { email: email.trim().toLowerCase() }, noRefresh: true })
      setResendAt(Date.now() + sent.resend_after_seconds * 1000)
      if (sent.delivery === 'not_sent') {
        setError(sent.message)
        return
      }

      setInfo(
        sent.delivery === 'logged'
          ? 'Development server: the reset code was written to the server log instead of being e-mailed.'
          : 'If an account exists for this address, a reset code is on its way. It is valid for 10 minutes.',
      )
      setCode('')
      setStep('code')
    } catch (err) {
      if (err instanceof ApiError && err.retryAfter) setResendAt(Date.now() + err.retryAfter * 1000)
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const checkCode = async (e: FormEvent) => {
    e.preventDefault()
    if (!/^\d{6}$/.test(code)) {
      setFieldError('Enter all six digits of the code.')
      return
    }
    setBusy(true)
    setFieldError(null)
    setError(null)
    try {
      await api<Message>('/auth/password/verify-code', { method: 'POST', body: { email: email.trim().toLowerCase(), code }, noRefresh: true })
      setInfo(null)
      setStep('password')
    } catch (err) {
      setFieldError(errorMessage(err))
      setCode('')
    } finally {
      setBusy(false)
    }
  }

  const reset = async (e: FormEvent) => {
    e.preventDefault()
    const problem = validatePassword(password)
    setFieldError(problem)
    setConfirmError(confirm === password ? null : 'The passwords do not match.')
    if (problem || confirm !== password) return
    setBusy(true)
    setError(null)
    try {
      await api<Message>('/auth/password/reset', {
        method: 'POST',
        body: { email: email.trim().toLowerCase(), code, new_password: password },
        noRefresh: true,
      })
      navigate(`/login?reason=reset&email=${encodeURIComponent(email.trim().toLowerCase())}`, { replace: true })
    } catch (err) {
      setError(errorMessage(err))
      if (err instanceof ApiError && err.status !== 422) setStep('code')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell
      title="Reset your password"
      intro={
        <p>
          {step === 'email' && 'Enter your e-mail address and we will send you a six-digit reset code.'}
          {step === 'code' && `Enter the code sent to ${email.trim().toLowerCase()}.`}
          {step === 'password' && 'Choose a new password. You will be logged out on every device.'}
        </p>
      }
    >
      <ol className="progress-steps" aria-label="Reset progress">
        {(['email', 'code', 'password'] as Step[]).map((s, i) => (
          <li key={s} aria-current={step === s ? 'step' : undefined} className={step === s ? 'is-current' : ''}>
            {i + 1}. {s === 'email' ? 'E-mail' : s === 'code' ? 'Code' : 'New password'}
          </li>
        ))}
      </ol>
      {error && <Notice tone="error">{error}</Notice>}
      {info && <Notice>{info}</Notice>}

      {step === 'email' && (
        <form onSubmit={requestCode} noValidate>
          <TextField label="E-mail address" type="email" autoComplete="email" value={email} onChange={setEmail} error={fieldError} />
          <button type="submit" className="btn btn--block" disabled={busy || wait > 0}>
            {busy ? 'Sending…' : wait > 0 ? `Send code in ${formatSeconds(wait)}` : 'Send reset code'}
          </button>
        </form>
      )}

      {step === 'code' && (
        <>
          <form onSubmit={checkCode} noValidate>
            <OtpInput value={code} onChange={setCode} error={fieldError} disabled={busy} />
            <button type="submit" className="btn btn--block" disabled={busy}>
              {busy ? 'Checking…' : 'Continue'}
            </button>
          </form>
          <p className="auth__switch">
            <button type="button" className="link-button" onClick={() => requestCode()} disabled={busy || wait > 0}>
              {wait > 0 ? `Send a new code in ${formatSeconds(wait)}` : 'Send a new code'}
            </button>
            {' · '}
            <button type="button" className="link-button" onClick={() => setStep('email')}>
              Use a different e-mail
            </button>
          </p>
        </>
      )}

      {step === 'password' && (
        <form onSubmit={reset} noValidate>
          <PasswordField
            label="New password"
            autoComplete="new-password"
            value={password}
            onChange={setPassword}
            error={fieldError}
            hint="At least 8 characters, with letters and a number."
          />
          <PasswordField label="Confirm new password" autoComplete="new-password" value={confirm} onChange={setConfirm} error={confirmError} />
          <button type="submit" className="btn btn--block" disabled={busy}>
            {busy ? 'Saving…' : 'Set new password'}
          </button>
        </form>
      )}

      <p className="auth__switch small">
        <Link to="/login">Back to log in</Link>
      </p>
    </AuthShell>
  )
}

function SupabaseForgotPassword() {
  const { requestPasswordReset } = useAuth()
  const [params] = useSearchParams()
  const [email, setEmail] = useState(params.get('email') ?? '')
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const problem = validateEmail(email)
    if (problem) return setError(problem)
    setBusy(true)
    setError(null)
    setSent(false)
    try {
      await requestPasswordReset(email.trim().toLowerCase())
      setSent(true)
    } catch (reason) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Reset your password" intro={<p>Enter your e-mail address and we’ll send a secure password-reset link.</p>}>
      {sent && <Notice tone="success">If an account exists for that address, a reset link has been requested. Check your inbox and spam folder.</Notice>}
      {error && <Notice tone="error">{error}</Notice>}
      <form onSubmit={submit} noValidate>
        <TextField label="E-mail address" type="email" autoComplete="email" value={email} onChange={setEmail} />
        <button type="submit" className="btn btn--block" disabled={busy}>
          {busy ? 'Sending…' : 'Send reset link'}
        </button>
      </form>
      <p className="auth__switch small"><Link to="/login">Back to log in</Link></p>
    </AuthShell>
  )
}

export default function ForgotPassword() {
  const { supabaseAuthEnabled } = useAuth()
  return supabaseAuthEnabled ? <SupabaseForgotPassword /> : <LocalForgotPassword />
}
