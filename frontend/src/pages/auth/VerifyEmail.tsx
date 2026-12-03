import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError, api, errorMessage } from '../../api/client'
import type { CodeSent, User } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { landingFor } from '../../auth/roles'
import { OtpInput, TextField } from '../../components/Fields'
import { Notice } from '../../components/States'
import { validateEmail } from '../../lib/validation'
import { AuthShell, formatSeconds, useCountdown } from './AuthShell'
import { SellerSteps } from '../../seller/SellerSteps'

const COOLDOWN_SECONDS = 60

function deliveryNote(sent: CodeSent): string {
  if (sent.delivery === 'logged') return 'Development server: the code was written to the server log instead of being e-mailed.'
  if (sent.delivery === 'not_sent') return sent.message
  return 'If the address belongs to an unverified account, the code is on its way. Check your spam folder too.'
}

export default function VerifyEmail() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { user, setUser, supabaseAuthEnabled, resendEmailConfirmation } = useAuth()
  const [email, setEmail] = useState(params.get('email') ?? user?.email ?? '')
  const [code, setCode] = useState('')
  const [codeError, setCodeError] = useState<string | null>(null)
  const [emailError, setEmailError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(
    params.get('sent')
      ? supabaseAuthEnabled
        ? 'We sent a confirmation link to your e-mail address. Open it to finish creating your account.'
        : 'We sent a six-digit code to your e-mail address. It is valid for 10 minutes. Check your spam folder if it does not arrive.'
      : params.get('unverified')
        ? supabaseAuthEnabled
          ? 'Your e-mail address is not confirmed yet. Request a new confirmation link below.'
          : 'Your e-mail address is not verified yet, so you cannot log in. Enter the code from your e-mail, or request a new one below.'
        : null,
  )
  const [resendAt, setResendAt] = useState(() => (params.get('sent') ? Date.now() + COOLDOWN_SECONDS * 1000 : 0))
  const [busy, setBusy] = useState(false)
  const [sending, setSending] = useState(false)
  const wait = useCountdown(resendAt)

  useEffect(() => {
    if (user?.is_email_verified && user.email === email.trim().toLowerCase()) navigate(landingFor(user, null), { replace: true })
  }, [user, email, navigate])

  const resend = async () => {
    const problem = validateEmail(email)
    setEmailError(problem)
    if (problem) return
    setSending(true)
    setCodeError(null)
    try {
      if (supabaseAuthEnabled) {
        await resendEmailConfirmation(email.trim().toLowerCase())
        setInfo('If this address has an unconfirmed PakFind account, a new confirmation link has been requested. Check your inbox and spam folder.')
        setResendAt(Date.now() + COOLDOWN_SECONDS * 1000)
        setCode('')
        return
      }
      const sent = await api<CodeSent>('/auth/email/send-code', { method: 'POST', body: { email: email.trim().toLowerCase() }, noRefresh: true })
      setInfo(deliveryNote(sent))
      setResendAt(Date.now() + sent.resend_after_seconds * 1000)
      setCode('')
    } catch (error) {
      if (error instanceof ApiError && error.retryAfter) setResendAt(Date.now() + error.retryAfter * 1000)
      setCodeError(errorMessage(error))
    } finally {
      setSending(false)
    }
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const problem = validateEmail(email)
    setEmailError(problem)
    if (problem) return
    if (!/^\d{6}$/.test(code)) {
      setCodeError('Enter all six digits of the code.')
      return
    }
    setBusy(true)
    setCodeError(null)
    try {
      const verified = await api<User>('/auth/email/verify-code', {
        method: 'POST',
        body: { email: email.trim().toLowerCase(), code },
        noRefresh: true,
      })
      if (user && user.id === verified.id) {
        const updated = { ...user, is_email_verified: true }
        setUser(updated)
        navigate(landingFor(updated, null), { replace: true })
      } else {
        // After login: admins to /admin, sellers to their store set-up, shoppers to the phone check.
        const next = params.get('next') ?? landingFor({ ...verified, is_email_verified: true }, null)
        navigate(`/login?reason=verified&email=${encodeURIComponent(verified.email)}&next=${encodeURIComponent(next)}`, { replace: true })
      }
    } catch (error) {
      if (error instanceof ApiError && error.code === 'already_verified') {
        navigate(`/login?reason=verified&email=${encodeURIComponent(email.trim().toLowerCase())}`, { replace: true })
        return
      }
      setCodeError(errorMessage(error))
      setCode('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell
      title={supabaseAuthEnabled ? 'Confirm your e-mail' : 'Verify your e-mail'}
      intro={<p>{supabaseAuthEnabled ? 'Open the confirmation link we sent to your e-mail address.' : 'Enter the six-digit code we sent to your e-mail address.'}</p>}
      aside={<p>Verifying your e-mail lets us send order updates and password reset instructions to you, and only you.</p>}
    >
      {params.get('seller') && <SellerSteps current={1} />}
      {info && <Notice>{info}</Notice>}
      {supabaseAuthEnabled ? (
        <>
          <TextField label="E-mail address" type="email" autoComplete="email" value={email} onChange={setEmail} error={emailError} />
          {codeError && <Notice tone="error">{codeError}</Notice>}
          <p className="auth__switch">
            Didn’t get it?{' '}
            <button type="button" className="link-button" onClick={resend} disabled={sending || wait > 0}>
              {wait > 0 ? `Resend link in ${formatSeconds(wait)}` : sending ? 'Sending…' : 'Resend confirmation link'}
            </button>
          </p>
          <p className="auth__switch small muted"><Link to="/login">Back to log in</Link></p>
        </>
      ) : (
        <>
          <form onSubmit={submit} noValidate>
            <TextField label="E-mail address" type="email" autoComplete="email" value={email} onChange={setEmail} error={emailError} />
            <OtpInput value={code} onChange={setCode} error={codeError} disabled={busy} />
            <button type="submit" className="btn btn--block" disabled={busy}>
              {busy ? 'Checking…' : 'Verify e-mail'}
            </button>
          </form>
          <p className="auth__switch">
            Didn’t get it?{' '}
            <button type="button" className="link-button" onClick={resend} disabled={sending || wait > 0}>
              {wait > 0 ? `Send a new code in ${formatSeconds(wait)}` : sending ? 'Sending…' : 'Send a new code'}
            </button>
          </p>
          <p className="auth__switch small muted">
            A new code replaces the old one. After 5 wrong attempts, request a new code. <Link to="/login">Back to log in</Link>
          </p>
        </>
      )}
    </AuthShell>
  )
}
