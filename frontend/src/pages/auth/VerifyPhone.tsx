import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError, api, errorMessage } from '../../api/client'
import type { CodeSent, User } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { OtpInput, TextField } from '../../components/Fields'
import { Notice } from '../../components/States'
import { normalizePkMobile, validatePhone } from '../../lib/validation'
import { AuthShell, formatSeconds, useCountdown } from './AuthShell'

export default function VerifyPhone() {
  const { user, setUser } = useAuth()
  const navigate = useNavigate()
  const [phone, setPhone] = useState(user?.phone_number ?? '')
  const [phoneError, setPhoneError] = useState<string | null>(null)
  const [code, setCode] = useState('')
  const [codeError, setCodeError] = useState<string | null>(null)
  const [sent, setSent] = useState<CodeSent | null>(null)
  const [sendError, setSendError] = useState<string | null>(null)
  const [resendAt, setResendAt] = useState(0)
  const [busy, setBusy] = useState(false)
  const [sending, setSending] = useState(false)
  const wait = useCountdown(resendAt)

  if (!user) return null
  if (user.is_phone_verified) {
    return (
      <AuthShell title="Mobile number verified">
        <Notice tone="success">{user.phone_number} is verified.</Notice>
        <Link to="/account" className="btn">
          Go to my account
        </Link>
      </AuthShell>
    )
  }

  const savePhoneIfChanged = async (): Promise<boolean> => {
    const problem = validatePhone(phone)
    setPhoneError(problem)
    if (problem) return false
    const normalized = normalizePkMobile(phone)
    if (normalized === user.phone_number) return true
    try {
      const updated = await api<User>('/auth/me', { method: 'PATCH', body: { phone_number: normalized } })
      setUser(updated)
      return true
    } catch (error) {
      setPhoneError(errorMessage(error))
      return false
    }
  }

  const sendCode = async () => {
    setSendError(null)
    setCodeError(null)
    setSending(true)
    try {
      if (!(await savePhoneIfChanged())) return
      const result = await api<CodeSent>('/auth/phone/send-code', { method: 'POST' })
      setSent(result)
      setResendAt(Date.now() + result.resend_after_seconds * 1000)
      setCode('')
    } catch (error) {
      if (error instanceof ApiError && error.retryAfter) setResendAt(Date.now() + error.retryAfter * 1000)
      setSendError(errorMessage(error))
    } finally {
      setSending(false)
    }
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!/^\d{6}$/.test(code)) {
      setCodeError('Enter all six digits of the code.')
      return
    }
    setBusy(true)
    setCodeError(null)
    try {
      const updated = await api<User>('/auth/phone/verify-code', { method: 'POST', body: { code } })
      setUser(updated)
      navigate('/account?phone=verified', { replace: true })
    } catch (error) {
      setCodeError(errorMessage(error))
      setCode('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell
      title="Verify your mobile number"
      intro={<p>We will text a six-digit code to your Pakistani mobile number.</p>}
      aside={<p>A verified number lets sellers reach you about your orders. It is never shown publicly.</p>}
    >
      {sendError && <Notice tone="error">{sendError}</Notice>}
      {sent && (
        <Notice tone={sent.delivery === 'accepted' ? 'success' : 'warning'}>
          {sent.delivery === 'accepted'
            ? `The SMS provider accepted a code for ${sent.destination}. It usually arrives within a minute and is valid for 10 minutes.`
            : sent.message}
        </Notice>
      )}
      <TextField
        label="Mobile number"
        type="tel"
        inputMode="tel"
        autoComplete="tel"
        value={phone}
        onChange={setPhone}
        error={phoneError}
        disabled={Boolean(sent)}
      />
      {!sent ? (
        <button type="button" className="btn btn--block" onClick={sendCode} disabled={sending || wait > 0}>
          {sending ? 'Sending…' : wait > 0 ? `Send code in ${formatSeconds(wait)}` : 'Send code by SMS'}
        </button>
      ) : (
        <>
          <form onSubmit={submit} noValidate>
            <OtpInput value={code} onChange={setCode} error={codeError} disabled={busy} />
            <button type="submit" className="btn btn--block" disabled={busy}>
              {busy ? 'Checking…' : 'Verify number'}
            </button>
          </form>
          <p className="auth__switch">
            Didn’t get it?{' '}
            <button type="button" className="link-button" onClick={sendCode} disabled={sending || wait > 0}>
              {wait > 0 ? `Send a new code in ${formatSeconds(wait)}` : sending ? 'Sending…' : 'Send a new code'}
            </button>
            {' · '}
            <button type="button" className="link-button" onClick={() => setSent(null)}>
              Change number
            </button>
          </p>
        </>
      )}
      <p className="auth__switch small muted">
        <Link to="/account">Skip for now</Link>
      </p>
    </AuthShell>
  )
}
